"""Recunoasterea produselor dupa model si crearea in stilul nomenclatorului: cazuri luate din facturile reale."""
from decimal import Decimal

import pytest

from catalog.models import Product, ProductGroup
from efactura import matching
from efactura.models import IncomingInvoice, IncomingLine, SupplierProduct
from partners.naming import styled_name

from .conftest import D1
from .helpers import api_for, user_with_role


@pytest.fixture
def bill(company, vendor):
    vendor.fiscal_code = "1003600000003"
    vendor.save()
    return IncomingInvoice.objects.create(
        company=company, seria="EBB", number="9", issued_on=D1, supplier_idno="1003600000003", supplier_name="Furnizor SRL",
        total=Decimal("120"), vat_total=Decimal("20"), xml="<x/>",
    )


def line(bill, code, name, unit="buc."):
    return IncomingLine.objects.create(invoice=bill, code=code, name=name, unit=unit, qty=Decimal("1"), price=Decimal("100"), vat_rate=Decimal("20"))


def group(*names):
    parent = None
    for name in names:
        parent, _ = ProductGroup.objects.get_or_create(name=name, parent=parent)
    return parent


def item(code, name, into=None):
    return Product.objects.create(code=code, name=name, group=into)


def found(bill):
    return {row["line"]: row for row in matching.for_invoice(bill)["lines"]}


def match(bill, *args, **kwargs):
    """Adauga randul in factura si intoarce potrivirea lui."""
    row = line(bill, *args, **kwargs)
    return found(bill)[row.id]


def test_row_number_in_the_code_field_is_not_an_article_code(bill, vendor):
    mouse = item("PRO.000001", "Mouse Logitech M185")
    SupplierProduct.objects.create(partner=vendor, code="1", name="Logitech M185 Wireless Mouse", product=mouse)
    assert match(bill, "1", "Scaun de birou ergonomic")["state"] == "none"


def test_real_article_code_still_recognises_a_renamed_article(bill, vendor):
    headset = item("PRO.000002", "Headset Poly Blackwire 3210, USB-C")
    SupplierProduct.objects.create(partner=vendor, code="8X214A6", name="Poly Blackwire 3210 Mono USB-C", product=headset)
    renamed = line(bill, "8X214A6", "Poly Blackwire 3210 Mono USB-C Headset +USB-C/A Adapter (Bulk)")
    assert (found(bill)[renamed.id]["state"], found(bill)[renamed.id]["product"]) == ("known", headset.id)


def test_learned_link_with_nothing_in_common_is_shown_for_checking(bill, vendor):
    filter_ = item("PRO.000364", "6.959-130.0 Filtru pt. aspirator (5st)")
    name = "BIOSTAR Gaming Radeon RX 550  /  4GB GDDR5 128Bit"
    SupplierProduct.objects.create(partner=vendor, code="BS VA5505RF41", name=name, product=filter_)
    row = match(bill, "BS VA5505RF41", name)
    assert (row["state"], row["product"]) == ("proposed", filter_.id)
    assert "verifică" in row["reason"]


def test_same_model_in_a_long_supplier_description_is_recognised(bill):
    monitors = group("Periferice", "Monitor", '27"')
    ours = item("PRO.003363", 'Monitor 27" BenQ GW2790P, IPS, Black', monitors)
    item("PRO.003364", 'Monitor 27" BenQ GW2780, IPS, Black', monitors)
    row = match(bill, "1", '27" BenQ GW2790P, Black, IPS, 1920x1080,120Hz, 1msMPRT, 250cd, CR1500:1, HDMI+DP, Spkrs')
    assert (row["state"], row["product"]) == ("known", ours.id)
    assert "GW2790P" in row["reason"].upper()


def test_two_products_of_the_same_model_are_only_proposed(bill):
    magenta = item("PRO.003361", "Cartridge Canon 069H, Magenta")
    item("PRO.003362", "Cartridge Canon 069H, Cyan")
    row = match(bill, "2", "Canon 069H toner cartridge")
    assert row["state"] == "proposed" and row["product"] in (magenta.id, magenta.id + 1)
    assert len(row["candidates"]) == 2


def test_specifications_alone_do_not_make_a_match(bill):
    item("PRO.000010", "Memorie 16Gb DDR4 Kingston, 3200MHz")
    row = match(bill, "3", "Notebook Acer Aspire 5, 16Gb, 512Gb, 3200MHz")
    assert row["state"] == "none"


def test_new_product_is_drafted_in_the_style_of_the_nomenclator(bill):
    monitors = group("Periferice", "Monitor", '32" și peste')
    item("PRO.001958", 'Monitor 32" LG 32GK650F-B, Black', monitors)
    item("PRO.002278", 'Monitor 34" SAMSUNG C34H890WG, Gray', monitors)
    item("PRO.002279", 'Monitor 32" SAMSUNG S32A600, Black', monitors)
    row = match(bill, "1", '32" SAMSUNG ViewFinity S7 S32D700, Black,VA,3840x2160,60Hz,5ms,350cd,HDR10,MegaDCR,HDMI+DP,Pivot')
    draft = row["draft"]
    assert row["state"] == "none"
    assert draft["name"] == 'Monitor 32" SAMSUNG ViewFinity S7 S32D700, VA, Black'
    assert (draft["group"], draft["unit"], draft["kind"], draft["tracks_serials"]) == (monitors.id, "buc", "goods", True)


def test_supplier_shorthand_and_article_numbers_are_cleaned_from_the_name(bill):
    notebooks = group("Notebook-uri", "Notebook", "Dell")
    item("PRO.002107", 'Notebook DELL Inspiron 5501, 15.6", i5-1035G1, 8Gb, 512Gb', notebooks)
    item("PRO.002108", 'Notebook DELL Latitude 3540, 15.6", i5-1335U, 16Gb, 512Gb', notebooks)
    item("PRO.002109", 'Notebook DELL Vostro 3520, 15.6", i3-1215U, 8Gb, 256Gb', notebooks)
    # Monitoarele aceleiasi marci nu trebuie sa traga notebook-ul in grupa lor.
    monitors = group("Periferice", "Monitor", '27"')
    for number in range(4):
        item(f"PRO.00300{number}", f'Monitor 27" DELL Pro Plus P272{number}D, IPS, Black', monitors)
    nb = match(bill, "1", 'NB Dell 18.0" Dell Pro Max 18 Plus MB18250 Black (Core Ultra 9 285HX 64Gb 1Tb RTX Pro 3000 12Gb Win 11)')["draft"]
    assert nb["name"].startswith("Notebook Dell Pro Max 18 Plus MB18250, 18'', Ultra 9 285HX") and nb["group"] == notebooks.id
    sw = match(bill, "1", "32495 Ubiquiti UniFi Switch 5-ports (USW-Flex-2.5G-5), 5 x 2.5GbE RJ45 Ports", unit="buc")["draft"]
    assert sw["name"].startswith("Ubiquiti UniFi Switch 5-ports") and "32495" not in sw["name"]
    dots = match(bill, "1", "..M.2 NVMe/SATA SSD Enclosure ASUS TUF Gaming A2 USB3.2 Type-C, 20Gbps")["draft"]
    assert dots["name"].startswith("M.2 NVMe/SATA SSD Enclosure")


def test_service_line_is_drafted_as_a_service(bill):
    row = match(bill, "5200", "Servicii de inregistrare a numelui din domeniu de nivelul superior .md", unit="serv")["draft"]
    assert (row["kind"], row["unit"], row["tracks_serials"]) == ("service", "serv", False)
    waste = match(bill, "110", "Transportare deseuri organizatii 9/2026", unit="m3")["draft"]
    assert waste["kind"] == "service"


@pytest.mark.parametrize("raw, ours", [
    ('S.C. "Beta Grup" S.R.L.', "BETA GRUP SRL"),
    ("Societatea cu Răspundere Limitată «Tehno Pro»", "TEHNO PRO SRL"),
    ("Î.C.S. Omega Mode S.R.L.", "ICS OMEGA MODE SRL"),
    ("Exemplu-Popa Î.I.", "EXEMPLU-POPA II"),
    ('BC "Moldova-Agroindbank" S.A.', "BC MOLDOVA-AGROINDBANK SA"),
    ("  sigmafarm   srl ", "SIGMAFARM SRL"),
    ("Ursu Maxim", "URSU MAXIM"),
    ("AITEC CA, SRL", "AITEC CA SRL"),
    ("ACADEMIA DE MUZICA, TEATRU SI ARTE PLASTICE", "ACADEMIA DE MUZICA, TEATRU SI ARTE PLASTICE"),
])
def test_agent_name_is_written_the_way_the_nomenclator_writes_it(raw, ours):
    assert styled_name(raw) == ours


def test_match_gives_the_supplier_in_our_style(bill, vendor):
    vendor.fiscal_code = ""
    vendor.save()
    bill.supplier_name = 'S.C. "Furnizor Nou" S.R.L.'
    bill.save()
    line(bill, "1", "Scaun")
    data = api_for(user_with_role("admin_style", "admin")).get(f"/api/efactura/incoming/{bill.pk}/match/").json()
    assert data["partner"] is None
    assert data["supplier"] == {"name": "FURNIZOR NOU SRL", "fiscal_code": "1003600000003", "kind": "organization"}


def test_article_code_found_in_one_product_only_is_enough(bill):
    cam = item("PRO.003100", "Network Cam EZVIZ CS-H8c-R200-8H8WKFL")
    item("PRO.003101", "Network Cam EZVIZ CS-H8c-R200-1K3KFL4GA")
    row = match(bill, "1", "CS-H8c-R200-8H8WKFL IP PT (8Mpx 4mm)", unit="шт.")
    assert (row["state"], row["product"]) == ("known", cam.id)
    assert "8H8WKFL" in row["reason"]


def test_reason_names_the_model_not_the_brand(bill):
    item("PRO.002000", "Keyboard A4Tech FS300, Mechanical, USB")
    item("PRO.002001", "Keyboard A4Tech FK10, USB")
    row = match(bill, "2", "Keyboard A4Tech FS300, Mechanical, Linear SW, 98-keys, Double-Shot Keycaps, Backlit, 1.8m, USB")
    assert row["state"] == "known" and "FS300" in row["reason"]


def test_services_are_never_proposed_by_name(bill):
    item("PRO.000900", "Servicii de consultanta")
    row = match(bill, "5200", "Servicii de inregistrare a numelui din domeniu de nivelul superior .md", unit="serv")
    assert (row["state"], row["product"]) == ("none", None)
    assert row["draft"]["kind"] == "service"


def test_product_kept_on_the_line_from_a_wrong_choice_is_shown_for_checking(bill):
    wrong = item("PRO.001339", "Accesorii NB Keyboard ACER Acer Aspire 5738Z")
    row = line(bill, "1", "Dell Pro 24 AIO QC24250 Black (23,81\" FHD IPS Ultra 7 265, 16GB, 512GB)")
    row.product = wrong
    row.save()
    got = found(bill)[row.id]
    assert (got["state"], got["product"]) == ("proposed", wrong.id) and "verifică" in got["reason"]


def test_every_row_carries_the_draft_of_a_new_product(bill):
    item("PRO.003363", 'Monitor 27" BenQ GW2790P, IPS, Black')
    row = match(bill, "1", '27" BenQ GW2790P, Black, IPS, 1920x1080,120Hz')
    assert row["state"] == "known" and row["draft"]["name"].startswith('Monitor 27" BenQ GW2790P')


def test_another_model_number_is_not_proposed(bill):
    chairs = group("Mobilier", "Chair")
    other = item("PRO.000231", "Scaun ErgoStyle 1020, negru", chairs)
    row = match(bill, "", "ErgoStyle 1084-scaun oficiu, negru ", unit="buc")
    assert (row["state"], row["product"]) == ("none", None)
    assert row["candidates"] == [{"product": other.id, "name": other.name}]
    assert row["draft"]["name"] == "Scaun ErgoStyle 1084-scaun oficiu, negru" and row["draft"]["group"] == chairs.id


def test_kind_written_later_in_the_supplier_name_moves_to_the_front(bill):
    heads = group("Periferice", "Headset")
    for number in (3210, 3220, 3225):
        item(f"PRO.00{number}", f"Headset Poly Blackwire {number}", heads)
    row = match(bill, "8X999A6", "Poly Voyager 4320 Mono USB-C Headset +USB-C/A Adapter (Bulk), Microphone noise-canceling")
    assert row["draft"]["name"] == "Headset Poly Voyager 4320 Mono USB-C +USB-C/A Adapter, Bulk"
