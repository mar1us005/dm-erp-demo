"""Preturile concurentilor: citirea listelor de produse si a paginilor, potrivirea cu produsele noastre, API-ul."""
from decimal import Decimal

import pytest

from catalog.models import Product
from insights import competitors
from insights.models import CompetitorOffer, CompetitorUrl

from .conftest import D1
from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db

SITEMAP = """<?xml version="1.0"?><urlset>
<url><loc>https://shop.test/product/27-benq-gw2790p-black-ips</loc><lastmod>2026-11-19</lastmod></url>
<url><loc>https://shop.test/product/24-benq-gw2490-black</loc></url>
<url><loc>https://shop.test/ru/product/27-benq-gw2790p-black-ips</loc></url>
<url><loc>https://shop.test/product/lenovo-v15-g4-iru-156-i5-13420h-8gb-512gb</loc></url>
<url><loc>https://shop.test/product/lenovo-v15-g4-iru-156-i5-13420h-16gb-512gb</loc></url>
<url><loc>https://shop.test/category/monitoare</loc></url>
</urlset>"""


def page(name, price, stock="InStock", kind="Product"):
    return ('<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"%s","name":"%s",'
            '"sku":"1","offers":{"@type":"Offer","price":"%s","priceCurrency":"MDL","availability":"https://schema.org/%s"}}'
            "</script></head></html>") % (kind, name.replace('"', '\\"'), price, stock)


PAGES = {
    "https://shop.test/product/27-benq-gw2790p-black-ips": page('Monitor BenQ GW2790P 27" IPS Black', "2899.00"),
    "https://shop.test/product/lenovo-v15-g4-iru-156-i5-13420h-8gb-512gb": page("Lenovo V15 G4 IRU 15.6'' i5-13420H 8GB 512GB", "9499", "OutOfStock"),
    "https://shop.test/product/lenovo-v15-g4-iru-156-i5-13420h-16gb-512gb": page("Lenovo V15 G4 IRU 15.6'' i5-13420H 16GB 512GB", "10999"),
}


class Web:
    """Internetul de proba: tine minte ce s-a cerut si raspunde din paginile de mai sus."""

    def __init__(self, pages=None, banned=()):
        self.pages, self.banned, self.asked = {**PAGES, **(pages or {})}, banned, []

    def allowed(self, url):
        return not any(part in url for part in self.banned)

    def text(self, url):
        self.asked.append(url)
        if url not in self.pages:
            raise competitors.Gone(url)
        return self.pages[url]

    def lines(self, url):
        self.asked.append(url)
        yield from SITEMAP.splitlines()


SITE = {"title": "Shop", "sitemaps": ["https://shop.test/sitemap.xml"], "only": "/product/", "skip": "/ru/"}


@pytest.fixture
def shop(monkeypatch):
    monkeypatch.setattr(competitors, "SITES", {"shop": SITE})
    monkeypatch.setattr(competitors, "PAUSE", 0)
    return Web()


@pytest.fixture
def goods(receipt):
    monitor = Product.objects.create(code="PRO.000101", name='Monitor 27" BenQ GW2790P, IPS, Black', sale_price=Decimal("3100"))
    laptop = Product.objects.create(code="PRO.000102", name='Notebook Lenovo V15 G4 IRU, 15.6", i5-13420H, 8Gb, 512Gb', sale_price=Decimal("9900"))
    idle = Product.objects.create(code="PRO.000103", name='Monitor 24" BenQ GW2490, Black')
    receipt(D1, "2", "100", item=monitor)
    receipt(D1, "1", "100", item=laptop)
    return monitor, laptop, idle


def test_price_is_read_from_the_product_data_of_a_page():
    offer = competitors.read_page(page("Căști Logitech H110", "289.00"))
    assert offer == {"name": "Căști Logitech H110", "price": Decimal("289.00"), "code": "", "gtin": "", "currency": "MDL", "in_stock": True, "note": ""}
    assert competitors.read_page(page("Band", "10").replace('"MDL"', '"лей"'))["currency"] == "MDL"
    assert competitors.read_page(page("Xiaomi Band", "1479", "OutOfStock", kind="product"))["in_stock"] is False
    assert competitors.read_page("<html><body>fara date</body></html>") is None
    meta = '<meta property="og:title" content="Casti X"><meta property="product:price:amount" content="150"><meta property="product:availability" content="in stock">'
    assert competitors.read_page(meta) == {"name": "Casti X", "price": Decimal("150"), "code": "", "gtin": "", "currency": "MDL", "in_stock": True, "note": ""}


def test_only_products_with_stock_or_recent_sales_are_followed(goods):
    monitor, laptop, idle = goods
    assert {product.id for product in competitors.tracked()} == {monitor.id, laptop.id}


def test_site_list_is_kept_without_the_pages_the_site_rules_out(shop):
    assert competitors.refresh_urls("shop", shop) == 4
    urls = set(CompetitorUrl.objects.values_list("url", flat=True))
    assert "https://shop.test/ru/product/27-benq-gw2790p-black-ips" not in urls and "https://shop.test/category/monitoare" not in urls
    banned = Web(banned=("gw2490",))
    competitors.refresh_urls("shop", banned)
    assert not CompetitorUrl.objects.filter(url__contains="gw2490").exists()


def test_pages_are_found_by_model_or_by_brand_and_series_and_then_read(shop, goods):
    monitor, laptop, _ = goods
    competitors.refresh_urls("shop", shop)
    result = competitors.read_offers(shop)
    assert result["read"] == 3 and result["failed"] == 0
    found = CompetitorOffer.objects.get(product=monitor)
    assert (found.price, found.in_stock, found.state, found.site) == (Decimal("2899.00"), True, "auto", "shop")
    states = {offer.name[-10:]: offer.state for offer in CompetitorOffer.objects.filter(product=laptop)}
    # Acelasi notebook cu alta memorie nu e acelasi produs.
    assert states == {" 8GB 512GB": "auto", "16GB 512GB": "other"}
    # Doar paginile de produs ale produselor urmarite au fost cerute, nu tot site-ul.
    assert not any("gw2490" in url for url in shop.asked)


def test_summary_gives_the_lowest_price_in_stock_and_keeps_human_decisions(shop, goods):
    monitor, laptop, _ = goods
    competitors.refresh_urls("shop", shop)
    competitors.read_offers(shop)
    api = api_for(user_with_role("contabil", "accountant"))
    data = api.get("/api/competitors/").data
    assert data["sites"] == [{"code": "shop", "title": "Shop"}]
    row = data["products"][str(monitor.id)]
    assert (Decimal(row["min"]), row["site"], row["count"], row["in_stock"]) == (Decimal("2899.00"), "shop", 1, True)
    # Notebook-ul e doar fara stoc la concurent: pretul se arata, marcat.
    assert data["products"][str(laptop.id)]["in_stock"] is False
    wrong = CompetitorOffer.objects.get(product=monitor)
    assert api.patch(f"/api/competitors/offers/{wrong.id}/", {"state": "refused"}, format="json").status_code == 200
    assert str(monitor.id) not in api.get("/api/competitors/").data["products"]
    # O noua citire nu readuce ce a refuzat omul.
    competitors.read_offers(shop, force=True)
    assert CompetitorOffer.objects.get(pk=wrong.id).state == "refused"
    rows = api.get(f"/api/competitors/{monitor.id}/").data["offers"]
    assert [(row["state"], row["site_title"]) for row in rows] == [("refused", "Shop")]


def test_page_that_disappeared_is_marked_and_a_blocked_site_stops(shop, goods):
    monitor, _, _ = goods
    competitors.refresh_urls("shop", shop)
    competitors.read_offers(shop)
    gone = Web()
    del gone.pages["https://shop.test/product/27-benq-gw2790p-black-ips"]
    competitors.read_offers(gone, force=True)
    assert CompetitorOffer.objects.get(product=monitor).gone is True
    assert str(monitor.id) not in api_for(user_with_role("contabil", "accountant")).get("/api/competitors/").data["products"]

    class Blocked(Web):
        def text(self, url):
            raise competitors.Blocked("verificare anti-bot")

    result = competitors.read_offers(Blocked(), force=True)
    assert result["blocked"] == ["shop"] and result["read"] == 0


@pytest.mark.parametrize("theirs, state", [
    ("Căști Logitech H110", "auto"),
    ("Casti Lenovo H110", "other"),
    ("Smart Hub TP-LINK Tapo H110, Alb", "other"),
    ("ASUS H110M-D, Socket 1151, Intel H110, Dual 2xDDR4", "other"),
])
def test_same_model_number_of_another_brand_is_not_our_product(theirs, state):
    assert competitors.judge("Headset Logitech H110, Grey", theirs) == state


def test_router_with_a_hyphenated_brand_is_recognised():
    assert competitors.judge("Router TP-LINK TL-WR841N", "Router fără fir TP-LINK TL-WR841N Alb") == "auto"
    assert competitors.judge("Router TP-LINK TL-WR841N", "Wi Fi роутер TP-Link TL-WR841N N300") == "auto"


def test_only_addresses_of_the_site_itself_are_kept_or_followed(shop, monkeypatch):
    """Lista unui site nu poate trimite cititorul spre alt server sau spre reteaua interna."""
    foreign = """<urlset>
<url><loc>http://127.0.0.1:8000/product/gw2790p-admin</loc></url>
<url><loc>https://evil.test/product/27-benq-gw2790p</loc></url>
<url><loc>http://shop.test/product/27-benq-gw2790p-http</loc></url>
<url><loc>https://shop.test.evil.test/product/27-benq-gw2790p</loc></url>
<url><loc>https://192.168.154.10/sitemap-products.xml</loc></url>
<url><loc>https://www.shop.test/product/27-benq-gw2790p-black-ips</loc></url>
</urlset>"""

    class Odd(Web):
        def lines(self, url):
            self.asked.append(url)
            yield foreign

    web = Odd()
    assert competitors.refresh_urls("shop", web) == 1
    assert list(CompetitorUrl.objects.values_list("url", flat=True)) == ["https://www.shop.test/product/27-benq-gw2790p-black-ips"]
    assert web.asked == ["https://shop.test/sitemap.xml"]
    assert competitors.same_site("https://ultra.md/product/x", "ultra.md") and competitors.same_site("https://www.ultra.md/x", "ultra.md")
    for bad in ("http://ultra.md/x", "https://ultra.md.evil.test/x", "https://127.0.0.1/x", "file:///etc/passwd", "https://user@evil.test/ultra.md"):
        assert not competitors.same_site(bad, "ultra.md")
    with pytest.raises(competitors.Blocked):
        competitors.Http("ultra.md")._open("https://127.0.0.1/robots.txt")


def test_an_oversized_or_bomb_answer_is_cut_off():
    import gzip
    import io

    class Answer(io.BytesIO):
        headers = {}

    small = Answer(gzip.compress(b"<html>ok</html>"))
    small.headers = {"Content-Encoding": "gzip"}
    assert competitors.Http._body(small) == b"<html>ok</html>"
    bomb = Answer(gzip.compress(b"0" * (competitors.MAX_PAGE + 1000)))
    bomb.headers = {"Content-Encoding": "gzip"}
    with pytest.raises(competitors.Blocked):
        competitors.Http._body(bomb)
    with pytest.raises(competitors.Blocked):
        competitors.Http._body(Answer(b"x" * (competitors.MAX_PAGE + 1)))


def test_search_now_reads_the_site_lists_first_when_they_were_never_read(shop, goods):
    """Inainte de prima citire de noapte listele sunt goale: „Cauta acum” le citeste intai, altfel nu gaseste nimic."""
    monitor, _, _ = goods
    assert CompetitorUrl.objects.count() == 0
    result = competitors.look_now(monitor, shop)
    assert result["read"] == 1 and CompetitorOffer.objects.get(product=monitor).price == Decimal("2899.00")
    asked = len(shop.asked)
    competitors.look_now(monitor, shop)
    # A doua oara listele sunt deja citite: se cere doar pagina produsului.
    assert len(shop.asked) == asked + 1


def test_ultra_products_are_kept_whatever_the_shape_of_their_address():
    assert "only" not in competitors.SITES["ultra"]


# --- Regulile luate din parserul magazinului: pret afisat, coduri, variante, istoric, reincercare ---

def test_shown_price_that_differs_from_the_page_data_is_flagged():
    html = page("Xiaomi Smart Band", "1209") + '<div class="product-body"><ins><span class="amount">1 479</span>лей</ins></div>'
    found = competitors.read_page(html, "atehno")
    assert found["price"] == Decimal("1479") and "1209" in found["note"] and "1479" in found["note"]
    same = page("Casti", "289.00") + '<p class="xp-price">289 <span>lei</span></p>'
    assert competitors.read_page(same, "xstore")["note"] == ""
    ultra = page("Router", "364") + '<div class="product-purchase-card__new-price">399&nbsp;lei</div>'
    assert competitors.read_page(ultra, "ultra")["price"] == Decimal("399")
    # Un site fara regula pentru pretul afisat ramane cu pretul din datele paginii.
    assert competitors.read_page(page("Cablu", "110"), "neocomputer")["note"] == ""


def test_offer_with_a_differing_shown_price_waits_for_confirmation(shop, goods):
    monitor, _, _ = goods
    url = "https://shop.test/product/27-benq-gw2790p-black-ips"
    web = Web({url: PAGES[url] + '<p class="xp-price">3 099 lei</p>'})
    competitors.SITES["shop"]["shown"] = "xstore"
    competitors.refresh_urls("shop", web)
    competitors.read_offers(web)
    offer = CompetitorOffer.objects.get(product=monitor)
    assert (offer.state, offer.price) == ("doubt", Decimal("3099")) and "2899" in offer.note


def test_ean_and_maker_code_decide_identity():
    assert competitors.gtin("4718755091353") and not competitors.gtin("4718755091354") and not competitors.gtin("12345")
    ours = "Headset Logitech H110, Grey"
    assert competitors.judge(ours, "Casti Lenovo H110", our_code="5099206022423", their_gtin="5099206022423") == "auto"
    assert competitors.judge(ours, "Căști Logitech H110", our_code="5099206022423", their_gtin="4718755091353") == "other"
    # Codul nostru nu e un EAN adevarat: se judeca dupa denumire, ca pana acum.
    assert competitors.judge(ours, "Căști Logitech H110", our_code="H110-X", their_gtin="4718755091353") == "auto"
    # Codul producatorului de la ei, regasit in denumirea noastra, confirma produsul chiar daca denumirea lor nu are modelul.
    assert competitors.judge('Monitor 27" BenQ GW2790P, IPS, Black', "Monitor BenQ 27 inch negru", their_mpn="GW2790P") == "auto"


@pytest.mark.parametrize("ours, theirs, state", [
    ("Video Card ASUS RTX 4070 Dual 12Gb", "ASUS RTX 4070 Ti Dual 12GB", "other"),
    ("Video Card ASUS RTX 4070 Super Dual 12Gb", "ASUS Dual RTX 4070 Super 12GB", "auto"),
    ("Smartphone Xiaomi Redmi Note 13 8/256Gb", "Xiaomi Redmi Note 13 Pro 8/256GB", "other"),
    ("Router TP-LINK TL-WR841N", "Router fără fir TP-LINK TL-WR841N Alb", "auto"),
    ("Mouse Logitech M185 Wireless, Grey", "Mouse Logitech M185 Wireless Red", "other"),
    ("Mouse Logitech M185 Wireless, Grey", "Mouse Logitech M185 Wireless gri", "auto"),
])
def test_another_variant_or_colour_is_another_product(ours, theirs, state):
    assert competitors.judge(ours, theirs) == state


def test_price_history_keeps_only_the_changes(shop, goods):
    monitor, _, _ = goods
    url = "https://shop.test/product/27-benq-gw2790p-black-ips"
    competitors.refresh_urls("shop", shop)
    competitors.read_offers(shop)
    competitors.read_offers(shop, force=True)
    offer = CompetitorOffer.objects.get(product=monitor)
    assert [row["price"] for row in offer.history] == ["2899.00"]
    cheaper = Web({url: page('Monitor BenQ GW2790P 27" IPS Black', "2749.00")})
    competitors.read_offers(cheaper, force=True)
    offer.refresh_from_db()
    assert [row["price"] for row in offer.history] == ["2899.00", "2749.00"]
    row = api_for(user_with_role("contabil", "accountant")).get(f"/api/competitors/{monitor.id}/").data["offers"][0]
    assert Decimal(row["previous"]["price"]) == Decimal("2899.00") and len(row["history"]) == 2


def test_busy_site_is_asked_again_before_giving_up(monkeypatch):
    import io
    import urllib.error

    monkeypatch.setattr(competitors, "RETRY_WAIT", 0)
    calls = []

    class Opener:
        def __init__(self, fail):
            self.fail = fail

        def open(self, request, timeout=None):
            calls.append(request.full_url)
            if len(calls) <= self.fail:
                raise urllib.error.HTTPError(request.full_url, 503, "busy", {}, io.BytesIO(b""))
            return "raspuns"

    web = competitors.Http("ultra.md")
    web.opener = Opener(fail=2)
    assert web._open("https://ultra.md/product/x") == "raspuns" and len(calls) == 3
    calls.clear()
    web.opener = Opener(fail=9)
    with pytest.raises(competitors.Blocked):
        web._open("https://ultra.md/product/x")
    assert len(calls) == 3


def test_shown_price_search_stays_fast_on_a_hostile_page():
    import time

    hostile = page("X", "10") + ('<div class="product-body"><script>' * 60000) + ('<p class="xp-price">' * 60000)
    started = time.perf_counter()
    for rule in ("atehno", "xstore", "ultra"):
        competitors.shown_price(hostile, rule)
    competitors.read_page('<script type="application/ld+json">{' * 100000, "ultra")
    assert time.perf_counter() - started < 1.0


def test_many_prices_are_saved_in_one_request_and_all_or_nothing(goods):
    from catalog.models import PriceList

    monitor, laptop, _ = goods
    retail, _ = PriceList.objects.get_or_create(is_default=True, defaults={"name": "Retail"})
    api = api_for(user_with_role("contabil", "accountant"))
    done = api.post("/api/prices/bulk/", {"price_list": retail.id, "items": [[monitor.id, "2889"], [laptop.id, "9499.50"]]}, format="json")
    assert done.status_code == 200 and done.data["saved"] == 2
    monitor.refresh_from_db()
    laptop.refresh_from_db()
    assert (monitor.sale_price, laptop.sale_price) == (Decimal("2889"), Decimal("9499.50"))
    bad = api.post("/api/prices/bulk/", {"price_list": retail.id, "items": [[monitor.id, "100"], [laptop.id, "abc"]]}, format="json")
    assert bad.status_code == 400
    monitor.refresh_from_db()
    assert monitor.sale_price == Decimal("2889")


def test_summary_says_when_the_prices_were_last_read(shop, goods):
    api = api_for(user_with_role("contabil", "accountant"))
    assert api.get("/api/competitors/").data["read_at"] is None
    competitors.refresh_urls("shop", shop)
    competitors.read_offers(shop)
    assert api.get("/api/competitors/").data["read_at"] is not None


# --- Reguli gasite la proba pe site-urile reale ---

@pytest.mark.parametrize("ours, theirs, where, state", [
    # „M185” e un model, nu o specificatie: alt mouse Logitech nu e acelasi produs.
    ("Mouse Logitech M185 Wireless, Grey", "Mouse Logitech M185", "", "auto"),
    ("Mouse Logitech M185 Wireless, Grey", "Wireless Mouse Logitech MX Master 3S, Grey", "wireless mouse logitech mx master 3s grey", "other"),
    ("Mouse Logitech M185 Wireless, Grey", "Wireless Mouse Logitech M310, Dark Grey", "", "other"),
    # Un model lung si marca ajung, chiar daca seria („Back-UPS”) lipseste la ei; modelul cu sufix e alt produs.
    ("UPS APC Back-UPS BX1200MI", "UPS APC BX1200MI", "apc bx1200mi", "auto"),
    ("UPS APC Back-UPS BX1200MI", "UPS APC Back-UPS BX1200MI-GR", "", "other"),
    # Configuratia din adresa paginii se citeste si scrisa cu litere mici; fara configuratie la ei, omul confirma.
    ('Notebook Lenovo V15 G4 IRU, 15.6", i5-13420H, 8Gb, 512Gb', "Laptop Lenovo V15 G4 IRU 83A10051RU",
     "lenovo v15 g4 iru black 15 6 i5 1335u 8gb ram 512gb ssd", "other"),
    ('Notebook Lenovo V15 G4 IRU, 15.6", i5-13420H, 8Gb, 512Gb', "Laptop Business Lenovo V15 G4 IRU Negru", "", "doubt"),
    ("Apple iPhone 15 128Gb, Black", "Apple iPhone 15", "", "doubt"),
    ("Apple iPhone 15 128Gb, Black", "Apple iPhone 15 - 128GB, Black", "", "auto"),
    # Un cartus compatibil nu e cel original; o husa nu e telefonul.
    ("Cartridge HP 85A (CE285A)", "Cartridge for Canon 725 (HP CE285A) Compatible, Black", "", "other"),
    ("Apple iPhone 15 128Gb, Black", "Husă tip carte Nillkin Apple iPhone 15 Qin Pro Negru", "", "other"),
    # Aceeasi placa video de la aceeasi marca, dar alta serie, e alt produs.
    ("Video Card ASUS Dual RTX 4060 8Gb", "ASUS Dual GeForce RTX 4060 8GB", "", "auto"),
    ("Video Card ASUS Dual RTX 4060 8Gb", "ASUS TUF Gaming GeForce RTX 4060 8GB", "", "other"),
    # Adresa paginii spune un produs, dar pagina vinde altceva: denumirea hotaraste.
    ("Video Card ASUS Dual RTX 4060 8Gb", "Geanta foto Lowepro Flipside 500 AW II, Black", "asus dual geforce rtx 4060 evo oc edition 8gb", "other"),
    # Culoarea scrisa in romana, varianta 5G si setul cu accesorii sunt alt produs.
    ("Mouse Logitech M185 Wireless, Grey", "Mouse Logitech M185 Roșu", "", "other"),
    ("Mouse Logitech M185 Wireless, Grey", "Mouse Logitech M185 Albastru", "", "other"),
    ("Smartphone Xiaomi Redmi Note 13 8/256Gb, Black", "Xiaomi Redmi Note 13 5G, Black", "xiaomi redmi note 13 5g 8 256gb black", "other"),
    ("Smartphone Xiaomi Redmi Note 13 8/256Gb, Black", "Sticlă de protecție Xcover Xiaomi Redmi Note 13 Full Glue", "", "other"),
    ("Printer Canon i-SENSYS LBP6030B", "Printer Canon i-Sensys LBP6030B BUNDLE Black, A4", "", "other"),
    ("Printer Canon i-SENSYS LBP6030B", "Imprimantă Canon i-SENSYS LBP6030B", "", "auto"),
])
def test_rules_found_on_the_real_sites(ours, theirs, where, state):
    assert competitors.judge(ours, theirs, where=where) == state


def test_products_without_a_model_code_are_still_found_in_the_site_lists():
    wanted = {
        "Smartphone Xiaomi Redmi Note 13 8/256Gb, Black": "https://shop.test/product/xiaomi-redmi-note-13-8-256gb-black",
        "SSD 1TB Samsung 990 PRO, M.2, PCIe": "https://shop.test/product/samsung-990-pro-1tb-m2-nvme",
        "Router MikroTik hAP ax2": "https://shop.test/product/mikrotik-hap-ax2-c52ig-5haxd2haxd",
        "Video Card ASUS Dual RTX 4060 8Gb": "https://shop.test/product/asus-dual-geforce-rtx-4060-8gb-gddr6",
    }
    for url in [*wanted.values(), "https://shop.test/product/samsung-980-evo-500gb", "https://shop.test/product/xiaomi-redmi-12"]:
        CompetitorUrl.objects.create(site="shop", url=url, slug=url.rsplit("/", 1)[-1])
    products = [Product.objects.create(code=f"P{index}", name=name) for index, name in enumerate(wanted)]
    found = competitors.candidates(products)
    for product in products:
        assert found.get((product.id, "shop")) == [wanted[product.name]], product.name


def test_a_price_far_from_ours_waits_for_confirmation(shop, goods):
    monitor, _, _ = goods
    url = "https://shop.test/product/27-benq-gw2790p-black-ips"
    cheap = Web({url: page('Monitor BenQ GW2790P 27" IPS Black', "890.00")})
    competitors.refresh_urls("shop", cheap)
    competitors.read_offers(cheap)
    offer = CompetitorOffer.objects.get(product=monitor)
    # Prețul nostru e 3100: 890 e prea departe ca să fie luat de bun fără un om.
    assert offer.state == "doubt" and "3100" in offer.note.replace(".", "").replace(" ", "")
