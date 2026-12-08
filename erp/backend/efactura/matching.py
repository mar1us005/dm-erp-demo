"""Ce produs din nomenclator este articolul din factura furnizorului, si cum ar arata el daca nu exista inca.

Regulile vin din facturile reale: furnizorii scriu denumiri lungi, cu toate specificatiile, iar la „cod” pun de cele
mai multe ori numarul randului (1, 2, 3). Nomenclatorul nostru are denumiri scurte, care incep cu felul produsului:
„Monitor 27" BenQ GW2790P, IPS, Black”. De aceea:

- „known” (recunoscut): legatura invatata la o intrare dinainte, daca denumirile au macar ceva in comun; acelasi cod
  de articol adevarat la acelasi furnizor; codul furnizorului care e codul sau codul de bare al unui produs; sau
  acelasi model (GW2790P) intr-un singur produs de-al nostru, cu aproape toata denumirea noastra regasita in factura.
- „proposed” (propus, de confirmat): acelasi model in mai multe produse, o asemanare mai slaba, sau o legatura
  invatata care nu seamana deloc cu produsul ei.
- „none”: nimic destul de apropiat. Randul primeste o ciorna de produs nou, scrisa in stilul nomenclatorului.
"""
import re
from collections import Counter

from catalog.models import Product
from partners.models import Partner
from partners.naming import styled_name

from . import specs
from .models import RefusedMatch, SupplierProduct

LETTERS = "0-9a-zа-яёăâîșşțţ"
TOKEN = re.compile(rf"[{LETTERS}]+(?:[-./+][{LETTERS}]+)*", re.IGNORECASE)
# Specificatii, nu modele: 16gb, 512gb, 120hz, 1920x1080, 250cd, usb3.2, ddr4, cat6, rj45.
SPEC = re.compile(
    r"^(\d+([.,]\d+)?(gb|tb|mb|kb|g|hz|khz|mhz|ghz|w|kw|v|a|ah|mah|m|mm|cm|ms|cd|rpm|dpi|ppm|bit|mp|mpx|lum|btu|u|k|p|pin|port|ports|sockets?)"
    r"|\d+x\d+(x\d+)?|(usb|hdmi|ddr|gddr|cat|rj|wifi|wi-fi|dp|pcie|sata|type)[-.]?\d[\w.]*|m[-.]?2|\d+(st|nd|rd|th))$"
)
ROW_NUMBER = re.compile(r"^\d{1,5}$")
# Cat din denumirea noastra trebuie sa se regaseasca in factura.
SURE = 0.75
CLOSE = 0.5
# Cum scriu furnizorii felul produsului -> cum il scriem noi.
SHORTHAND = (
    ("nb ", "Notebook "), ("air conditioner ", "Conditioner "), ("aio ", "All-in-One "), ("mfu ", "MFD "), ("mfp ", "MFD "),
)
UNITS = {"buc.": "buc", "bucata": "buc", "bucati": "buc", "bucăți": "buc", "шт": "buc", "шт.": "buc", "pcs": "buc", "pcs.": "buc",
         "pc": "buc",
         "un": "buc", "un.": "buc", "serv.": "serv", "serviciu": "serv", "servicii": "serv"}
SERVICE_UNITS = ("serv", "m3", "ora", "ore", "luna", "luni", "kwh", "km")
SERVICE_WORDS = (
    "servicii", "serviciu", "transportare", "transport ", "perfectarea", "abonament", "chirie", "arenda", "livrare", "reparatie", "montare",
)
MAX_NAME = 80
# Aceleasi cuvinte scrise de furnizori in romana sau prescurtat si de noi in engleza.
SAME_WORD = {
    "negru": "black", "neagra": "black", "alb": "white", "alba": "white", "gri": "gray", "grey": "gray", "argintiu": "silver",
    "scaun": "chair", "oficiu": "office", "birou": "office", "tastatura": "keyboard", "tastatură": "keyboard", "casti": "headset",
    "căști": "headset", "imprimanta": "printer", "imprimantă": "printer", "cablu": "cable", "incarcator": "charger", "laptop": "notebook",
    "nb": "notebook", "aio": "all-in-one", "televizor": "tv", "boxe": "speakers", "geanta": "bag", "geantă": "bag",
}


def tokens(name):
    """Cuvintele unei denumiri, cu litere mici. Codurile cu liniuta sau punct apar intregi si lipite: gw-2790p, gw2790p."""
    found = set()
    for word in TOKEN.findall(str(name).lower().replace(",", " ")):
        found.add(word)
        compact = re.sub(r"[-./+]", "", word)
        found.add(compact)
        for part in re.split(r"[-./+]", word):
            if len(part) > 1:
                found.add(part)
    found |= {SAME_WORD[word] for word in found if word in SAME_WORD}
    return {word for word in found if len(word) > 1}


def words(name):
    return tokens(name)


def models(found):
    """Cuvintele care arata a model: litere si cifre impreuna, cel putin patru semne, si nu o specificatie."""
    return {word for word in found if len(word) >= 4 and re.search(r"\d", word) and re.search(r"[a-zа-я]", word)
            and not re.search(r"[-./+]", word) and not SPEC.match(word)}


def numbers(found):
    """Numerele de cel putin trei cifre dintr-o denumire: de obicei numarul modelului (3210, 1084)."""
    return {word for word in found if word.isdigit() and len(word) >= 3}


def real_code(code):
    """Codul de articol al furnizorului, nu numarul randului: are litere, sau e un numar lung (cod de bare)."""
    code = code.strip()
    return bool(code) and not ROW_NUMBER.match(code) and (len(code) >= 4)


class Catalog:
    """Nomenclatorul pregatit o singura data pentru toate randurile unei facturi."""

    def __init__(self):
        self.rows = []
        for product in Product.objects.filter(disabled=False).only("id", "name", "group_id"):
            found = tokens(product.name)
            self.rows.append((product, found, models(found), specs.read(product.name)))
        self.weight = Counter()
        # In cate produse apare fiecare model: un model care e intr-un singur produs il arata fara dubiu.
        self.model_count = Counter()
        # Cu ce cuvant incep denumirile noastre: felul produsului (Monitor, Notebook, Cable).
        self.kinds = Counter()
        # Primele doua cuvinte: unele feluri au doua („Network Cam”, „Power Supply”, „Surge Protector”).
        self.pairs = Counter()
        for product, found, own_models, _ in self.rows:
            self.weight.update(found)
            self.model_count.update(own_models)
            if product.name.split():
                self.kinds[product.name.split()[0].lower()] += 1
            self.pairs[" ".join(product.name.lower().split()[:2])] += 1

    def kind_of(self, name):
        """Felul unui produs de-al nostru: primul cuvant, sau primele doua cand aproape toate produsele care incep
        cu primul continua cu al doilea („Network Cam”, nu „Notebook Lenovo”)."""
        words = name.split()
        if not words:
            return ""
        if len(words) > 1 and words[1].isalpha():
            pair = " ".join(word.lower() for word in words[:2])
            if self.pairs[pair] >= 8 and self.pairs[pair] >= 0.6 * self.kinds[words[0].lower()]:
                return " ".join(words[:2])
        return words[0]

    def unique_model(self, same):
        """Modelul comun care exista intr-un singur produs din nomenclator (forma lui cea mai scurta), daca este unul."""
        alone = [word for word in same if self.model_count[word] == 1 and len(word) >= 5]
        return min(alone, key=len) if alone else ""

    def ranked(self, name):
        """Produsele apropiate de denumirea din factura, cele mai apropiate primele: (scor, modelul comun, produs,
        alt model). „Alt model” = amandoua denumirile au un model si nu e acelasi: produs apropiat, dar nu acelasi."""
        asked = tokens(name)
        wanted = models(asked)
        config = specs.read(name)
        out = []
        for product, own, own_models, own_config in self.rows:
            shared = asked & own
            if not shared:
                continue
            same = wanted & own_models
            cover = len(shared) / len(own)
            # Doar specificatii in comun (16gb, 3200mhz) nu inseamna acelasi produs.
            plain = [word for word in shared if not SPEC.match(word) and not word.isdigit()]
            # Numarul modelului (ErgoStyle 1084) si inca un cuvant adevarat ajung pentru o propunere.
            numbered = bool(numbers(asked) & numbers(own)) and bool(plain)
            if not same and not numbered and (cover < CLOSE or len(plain) < 2):
                continue
            # Alt model: amandoua au un model si nu e acelasi, au numere de model diferite (ErgoStyle 1084 / 1020), sau
            # e alta configuratie: alta diagonala, alt procesor, alta memorie.
            other = bool(wanted and own_models and not same) or bool(
                not same and numbers(asked) and numbers(own) and not numbers(asked) & numbers(own)) or specs.conflict(config, own_config)
            out.append((round(cover + (1 if same else 0) - (1 if other else 0), 4), sorted(same), product, other))
        out.sort(key=lambda row: (-row[0], row[2].id))
        return out

    def of_kind(self, kind, name):
        """Produsele noastre de felul dat, cele mai apropiate de articol primele: de la ele se ia grupa."""
        # Doar marca si modelul: specificatiile (16Gb, Win 11) sunt aceleasi la toate marcile.
        asked = {word for word in tokens(specs.main_part(name)) if not SPEC.match(word) and not word.isdigit()}
        start = kind.lower()
        scored = [(sum(1 / self.weight[word] for word in asked & own), product)
                  for product, own, _, _ in self.rows if product.name.lower().startswith(start)]
        scored.sort(key=lambda row: (-row[0], -row[1].id))
        # Voteaza doar cele cu adevarat apropiate: un produs de aceeasi marca bate patru cu un cuvant obisnuit in comun.
        best = scored[0][0] if scored else 0
        # Fara niciun produs apropiat (o marca noua) raman toate produsele de acest fel: grupa lor obisnuita.
        return [product for score, product in scored if not best or score >= best / 2]

    def neighbours(self, name, count=5):
        """Produsele noastre de acelasi fel cu articolul: dupa cuvintele rare pe care le au in comun (marca, felul)."""
        asked = tokens(name)
        scored = []
        for product, own, _, _ in self.rows:
            shared = [word for word in asked & own if not SPEC.match(word) and not word.isdigit()]
            if shared:
                scored.append((sum(1 / self.weight[word] for word in shared) + 0.2 * len(shared), product))
        scored.sort(key=lambda row: (-row[0], row[1].id))
        return [product for _, product in scored[:count]]


def unit_of(unit):
    text = str(unit or "").strip().lower()
    return UNITS.get(text, text.rstrip(".") or "buc")


def is_service(name, unit):
    low = str(name).strip().lower()
    return unit_of(unit) in SERVICE_UNITS or low.startswith(SERVICE_WORDS)


def draft_name(name, kind_word=""):
    """Denumirea produsului nou, in stilul nostru: felul produsului in fata, apoi marca si modelul, apoi cel mult trei
    specificatii despartite prin virgula. Numarul de articol si semnele puse de furnizor in fata dispar."""
    text = " ".join(str(name).split()).lstrip(".,;:-| ")
    text = re.sub(r"^\d{4,}\s+(?=[A-Za-zА-Яа-я])", "", text)
    # Virgula zecimala („22,5W”) nu desparte specificatii.
    text = specs.DECIMAL.sub(".", text)
    for short, full in SHORTHAND:
        if text.lower().startswith(short):
            text = full + text[len(short):]
            break
    # Parantezele furnizorului devin virgule: ce e in ele sunt tot specificatii.
    text = re.sub(r"\s*[()]\s*", ", ", text)
    text = re.sub(r"\s*,\s*", ", ", text)
    parts = [part.strip() for part in text.split(", ") if part.strip()]
    main, rest = (parts[0], parts[1:]) if parts else ("", [])
    if kind_word:
        words = main.split()
        lowered = [word.lower().strip('"') for word in words]
        # Felul poate avea doua cuvinte („Network Cam”): se cauta ultimul lui cuvant, cel care spune ce e produsul.
        last = kind_word.split()[-1].lower()
        if main.lower().startswith(kind_word.lower()) or last in lowered[:3]:
            pass
        elif last in lowered:
            # Felul produsului e scris de furnizor mai incolo in denumire: la noi sta in fata, o singura data.
            words.pop(lowered.index(last))
            main = f"{kind_word} {' '.join(words)}"
        else:
            main = f"{kind_word} {main}"
    result = main
    for spec in rest[:3]:
        if len(result) + len(spec) + 2 > MAX_NAME:
            break
        result = f"{result}, {spec}"
    return result[:250].strip()


def draft(line, catalog, like=None):
    """Ciorna produsului nou: denumire, grupa, unitate si fel. like = produsul nostru cel mai apropiat gasit la
    potrivire (cel propus sau primul dintre cele apropiate): grupa si felul se iau de la el; fara el, de la produsele
    care au in comun cu articolul cuvintele rare."""
    service = is_service(line.name, line.unit)
    near = [] if service else catalog.neighbours(line.name, 12)
    group = kind_word = None
    if like is not None and not service:
        near = [like]
    # Daca denumirea incepe deja cu un fel de produs de-al nostru (Notebook, Monitor), grupa se ia doar de la
    # produsele de acelasi fel si nu se mai pune alt cuvant in fata.
    plain = draft_name(line.name).split()
    own_kind = plain[0] if plain and catalog.kinds[plain[0].lower()] >= 3 else ""
    # Felul spus limpede de furnizor (AIO, NB) bate ce reiese din primul cuvant sau din produsele apropiate.
    told = specs.kind_of(line.name)
    if told and catalog.kinds[told.lower()] >= 3:
        own_kind = told
        near = catalog.of_kind(told, line.name)
        votes = Counter(product.group_id for product in near[:5] if product.group_id)
        group = votes.most_common(1)[0][0] if votes else None
    elif own_kind:
        near = [product for product in near if product.name.lower().startswith(own_kind.lower() + " ")]
        votes = Counter(product.group_id for product in near[:5] if product.group_id)
        group = votes.most_common(1)[0][0] if votes else None
    elif near:
        near = near[:5]
        votes = Counter(product.group_id for product in near if product.group_id)
        group = votes.most_common(1)[0][0] if votes else None
        firsts = Counter(catalog.kind_of(product.name) for product in near if product.name.split())
        word, seen = firsts.most_common(1)[0]
        # Felul produsului se pune in fata doar daca cele mai multe produse apropiate incep cu el.
        kind_word = word if seen * 2 > len(near) and not re.search(r"\d", word) else None
    # Felurile cu tipar propriu (notebook, All-in-One, monitor, TV) se scriu dupa el; celelalte, dupa regula generala.
    name = specs.styled(specs.kind_of(line.name, own_kind or kind_word or ""), line.name) if not service else ""
    return {
        "name": name or draft_name(line.name, kind_word or ""), "group": group, "unit": unit_of(line.unit),
        "kind": "service" if service else "goods", "tracks_serials": not service, "warranty_months": None if service else 24,
    }


def _link_fits(line, product_name):
    """Legatura invatata ramane sigura doar daca articolul si produsul au macar un cuvant adevarat in comun."""
    shared = tokens(line.name) & tokens(product_name)
    # Culoarea o au in comun produse fara nicio legatura (un All-in-One negru si o tastatura neagra).
    return any(not SPEC.match(word) and not word.isdigit() and word not in COLOR_WORDS for word in shared)


COLOR_WORDS = {word.lower() for pair in specs.COLORS.items() for word in pair}


def _supplier_links(partner):
    """Legaturile invatate de la furnizor: dupa (cod, denumire) si, cand codul e unul adevarat, doar dupa cod."""
    links, by_code = {}, {}
    if partner is not None:
        for link in SupplierProduct.objects.filter(partner=partner).select_related("product"):
            links[(link.code, link.name)] = link.product
            if real_code(link.code):
                by_code.setdefault(link.code.strip(), link.product)
    return links, by_code


def _refused(supplier_idno):
    """{denumirea articolului: produsele refuzate de om pentru el}."""
    refused = {}
    for name, product_id in RefusedMatch.objects.filter(supplier_idno=supplier_idno).values_list("name", "product_id"):
        refused.setdefault(name, set()).add(product_id)
    return refused


def _own_codes(lines):
    """Produsele noastre al caror cod sau cod de bare e chiar codul scris de furnizor pe factura."""
    codes = {line.code.strip() for line in lines if real_code(line.code)}
    own = {product.code: product for product in Product.objects.filter(disabled=False, code__in=codes)}
    for product in Product.objects.filter(disabled=False, barcode__in=codes).exclude(barcode=""):
        own.setdefault(product.barcode, product)
    return own


def _learned(line, product, sure, unsure):
    """Legatura invatata: sigura daca denumirile au ceva in comun, altfel doar propusa."""
    return (product, "known", sure) if _link_fits(line, product.name) else (product, "proposed", unsure)


def _exact_match(line, no, links, by_code, own):
    """Potrivirea fara ghicit: ales inainte, legatura invatata, acelasi cod. None cand nu e niciuna."""
    code = line.code.strip()
    learned = links.get((line.code, line.name))
    if line.product_id and line.product_id not in no:
        return _learned(line, line.product, "ales la o factură dinainte",
                        "ales la o factură dinainte, dar denumirile nu seamănă: verifică")
    if learned is not None and learned.id not in no:
        return _learned(line, learned, "același articol de la acest furnizor",
                        "legătură învățată, dar denumirile nu seamănă: verifică")
    if code in by_code and by_code[code].id not in no:
        return by_code[code], "known", f"același cod de articol la acest furnizor ({code})"
    if code in own and own[code].id not in no:
        return own[code], "known", "codul furnizorului este codul sau codul de bare al produsului"
    return None


def _name_match(line, catalog, no):
    """Potrivirea dupa denumire: produsul propus (sau sigur, cand modelul il arata), treapta, motivul si cele apropiate."""
    ranked = [row for row in catalog.ranked(line.name) if row[2].id not in no]
    candidates = [{"product": row[2].id, "name": row[2].name} for row in ranked[:3]]
    # Un produs cu alt model nu se propune: ramane doar in lista celor apropiate, de ales cu ochii.
    ranked = [row for row in ranked if not row[3]]
    # La servicii denumirile seamana intre ele fara sa fie acelasi serviciu: nu se propune nimic dupa nume.
    if is_service(line.name, line.unit) or not ranked:
        return None, "none", "", candidates
    score, same, best, _ = ranked[0]
    alone = len(ranked) == 1 or ranked[1][0] < score - 0.1
    only = catalog.unique_model(same)
    shown = (only or max(same, key=lambda word: (sum(ch.isdigit() for ch in word), len(word)))).upper() if same else ""
    if only:
        return best, "known", f"același model, doar la acest produs: {shown}", candidates
    if same and alone and score - 1 >= SURE:
        return best, "known", f"același model: {shown}", candidates
    if same:
        return best, "proposed", f"același model ({shown}), dar sunt mai multe produse apropiate", candidates
    return best, "proposed", "denumire asemănătoare", candidates


def for_invoice(incoming):
    """Pentru fiecare rand al facturii: produsul gasit, treapta (known, proposed, none), de unde vine potrivirea,
    alte produse apropiate si, cand nu e gasit nimic, ciorna produsului nou."""
    partner = Partner.objects.filter(fiscal_code=incoming.supplier_idno).first()
    lines = list(incoming.lines.all())
    links, by_code = _supplier_links(partner)
    refused = _refused(incoming.supplier_idno)
    own = _own_codes(lines)
    catalog = Catalog() if lines else None  # catalogul se incarca doar cand factura are randuri
    rows = []
    for line in lines:
        # Ce a refuzat omul pentru acest articol nu se mai propune, nici dintr-o legatura veche, nici dupa nume.
        no = refused.get(line.name, set())
        exact = _exact_match(line, no, links, by_code, own)
        if exact is not None:
            (product, state, reason), candidates = exact, []
        else:
            product, state, reason, candidates = _name_match(line, catalog, no)
        # Ciorna produsului nou sta pe fiecare rand: daca produsul gasit nu e cel bun, „Produs nou” o are gata.
        nearest = next((row[2] for row in catalog.ranked(line.name) if row[2].id not in no), None)
        close = product or nearest if state != "known" or product else None
        rows.append({
            "line": line.id, "product": product.id if product else None, "state": state, "reason": reason,
            # La un rand recunoscut produsul gasit nu se mai repeta printre cele apropiate.
            "candidates": candidates if state == "proposed" or not product
            else [item for item in candidates if item["product"] != product.id],
            "draft": draft(line, catalog, like=close),
        })
    supplier = None
    if partner is None:
        supplier = {"name": styled_name(incoming.supplier_name), "fiscal_code": incoming.supplier_idno, "kind": "organization"}
    return {"partner": partner.id if partner else None, "supplier": supplier, "lines": rows}
