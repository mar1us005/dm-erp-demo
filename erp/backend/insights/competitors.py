"""Preturile concurentilor, pentru stabilirea preturilor noastre.

Site-urile nu au un API, iar cautarea lor e interzisa robotilor. Fiecare publica insa lista paginilor de produs
(sitemap), cu modelul in adresa, si fiecare pagina de produs isi spune denumirea, pretul si stocul in date structurate
(schema.org). De aceea:

1. o data pe zi se citeste lista de adrese a fiecarui site;
2. pentru produsele noastre urmarite (cu stoc sau vandute in ultimele 90 de zile) se aleg adresele care au in ele
   modelul produsului sau marca si seria lui;
3. se citesc doar acele pagini, rar, si se pastreaza denumirea, pretul si stocul.

Se respecta robots.txt al fiecarui site. Daca un site raspunde cu o verificare anti-bot, citirea lui se opreste si
ramane ce era salvat: protectia nu se ocoleste.
"""
import gzip
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
import zlib
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from html import unescape
from urllib.parse import urlsplit

from django.db import close_old_connections
from django.db.models import Sum
from django.utils import timezone

from accounts.models import SecuritySetting
from catalog.models import Product
from efactura import matching, specs

from .models import CompetitorOffer, CompetitorUrl

log = logging.getLogger(__name__)

# only = bucata pe care trebuie sa o aiba adresa unui produs; skip = adrese lasate deoparte (aceeasi pagina in rusa);
# child = din indexul de liste se urmeaza doar fisierele care contin acest text.
SITES = {
    # Ultra are doua forme de adresa pentru produse (/product/... si /categorie/subcategorie/...): se pastreaza toate.
    "ultra": {"title": "Ultra", "sitemaps": ["https://ultra.md/sitemap/products-ro.xml"]},
    "xstore": {"title": "Xstore", "sitemaps": ["https://xstore.md/sitemap.xml"], "child": "products", "skip": "/ru/"},
    "atehno": {"title": "Atehno", "sitemaps": ["https://atehno.md/sitemap.xml"], "only": "/products/"},
    "nanoteh": {"title": "Nanoteh", "sitemaps": ["https://nanoteh.md/sitemap-index.xml"], "child": "sitemap-products", "only": "/ro/"},
    "neocomputer": {"title": "Neo Computer", "sitemaps": ["https://neocomputer.md/sitemap-products.xml"], "skip": "/ru/"},
}
AGENT = "Mozilla/5.0 (compatible; price-check/1.0)"
PAUSE = 1.5            # secunde intre doua pagini
TIMEOUT = 30
TRIES = 3
RETRY_WAIT = 0.5       # secunde inaintea primei reincercari; se dubleaza
HISTORY = 60           # cate schimbari de pret se pastreaza pe o oferta
PARALLEL_FROM = 30     # de la atatea pagini de citit, site-urile se citesc in paralel
FAR_LOW, FAR_HIGH = Decimal("0.55"), Decimal("1.8")   # in afara acestui raport fata de pretul nostru, oferta se confirma de om
MAX_PAGE = 4 * 1024 * 1024      # o pagina de produs, despachetata (cele reale au sub 1 MB)
MAX_LIST = 400 * 1024 * 1024    # un fisier din lista de adrese (cele reale au pana la 66 MB)
FRESH_HOURS = 20       # o pagina citita mai recent nu se reciteste
SOLD_DAYS = 90
PER_SITE = 4           # cel mult atatea pagini pe produs la un site
MIN_WORDS = 3          # marca si seria: cel putin atatea cuvinte ca sa se caute fara model
RUNNING = "competitors_running"
SHOWN = ("auto", "confirmed")
LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)
META = re.compile(r"<meta\s+[^>]*(?:property|itemprop)=[\"']([^\"']+)[\"'][^>]*content=[\"']([^\"']*)[\"']", re.IGNORECASE)
CHALLENGE = re.compile(r"just a moment|cf-chl|attention required|captcha", re.IGNORECASE)


class Gone(Exception):
    """Pagina nu mai exista."""


class Blocked(Exception):
    """Site-ul a refuzat cititorul (verificare anti-bot, prea multe cereri): citirea lui se opreste."""


def site_host(code):
    return urlsplit(SITES[code]["sitemaps"][0]).hostname


def same_site(url, host):
    """Adresa e https si pe domeniul site-ului (sau un subdomeniu al lui). Listele de adrese vin de la un server strain:
    fara aceasta verificare ar putea trimite cititorul spre alt server sau spre reteaua interna."""
    try:
        parts = urlsplit(url)
        name = (parts.hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    host = (host or "").lower()
    return parts.scheme == "https" and bool(host) and (name == host or name.endswith(f".{host}"))


class _SameSite(urllib.request.HTTPRedirectHandler):
    """O redirectionare spre alt server nu se urmeaza."""

    def __init__(self, host):
        self.host = host

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not same_site(newurl, self.host):
            raise Blocked(f"{self.host} trimite spre altă adresă")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Http:
    """Cititorul adevarat al unui site: nu iese de pe domeniul lui, respecta robots.txt si spune clar cand e refuzat."""

    def __init__(self, host):
        self.host = host
        self.rules = {}
        self.opener = urllib.request.build_opener(_SameSite(host))

    def _open(self, url):
        if not same_site(url, self.host):
            raise Blocked(f"adresă din afara site-ului {self.host}")
        request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip", "Accept-Language": "ro"})
        # Un site ocupat (429, 503) sau o legatura cazuta se mai incearca de doua ori, cu pauza tot mai lunga.
        for attempt in range(TRIES):
            last = attempt == TRIES - 1
            try:
                return self.opener.open(request, timeout=TIMEOUT)
            except urllib.error.HTTPError as error:
                if error.code in (404, 410):
                    raise Gone(url) from None
                if error.code in (401, 403) or (last and error.code in (429, 503)):
                    raise Blocked(f"{urlsplit(url).netloc} a răspuns {error.code}") from None
                if last or error.code not in (429, 500, 502, 503, 504):
                    raise
                asked = str(error.headers.get("Retry-After") or "") if error.headers else ""
                wait = min(10, int(asked)) if asked.isdigit() else RETRY_WAIT * 2 ** attempt
            except (urllib.error.URLError, TimeoutError):
                if last:
                    raise
                wait = RETRY_WAIT * 2 ** attempt
            if RETRY_WAIT:
                time.sleep(wait)
        raise Blocked(f"{self.host} nu răspunde")

    def allowed(self, url):
        host = "{0.scheme}://{0.netloc}".format(urlsplit(url))
        if host not in self.rules:
            parser = urllib.robotparser.RobotFileParser()
            try:
                with self._open(f"{host}/robots.txt") as response:
                    parser.parse(self._body(response).decode("utf-8", "replace").splitlines())
            except Gone:
                parser.parse([])
            self.rules[host] = parser
        return self.rules[host].can_fetch(AGENT, url)

    @staticmethod
    def _body(response):
        """Raspunsul unei pagini, cel mult MAX_PAGE dupa despachetare: un raspuns urias (sau o „bomba” gzip) se refuza."""
        data = response.read(MAX_PAGE + 1)
        if len(data) > MAX_PAGE:
            raise Blocked("răspuns prea mare")
        if response.headers.get("Content-Encoding") != "gzip" and data[:2] != bytes((0x1F, 0x8B)):
            return data
        unpacker = zlib.decompressobj(16 + zlib.MAX_WBITS)
        text = unpacker.decompress(data, MAX_PAGE + 1)
        if len(text) > MAX_PAGE or unpacker.unconsumed_tail:
            raise Blocked("răspuns prea mare")
        return text

    def text(self, url):
        with self._open(url) as response:
            text = self._body(response).decode("utf-8", "replace")
        if len(text) < 20000 and CHALLENGE.search(text) and "ld+json" not in text:
            raise Blocked(f"{urlsplit(url).netloc} cere o verificare anti-bot")
        return text

    def lines(self, url):
        """Lista de adrese, bucata cu bucata: fisierele au zeci de megabaiti si nu se tin intregi in memorie."""
        with self._open(url) as response:
            packed = response.headers.get("Content-Encoding") == "gzip" or url.endswith(".gz")
            stream = gzip.GzipFile(fileobj=response) if packed else response
            total = 0
            while True:
                chunk = stream.read(262144)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_LIST:
                    raise Blocked(f"lista de adrese {self.host} e prea mare")
                yield chunk.decode("utf-8", "replace")


def _locs(web, url):
    tail = ""
    for chunk in web.lines(url):
        text = tail + chunk
        cut = text.rfind("</loc>")
        if cut < 0:
            tail = text[-4000:]
            continue
        for found in LOC.findall(text[: cut + 6]):
            yield unescape(found)
        tail = text[cut + 6:]


def _slug(url):
    return urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].lower()


def refresh_urls(code, web=None):
    """Citeste lista de pagini de produs a site-ului si o pastreaza. Intoarce cate adrese are."""
    site = SITES[code]
    host = site_host(code)
    web = web or Http(host)
    found, queue, seen_files = {}, list(site["sitemaps"]), set()
    while queue:
        sitemap = queue.pop(0)
        if sitemap in seen_files or len(seen_files) > 200:
            continue
        seen_files.add(sitemap)
        for url in _locs(web, sitemap):
            if not same_site(url, host):
                continue
            if url.split("?")[0].endswith((".xml", ".xml.gz")):
                if not site.get("child") or site["child"] in url:
                    queue.append(url)
                continue
            if site.get("only") and site["only"] not in url:
                continue
            if site.get("skip") and site["skip"] in url:
                continue
            if len(url) > 500 or not _slug(url) or not web.allowed(url):
                continue
            found[url] = _slug(url)[:300]
    if not found:
        return 0
    known = set(CompetitorUrl.objects.filter(site=code).values_list("url", flat=True))
    CompetitorUrl.objects.bulk_create(
        [CompetitorUrl(site=code, url=url, slug=slug) for url, slug in found.items() if url not in known], batch_size=2000,
    )
    stale = known - set(found)
    for start in range(0, len(stale), 500):
        CompetitorUrl.objects.filter(site=code, url__in=list(stale)[start:start + 500]).delete()
    return len(found)


def tracked():
    """Produsele carora le urmarim pretul la concurenti: marfa cu stoc sau vanduta in ultimele 90 de zile."""
    from documents.models import Document, DocumentLine
    from stock.models import StockMove

    in_stock = {row["lot__product_id"] for row in StockMove.objects.values("lot__product_id").annotate(qty=Sum("qty")).filter(qty__gt=0)}
    since = timezone.localdate() - timedelta(days=SOLD_DAYS)
    sold = set(DocumentLine.objects.filter(document__doc_type="invoice", document__date__gte=since)
               .exclude(document__status=Document.DRAFT).values_list("product_id", flat=True))
    return list(Product.objects.filter(pk__in=in_stock | sold, disabled=False, kind=Product.GOODS))


def _cpu_words(name):
    return set(re.split(r"[\s-]+", specs.read(name)["cpu"].lower())) - {""}


def kind_words(name):
    """Felul produsului: cuvintele dinaintea marcii („Video Card” ASUS, „Mouse” Logitech). Site-urile il scriu altfel
    sau deloc, deci nu se cere la ei. Fara o marca cunoscuta in denumire, felul e primul cuvant."""
    words = matching.TOKEN.findall(str(name).lower())
    for index, word in enumerate(words[:4]):
        if matching.tokens(word) & set(BRANDS):
            return set().union(*(matching.tokens(item) for item in words[:index])) if index else set()
    return matching.tokens(words[0]) if words else set()


def keys(name):
    """Dupa ce se cauta un produs in adresele unui site: modelele lui (gw2790p, rtx4060) si cuvintele denumirii
    (marca, seria, numarul: lenovo v15 g4 iru; samsung 990 pro). Procesorul nu e model: il au multe calculatoare."""
    found = matching.tokens(name)
    cpu = _cpu_words(name)
    long_parts = [part for part in cpu if len(part) >= 4]
    model = {word for word in matching.models(found) if word not in cpu and not any(part in word for part in long_parts)}
    model |= _gpu(name)
    # Cuvintele dinaintea primei virgule, fara specificatii (1tb, 8/256gb) si fara culoare; numerele raman (990, 13).
    head = str(name).split(",")[0]
    main = {word for word in matching.tokens(head)
            if not matching.SPEC.match(word) and word not in matching.COLOR_WORDS and not re.search(r"[-./+]", word)
            and word not in cpu and not re.fullmatch(r"\d", word)}
    return model, main


# Cuvinte care fac din acelasi model alt produs (RTX 4070 / RTX 4070 Ti, Redmi Note 13 / Note 13 Pro).
VARIANTS = ("ti", "super", "pro", "plus", "max", "ultra", "lite", "mini", "se", "evo", "v2", "rev2", "rgb", "argb", "digital", "mesh",
            "5g", "4g", "lte", "bundle")
PACKS = ("box", "tray", "bulk", "oem")
BRANDS = (
    "asus", "msi", "gigabyte", "intel", "amd", "logitech", "deepcool", "samsung", "kingston", "corsair", "adata", "crucial", "palit",
    "gskill", "asrock", "benq", "transcend", "patriot", "aoc", "acer", "dell", "lenovo", "hp", "seagate", "apple", "xiaomi", "huawei",
    "tplink", "ubiquiti", "mikrotik", "canon", "epson", "brother", "philips", "lg", "sony", "hikvision", "dahua", "ezviz", "ugreen",
    "baseus", "a4tech", "genius", "razer", "hyperx", "sven", "defender", "gembird", "cablexpert", "apc", "eaton", "zalman", "chieftec",
    "tenda", "dlink", "zyxel", "cisco", "poly", "jabra", "trust", "rivacase", "toshiba", "sandisk", "goodram", "hisense", "tcl",
)
GPU = re.compile(r"\b(rtx|gtx|rx|gt|arc)[\s-]?(a?\d{3,4})", re.IGNORECASE)


def gtin(value):
    """Codul de bare, daca e un EAN/UPC adevarat (cifra de control corecta); altfel gol."""
    code = str(value or "").strip()
    if not re.fullmatch(r"\d{8}|\d{12,14}", code):
        return ""
    total = sum(int(digit) * (3 if index % 2 == 0 else 1) for index, digit in enumerate(reversed(code[:-1])))
    return code.zfill(14) if (10 - total % 10) % 10 == int(code[-1]) else ""


def _compact(text):
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _gpu(text):
    """Familia placii video ca un singur cuvant: „RTX 4070” -> rtx4070."""
    return {f"{family}{number}".lower() for family, number in GPU.findall(text)}


def _brands(words):
    return {brand for brand in BRANDS if brand in words}


# Cuvinte care arata ca pagina vinde altceva decat produsul: un consumabil compatibil sau un accesoriu pentru el.
NOT_IT = ("compatible", "compatibil", "compatibila", "compatibilă", "совместимый", "husa", "husă", "чехол", "folie", "cover",
          "sticla", "sticlă", "glass", "стекло", "geanta", "geantă", "сумка")


def judge(ours, theirs, where="", our_code="", their_gtin="", their_mpn=""):
    """Pagina concurentului e acelasi produs? auto = da, doubt = poate (de confirmat), other = alt produs.
    theirs = denumirea de la ei; where = ce mai spune pagina despre produs (adresa ei); our_code = codul nostru de bare."""
    # Acelasi cod de bare inseamna acelasi produs; coduri de bare diferite, alt produs. Hotaraste inaintea denumirii.
    mine, other = gtin(our_code), gtin(their_gtin)
    if mine and other:
        return "auto" if mine == other else "other"
    text = f"{theirs} {their_mpn} {where}"
    model, main = keys(ours)
    their_model, _ = keys(text)
    their = matching.tokens(text) | _gpu(text)
    own = matching.tokens(ours)
    asked, config = specs.read(text), specs.read(ours)
    if specs.conflict(asked, config):
        return "other"
    # Alta varianta a aceluiasi model, alta ambalare sau alta culoare (cand o spun amandoi) este alt produs.
    named = matching.tokens(f"{theirs} {their_mpn}")
    if any((word in own) != (word in named) for word in VARIANTS):
        return "other"
    if any(word in named and word not in own for word in NOT_IT):
        return "other"
    packs, their_packs = {word for word in PACKS if word in own}, {word for word in PACKS if word in named}
    if packs and their_packs and packs != their_packs:
        return "other"
    colour, their_colour = config["color"], specs.read(theirs)["color"]
    if colour and their_colour and colour != their_colour:
        return "other"
    brands, their_brands = _brands(own), _brands(their)
    if brands and their_brands and not brands & their_brands:
        return "other"
    # Adresa paginii poate spune un produs, iar pagina sa vanda altul: denumirea lor trebuie sa aiba macar modelul
    # nostru sau un cuvant de-al nostru in afara de felul produsului.
    if not (model | (main - kind_words(ours))) & (named | _gpu(f"{theirs} {their_mpn}")):
        return "other"
    return _settle(_same(ours, model, main, own, their, their_model, their_mpn, named), asked, config)


def _settle(state, asked, config):
    """Produsul nostru are o configuratie (memorie, disc, procesor), iar pagina lor nu spune niciuna: poate fi alta
    varianta a aceluiasi model, deci omul confirma."""
    ours_has = bool(config["caps"] or config["cpu"])
    theirs_has = bool(asked["caps"] or asked["cpu"])
    return "doubt" if state == "auto" and ours_has and not theirs_has else state


def _same(ours, model, main, own, their, their_model, their_mpn, named):
    # Codul producatorului de la ei, regasit in denumirea noastra, confirma produsul.
    code = _compact(their_mpn)
    if len(code) >= 5 and re.search(r"\d", code) and code in _compact(ours):
        return "auto"
    shared = model & their
    if shared:
        # Modelul lor are un sufix pe care al nostru nu-l are (BX1200MI-GR, GW2790PT): e alt produs.
        for word in shared:
            longer = [item for item in named if item != word and item.startswith(word) and item not in own]
            if any(item[len(word)] == "-" or item[len(word):].isalpha() for item in longer):
                return "other"
        rest = main - model - kind_words(ours) - {part for word in model for part in re.findall(r"[a-z]+|\d+", word)}
        if shared & _gpu(ours):
            # Aceeasi placa video o fac multe serii (Dual, TUF, Prime): toate cuvintele noastre trebuie sa fie si la ei.
            return "auto" if rest <= their else "other"
        if max(len(word) for word in shared) >= 6:
            # Un model lung e al unui singur produs; marca a fost deja verificata.
            return "auto"
        # Un model scurt (H110, K120) il au si alte produse: macar jumatate din celelalte cuvinte trebuie sa fie si la ei.
        return "auto" if not rest or len(rest & their) * 2 >= len(rest) else "other"
    if model:
        # Produsul nostru are un model, iar pagina lor nu il pomeneste nicaieri (nici in denumire, nici in adresa).
        return "other"
    wanted = main - kind_words(ours)
    if len(wanted) >= MIN_WORDS and wanted <= their:
        return "auto"
    plain = {word for word in own if not matching.SPEC.match(word) and not word.isdigit()}
    return "doubt" if plain and len(plain & their) / len(plain) >= 0.6 else "other"


def candidates(products):
    """Pentru fiecare produs, paginile fiecarui site care au in adresa modelul lui sau, fara model, cuvintele denumirii
    (fara felul produsului, pe care site-urile il scriu altfel)."""
    by_model, by_word, wanted = {}, {}, {}
    for product in products:
        model, main = keys(product.name)
        words = main - kind_words(product.name)
        wanted[product.id] = (model, words, matching.tokens(product.name))
        for word in model:
            by_model.setdefault(word, []).append(product.id)
        if not model and len(words) >= MIN_WORDS:
            by_word.setdefault(max(words, key=len), []).append(product.id)
    scored = {}
    for site, url, slug in CompetitorUrl.objects.values_list("site", "url", "slug").iterator(chunk_size=5000):
        parts = matching.tokens(slug)
        if "rtx" in parts or "gtx" in parts or "rx" in parts or "arc" in parts or "gt" in parts:
            parts |= _gpu(slug.replace("-", " "))
        hits = set()
        for word in parts & by_model.keys():
            hits.update(by_model[word])
        for word in parts & by_word.keys():
            hits.update(pid for pid in by_word[word] if wanted[pid][1] <= parts)
        for pid in hits:
            # Dintre mai multe pagini, intai cele care au cele mai multe cuvinte ale noastre si cele mai putine in plus.
            scored.setdefault((pid, site), []).append((len(parts & wanted[pid][2]), -len(parts), url))
    return {key: [url for _, _, url in sorted(rows, reverse=True)[:PER_SITE]] for key, rows in scored.items()}


def _price(value):
    try:
        number = Decimal(str(value).replace("\xa0", "").replace(" ", "").replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return number if number > 0 else None


def _currency(value):
    """Leul e scris in multe feluri (MDL, lei, лей); alta valuta ramane cum e, iar pretul ei nu intra in comparatie."""
    text = str(value or "").strip().upper()
    return "MDL" if text in ("", "MDL", "LEI", "LEU", "ЛЕЙ", "ЛЕИ") else text[:3]


def _products_in(data):
    if isinstance(data, list):
        for item in data:
            yield from _products_in(item)
    elif isinstance(data, dict):
        kinds = data.get("@type")
        if any(str(kind).lower() == "product" for kind in (kinds if isinstance(kinds, list) else [kinds])):
            yield data
        yield from _products_in(data.get("@graph") or [])


# Unde sta pretul afisat cumparatorului: (reperul dupa care incepe zona, clasa elementului cu pretul).
SHOWN_PRICE = {
    "ultra": ("", "product-purchase-card__new-price"),
    "xstore": ("", "xp-price"),
    "atehno": ('class="product-body"', "amount"),
}
SHOWN_SCAN = 2 * 1024 * 1024   # cat din pagina se cauta
SHOWN_ZONE = 20000             # cat se cauta dupa reper
TAG_END = re.compile(r"[^>]{0,400}>")
NUMBER = re.compile(r"\d[\d .,]{0,20}")


def shown_price(html, rule):
    """Pretul pe care il vede cumparatorul pe pagina, acolo unde stim unde sta; None daca nu se poate citi.
    Cautarea e facuta cu pasi simpli pe bucati marginite: o pagina uriasa sau facuta anume nu o poate incetini."""
    if rule not in SHOWN_PRICE:
        return None
    anchor, marker = SHOWN_PRICE[rule]
    text = html[:SHOWN_SCAN]
    start = 0
    if anchor:
        start = text.find(anchor)
        if start < 0:
            return None
        text = text[start:start + SHOWN_ZONE]
        # La Atehno pretul de acum sta in <ins>; fara reducere nu exista <ins> si ramane pretul din datele paginii.
        ins = text.find("<ins")
        if ins < 0:
            return None
        text = text[ins:ins + 600]
    # Numele clasei apare si in foaia de stiluri a paginii: se ia doar aparitia dintr-o eticheta, cel mult 50 de incercari.
    at = -1
    for _ in range(50):
        at = text.find(marker, at + 1)
        if at < 0:
            return None
        before = text[max(0, at - 300):at]
        opened = before.rfind("<")
        if opened < 0 or ">" in before[opened:] or "class=" not in before[opened:]:
            continue
        end = TAG_END.match(text, at)
        if not end:
            continue
        inside = unescape(re.sub(r"<[^>]{0,300}>", " ", text[end.end():end.end() + 300])).replace("\xa0", " ")
        number = NUMBER.search(inside)
        if not number:
            continue
        raw = number.group(0).strip().replace(" ", "").rstrip(".,")
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", raw):
            raw = raw.replace(".", "")
        return _price(raw)
    return None


def read_page(html, site=None):
    """Denumirea, pretul si stocul dintr-o pagina de produs; None daca pagina nu le spune. Unde stim sa citim si
    pretul afisat cumparatorului, el are intaietate, iar o diferenta fata de datele paginii se noteaza."""
    found = _page_data(html)
    if found is None:
        return None
    found["note"] = ""
    shown = shown_price(html, SITES.get(site, {}).get("shown", site)) if site else None
    if shown is not None and shown != found["price"]:
        data = found["price"]
        found["note"] = f"Prețul afișat pe pagină ({shown.normalize():f} lei) diferă de cel din datele paginii ({data.normalize():f} lei)"
        found["price"] = shown
    return found


def _ld_blocks(html):
    """Blocurile de date structurate ale paginii, gasite cu pasi simpli (cel mult 40): fara cautari care se pot lungi."""
    at = 0
    for _ in range(40):
        at = html.find("application/ld+json", at)
        if at < 0:
            return
        start = html.find(">", at)
        end = html.find("</script", start) if start >= 0 else -1
        if end < 0:
            return
        yield html[start + 1:end]
        at = end


def _page_data(html):
    for block in _ld_blocks(html):
        try:
            data = json.loads(unescape(block.strip()), strict=False)
        except ValueError:
            continue
        for item in _products_in(data):
            offers = item.get("offers") or {}
            offer = offers[0] if isinstance(offers, list) and offers else offers if isinstance(offers, dict) else {}
            price = _price(offer.get("price") or offer.get("lowPrice"))
            if not price or not item.get("name"):
                continue
            stock = str(offer.get("availability") or "").lower()
            code = next((str(item[key]) for key in ("gtin13", "gtin14", "gtin12", "gtin8", "gtin") if item.get(key)), "")
            return {"name": " ".join(str(item["name"]).split())[:250], "price": price, "code": str(item.get("mpn") or "")[:60],
                    "gtin": code[:20], "currency": _currency(offer.get("priceCurrency")),
                    "in_stock": "outofstock" not in stock and "soldout" not in stock and "discontinued" not in stock}
    meta = {key.lower(): unescape(value) for key, value in META.findall(html)}
    price = _price(meta.get("product:price:amount") or meta.get("price") or "")
    if price and meta.get("og:title"):
        return {"name": " ".join(meta["og:title"].split())[:250], "price": price, "code": "", "gtin": "",
                "currency": _currency(meta.get("product:price:currency")),
                "in_stock": "out" not in (meta.get("product:availability") or "in stock").lower()}
    return None


def _our_price(product):
    """Pretul nostru in lei, pentru comparatie; None cand nu e pus sau nu are curs."""
    from catalog.prices import in_lei

    if not product.sale_price or product.sale_price <= 0:
        return None
    try:
        value = in_lei(product, product.sale_price)[0]
    except Exception:  # Fara curs pentru valuta produsului comparatia se sare, citirea merge mai departe.
        return None
    return Decimal(value) if value else None


def _known_offers(products):
    """Ofertele produselor: cele noi din listele site-urilor se adauga, cele iesite din liste se scot (ce a hotarat
    omul, confirmat sau refuzat, ramane)."""
    known = {(offer.product_id, offer.url): offer for offer in CompetitorOffer.objects.filter(product__in=products)}
    valid = set()
    for (pid, site), urls in candidates(products).items():
        for url in urls:
            valid.add((pid, url))
            if (pid, url) not in known:
                known[(pid, url)] = CompetitorOffer.objects.create(product_id=pid, site=site, url=url, state="new")
    listed = set(CompetitorUrl.objects.values_list("site", flat=True).distinct())
    for key, offer in list(known.items()):
        if key not in valid and offer.site in listed and offer.state not in ("confirmed", "refused"):
            offer.delete()
            del known[key]
    return known


def _due_by_site(known, force):
    """Ofertele de citit acum (necitite sau mai vechi de FRESH_HOURS), pe site, cele mai vechi primele."""
    limit = timezone.now() - timedelta(hours=FRESH_HOURS)
    due = [offer for offer in known.values() if offer.site in SITES and (force or offer.seen_at is None or offer.seen_at < limit)]
    due.sort(key=lambda offer: (offer.site, offer.seen_at or limit - timedelta(days=999)))
    by_site = {}
    for offer in due:
        by_site.setdefault(offer.site, []).append(offer)
    return due, by_site


def _read_parallel(by_site, reader, facts, merge):
    """Rularea de noapte: fiecare site pe firul lui. Pauza dintre pagini ramane aceeasi pentru fiecare site, dar
    site-urile nu se mai asteapta unul pe altul, deci toata citirea dureaza cat cel mai lung dintre ele."""
    lock = threading.Lock()

    def work(site, offers):
        try:
            part = _read_site(site, offers, reader(site), facts)
        except Exception:
            log.exception("Citirea site-ului %s s-a oprit.", site)
            part = {"read": 0, "failed": len(offers), "gone": 0, "blocked": []}
        finally:
            close_old_connections()
        with lock:
            merge(part)

    threads = [threading.Thread(target=work, args=pair, name=f"competitors-{pair[0]}", daemon=True) for pair in by_site.items()]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def read_offers(web=None, force=False, products=None):
    """Citeste paginile produselor urmarite. Cele citite de curand se sar; force le reciteste pe toate."""
    readers = {}

    def reader(site):
        if web is not None:
            return web
        if site not in readers:
            readers[site] = Http(site_host(site))
        return readers[site]

    products = tracked() if products is None else products
    facts = ({product.id: product.name for product in products}, {product.id: product.barcode for product in products},
             {product.id: _our_price(product) for product in products})
    due, by_site = _due_by_site(_known_offers(products), force)
    result = {"read": 0, "failed": 0, "gone": 0, "blocked": []}

    def merge(part):
        for key in ("read", "failed", "gone"):
            result[key] += part[key]
        result["blocked"] += part["blocked"]

    if web is None and len(due) >= PARALLEL_FROM and len(by_site) > 1:
        _read_parallel(by_site, reader, facts, merge)
    else:
        for site, offers in by_site.items():
            merge(_read_site(site, offers, reader(site), facts))
    return result


class _SiteBlocked(Exception):
    """Site-ul refuza cititorul: restul paginilor lui nu se mai citesc acum."""


def _fetch(offer, site, web, pages):
    """Pagina ofertei, citita o singura data pe adresa: datele ei, "gone" (nu mai exista) sau None (n-a raspuns)."""
    if offer.url in pages:
        return pages[offer.url]
    try:
        if not same_site(offer.url, site_host(site)):
            raise Gone(offer.url)
        pages[offer.url] = read_page(web.text(offer.url), site)
    except Gone:
        pages[offer.url] = "gone"
    except Blocked as error:
        log.warning("Prețurile concurenților: %s", error)
        raise _SiteBlocked from error
    except Exception as error:  # O pagina care nu raspunde nu opreste restul.
        log.warning("Prețurile concurenților: %s nu s-a citit: %s", offer.url, error)
        pages[offer.url] = None
    if PAUSE:
        time.sleep(PAUSE)
    return pages[offer.url]


def _judge_offer(offer, found, facts):
    """Starea ofertei citite: acelasi produs sigur (auto), de verificat (doubt) sau alt produs. Ce a hotarat omul ramane."""
    names, barcodes, prices = facts
    if offer.state in ("confirmed", "refused"):
        return
    # Unele site-uri pun modelul doar in codul producatorului sau in adresa paginii, nu in denumire.
    offer.state = judge(
        names[offer.product_id], found["name"], where=_slug(offer.url).replace("-", " "),
        our_code=barcodes[offer.product_id], their_gtin=found["gtin"], their_mpn=found["code"],
    )
    # Un pret afisat altfel decat in datele paginii nu intra singur in comparatie: il confirma omul.
    if found["note"] and offer.state == "auto":
        offer.state = "doubt"
    # Un pret foarte departe de al nostru e de obicei alt produs (un compatibil, un set, alta configuratie).
    mine = prices.get(offer.product_id)
    if offer.state == "auto" and mine and found["currency"] == "MDL" and not FAR_LOW <= found["price"] / mine <= FAR_HIGH:
        offer.state = "doubt"
        offer.note = f"Preț foarte diferit de al nostru ({mine.normalize():f} lei): verifică dacă e același produs"[:250]


def _remember_price(offer, found):
    """Istoricul tine doar schimbarile de pret sau de stoc."""
    last = offer.history[-1] if offer.history else None
    price = f"{found['price']:.2f}"
    if not last or last["price"] != price or last["in_stock"] != found["in_stock"]:
        change = {"at": timezone.now().isoformat(), "price": price, "in_stock": found["in_stock"]}
        offer.history = [*offer.history, change][-HISTORY:]


def _read_site(site, offers, web, facts):
    """Citeste paginile unui singur site, una dupa alta, cu pauza intre ele. Se opreste daca site-ul refuza cititorul."""
    result = {"read": 0, "failed": 0, "gone": 0, "blocked": []}
    pages = {}
    for offer in offers:
        try:
            found = _fetch(offer, site, web, pages)
        except _SiteBlocked:
            result["blocked"].append(site)
            break
        offer.seen_at = timezone.now()
        if found == "gone":
            offer.gone = True
            result["gone"] += 1
        elif found is None:
            result["failed"] += 1
        else:
            offer.gone = False
            offer.name, offer.price, offer.currency, offer.in_stock = found["name"], found["price"], found["currency"], found["in_stock"]
            offer.note = found["note"][:250]
            _judge_offer(offer, found, facts)
            _remember_price(offer, found)
            result["read"] += 1
        offer.save()
    return result


def summary():
    """Pentru ecranul de preturi: la fiecare produs, cel mai mic pret de la concurenti (intai dintre cei cu stoc)."""
    rows = {}
    offers = CompetitorOffer.objects.filter(gone=False, price__isnull=False, currency="MDL").exclude(state__in=("refused", "other", "new"))
    for offer in offers:
        row = rows.setdefault(offer.product_id, {"shown": [], "doubt": 0})
        if offer.state in SHOWN:
            row["shown"].append(offer)
        else:
            row["doubt"] += 1
    out = {}
    for pid, row in rows.items():
        if not row["shown"]:
            out[str(pid)] = {"min": None, "site": "", "count": 0, "in_stock": False, "seen": None, "doubt": row["doubt"]}
            continue
        stocked = [offer for offer in row["shown"] if offer.in_stock]
        best = min(stocked or row["shown"], key=lambda offer: offer.price)
        out[str(pid)] = {
            "min": f"{best.price:.2f}", "site": best.site, "count": len(row["shown"]), "in_stock": bool(stocked),
            "seen": best.seen_at, "doubt": row["doubt"],
        }
    return {key: value for key, value in out.items() if value["count"] or value["doubt"]}


def offers_of(product):
    order = {"confirmed": 0, "auto": 1, "doubt": 2, "refused": 3, "other": 4, "new": 5}
    rows = [
        {
            "id": offer.id, "site": offer.site, "site_title": SITES.get(offer.site, {}).get("title", offer.site), "url": offer.url,
            "name": offer.name, "price": None if offer.price is None else f"{offer.price:.2f}", "currency": offer.currency,
            "in_stock": offer.in_stock, "state": offer.state, "gone": offer.gone, "seen": offer.seen_at, "note": offer.note,
            "history": offer.history, "previous": offer.history[-2] if len(offer.history) > 1 else None,
        }
        for offer in CompetitorOffer.objects.filter(product=product).exclude(state="new")
    ]
    rows.sort(key=lambda row: (order.get(row["state"], 9), row["gone"], Decimal(row["price"] or "999999999")))
    return rows


def look_now(product, web=None):
    """Cauta acum un singur produs: cateva pagini, la cererea omului. Listele de adrese ale site-urilor care nu au
    fost citite niciodata (inainte de prima rulare de noapte) se citesc intai; dureaza cam o jumatate de minut."""
    listed = set(CompetitorUrl.objects.values_list("site", flat=True).distinct())
    unread = []
    for code in SITES:
        if code in listed:
            continue
        try:
            if not refresh_urls(code, web):
                unread.append(code)
        except Exception as error:  # Un site care nu raspunde nu opreste cautarea pe celelalte.
            log.warning("Lista de produse %s nu s-a citit: %s", code, error)
            unread.append(code)
    result = read_offers(web, force=True, products=[product])
    result["blocked"] = sorted(set(result["blocked"]) | set(unread))
    return result


def nightly(web=None):
    """Rularea intreaga: listele de adrese ale site-urilor, apoi paginile produselor urmarite."""
    notes, failed = [], []
    for code, site in SITES.items():
        try:
            count = refresh_urls(code, web)
            if not count:
                failed.append(f"{site['title']}: lista de produse e goală")
        except Blocked as error:
            failed.append(f"{site['title']}: {error}")
        except Exception as error:  # Un site cazut nu opreste celelalte.
            log.exception("Lista de produse %s nu s-a citit.", code)
            failed.append(f"{site['title']}: {str(error)[:80] or error.__class__.__name__}")
    result = read_offers(web)
    notes.append(f"{result['read']} prețuri citite")
    if result["gone"]:
        notes.append(f"{result['gone']} pagini dispărute")
    if result["failed"]:
        notes.append(f"{result['failed']} pagini fără preț")
    failed += [f"{SITES[code]['title']}: citirea a fost refuzată" for code in result["blocked"]]
    return "; ".join(notes), failed


def running():
    started = SecuritySetting.get(RUNNING)
    return bool(started) and timezone.now() - timezone.datetime.fromisoformat(started) < timedelta(hours=12)


def start():
    """Porneste rularea intreaga in fundal: dureaza de la zeci de minute la cateva ore. Rezultatul se noteaza la sfarsit."""
    from core import tasks

    if running():
        return "Citirea este deja în lucru"
    SecuritySetting.put(RUNNING, timezone.now().isoformat())

    def work():
        try:
            message, failed = nightly()
            tasks.note("competitors", not failed, "; ".join([message, *failed]))
        except Exception as error:
            log.exception("Citirea prețurilor concurenților a eșuat.")
            tasks.note("competitors", False, str(error) or error.__class__.__name__)
        finally:
            SecuritySetting.put(RUNNING, "")
            close_old_connections()

    threading.Thread(target=work, name="competitors", daemon=True).start()
    return "Citirea a pornit; durează până la câteva ore, iar rezultatul apare aici la sfârșit"
