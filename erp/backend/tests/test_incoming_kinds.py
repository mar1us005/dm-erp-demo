"""Regulile pe feluri de produs: denumirea noua dupa tiparul nomenclatorului si controlul de configuratie."""
from decimal import Decimal

import pytest

from catalog.models import Product, ProductGroup
from efactura import matching, specs
from efactura.models import IncomingInvoice, IncomingLine

from .conftest import D1


@pytest.fixture
def bill(company, vendor):
    vendor.fiscal_code = "1003600000003"
    vendor.save()
    return IncomingInvoice.objects.create(
        company=company, seria="EBB", number="11", issued_on=D1, supplier_idno="1003600000003", supplier_name="Furnizor SRL",
        total=Decimal("120"), vat_total=Decimal("20"), xml="<x/>",
    )


def group(*names):
    parent = None
    for name in names:
        parent, _ = ProductGroup.objects.get_or_create(name=name, parent=parent)
    return parent


def item(code, name, into=None):
    return Product.objects.create(code=code, name=name, group=into)


def match(bill, name, code="1", unit="buc."):
    row = IncomingLine.objects.create(invoice=bill, code=code, name=name, unit=unit, qty=Decimal("1"), price=Decimal("100"), vat_rate=Decimal("20"))
    return next(found for found in matching.for_invoice(bill)["lines"] if found["line"] == row.id)


NB = 'NB Dell 18.0" Dell Pro Max 18 Plus MB18250 Black (Core Ultra 9 285HX 64Gb 1Tb RTX Pro 3000 12Gb Win 11)'
AIO = 'Dell Pro 24 AIO QC24250 Black (23,81" FHD IPS Ultra 7 265 2.4-5.3GHz, 16GB, 512GB, Wireless KB&MS, Win 11 Pro)'


@pytest.mark.parametrize("kind, supplier, ours", [
    ("Notebook", NB, "Notebook Dell Pro Max 18 Plus MB18250, 18'', Ultra 9 285HX, 64Gb, 1Tb, RTX Pro 3000 12Gb, Win 11"),
    ("Notebook", 'Lenovo V15 G5 IRL 15.6" IPS FHD i7-13620H 16GB 512GB SSD Arctic Grey', "Notebook Lenovo V15 G5 IRL, 15.6'' IPS, FHD, i7-13620H, 16Gb, 512Gb"),
    ("All-in-One", AIO, 'All-in-One PC, 23.8" Dell Pro 24 QC24250, FHD IPS, Ultra 7 265, 16GB, 512GB, Windows 11 Pro'),
    ("Monitor", '27" BenQ GW2790P, Black, IPS, 1920x1080,120Hz, 1msMPRT, 250cd, CR1500:1, HDMI+DP, Spkrs', 'Monitor 27" BenQ GW2790P, IPS, Black'),
    ("Monitor", '32" SAMSUNG ViewFinity S7 S32D700, Black,VA,3840x2160,60Hz,5ms', 'Monitor 32" SAMSUNG ViewFinity S7 S32D700, VA, Black'),
    ("TV", '55" LED TV Samsung QE55Q60CAUXUA, Black, 3840x2160, Smart TV, Tizen', 'TV 55" Samsung QE55Q60CAUXUA, Black, SMART, 3840x2160'),
    ("Headset", "Poly Blackwire 3210 Mono USB-C Headset", ""),
])
def test_new_name_follows_the_pattern_of_its_kind(kind, supplier, ours):
    assert specs.styled(kind, supplier) == ours


def test_kind_is_read_from_the_supplier_text_when_it_says_it():
    assert specs.kind_of(AIO, "Monitor") == "All-in-One"
    assert specs.kind_of(NB, "Monitor") == "Notebook"
    assert specs.kind_of('27" BenQ GW2790P', "Monitor") == "Monitor"


def test_configuration_is_read_from_both_ways_of_writing():
    ours = specs.read('Notebook Lenovo V15 G4 IRU, 15.6", i5-13420H, 8Gb, 512Gb')
    theirs = specs.read("Lenovo V15 G4 IRU 15,6'' FHD i5 13420H 8GB RAM 512GB SSD")
    assert (ours["diag"], ours["cpu"], ours["ram"], ours["storage"]) == ("15.6", "i5-13420H", "8", "512GB")
    assert (theirs["diag"], theirs["cpu"], theirs["ram"], theirs["storage"]) == ("15.6", "i5-13420H", "8", "512GB")
    assert not specs.conflict(theirs, ours)
    assert specs.conflict(specs.read("Lenovo V15 G4 IRU 15.6'' i5-13420H 16GB 512GB"), ours)
    assert specs.conflict(specs.read("Lenovo V15 G4 IRU 14'' i5-13420H 8GB 512GB"), ours)
    assert specs.conflict(specs.read("Lenovo V15 G4 IRU 15.6'' i7-13620H 8GB 512GB"), ours)


def test_same_notebook_with_another_memory_is_not_the_same_product(bill):
    notebooks = group("Notebook-uri", "Notebook", "Lenovo")
    small = item("PRO.003001", 'Notebook Lenovo V15 G4 IRU, 15.6", i5-13420H, 8Gb, 512Gb', notebooks)
    big = item("PRO.003002", 'Notebook Lenovo V15 G4 IRU, 15.6", i5-13420H, 16Gb, 512Gb', notebooks)
    row = match(bill, 'NB Lenovo 15.6" V15 G4 IRU Grey (Core i5-13420H 16Gb 512Gb)')
    assert (row["state"], row["product"]) == ("known", big.id)
    assert small.id in [found["product"] for found in row["candidates"]]


def test_other_capacity_or_diagonal_is_not_proposed(bill):
    item("PRO.003010", 'SSD 512GB Samsung "SM961", M.2, PCIe')
    item("PRO.003011", 'Monitor 24" DELL SE2425H, VA, Black')
    assert match(bill, 'Samsung SM961 1TB M.2 PCIe NVMe SSD')["state"] == "none"
    assert match(bill, '27" DELL SE2725H, VA, Black, 1920x1080')["state"] == "none"


def test_words_of_other_languages_and_the_model_number_find_the_product(bill):
    chair = item("PRO.003020", "Chair Office ART ErgoStyle 1084, Black", group("Mobilier", "Chair"))
    item("PRO.003021", "Chair Office ART ErgoStyle 1020, Black", group("Mobilier", "Chair"))
    row = match(bill, "ErgoStyle 1084-scaun oficiu, negru ", code="", unit="buc")
    assert (row["state"], row["product"]) == ("proposed", chair.id)


def test_new_notebook_and_all_in_one_are_drafted_with_their_specifications(bill):
    notebooks = group("Notebook-uri", "Notebook", "Dell")
    for number, cpu in ((1, "i5-1035G1"), (2, "i5-1335U"), (3, "i3-1215U")):
        item(f"PRO.00210{number}", f'Notebook DELL Inspiron 550{number}, 15.6", {cpu}, 8Gb, 512Gb', notebooks)
    aio = group("Calculatoare", "All-in-One")
    for number in (1, 2, 3):
        item(f"PRO.00220{number}", f'All-in-One PC, 27" Lenovo 27IRH{number}, QHD IPS, Ultra 7 240H, 16GB, 512GB', aio)
    nb = match(bill, NB)["draft"]
    assert nb["name"] == "Notebook Dell Pro Max 18 Plus MB18250, 18'', Ultra 9 285HX, 64Gb, 1Tb, RTX Pro 3000 12Gb, Win 11"
    assert nb["group"] == notebooks.id
    one = match(bill, AIO)["draft"]
    assert one["name"] == 'All-in-One PC, 23.8" Dell Pro 24 QC24250, FHD IPS, Ultra 7 265, 16GB, 512GB, Windows 11 Pro'
    assert one["group"] == aio.id


@pytest.mark.parametrize("text, cpu", [
    ('Notebook DELL Inspiron 5501, 15.6", i5-1035G1, 16Gb, 512Gb', "i5-1035G1"),
    ("Notebook HP EliteBook 6 G1a, 16\" IPS, WUXGA, Ryzen 7 250, 32Gb, 512Gb", "Ryzen 7 250"),
    ("Notebook DELL Pro 16 PC16250, 16.0\", Core Ultra 5 235U, 16Gb, 512Gb", "Ultra 5 235U"),
    ("Notebook HP 250 G6, 15.6'' HD, N4200, Dark Gray", "N4200"),
])
def test_processor_is_read_in_every_way_it_is_written(text, cpu):
    assert specs.read(text)["cpu"] == cpu


def test_decimal_comma_in_the_diagonal_does_not_cut_the_name():
    assert specs.styled("Monitor", '18,5" LG Flatron W1946S-BF, Wide LCD, Black') == 'Monitor 18.5" LG Flatron W1946S-BF, Black'
    assert specs.read("Notebook HP 250 G6, 15.6'' HD, N4200")["res"] == "HD"
    assert specs.read("External HDD Transcend 500Gb")["res"] == ""


def test_group_comes_from_the_same_brand_not_from_the_same_specifications(bill):
    hp = group("Notebook-uri", "Notebook", "HP")
    for number in range(5):
        item(f"PRO.00400{number}", f'Notebook HP OMEN Slim 16-an000{number}ci, 16" IPS, Ultra 7 255H, 64Gb, RTX 5070, 1Tb, Win 11 Pro', hp)
    dell = group("Notebook-uri", "Notebook", "Dell")
    item("PRO.004010", 'Notebook DELL Inspiron 5501, 15.6", i5-1035G1, 8Gb, 512Gb', dell)
    assert match(bill, NB)["draft"]["group"] == dell.id


def test_kind_of_two_words_goes_in_front_of_a_new_product(bill):
    cams = group("Supraveghere video", "Network cam", "EZVIZ")
    for number in range(9):
        item(f"PRO.00500{number}", f"Network Cam EZVIZ CS-H{number}c-R100-1K2WF", cams)
    row = match(bill, "EZVIZ CS-H7c-R200-9Z9ZZZZ IP PT (8Mpx 4mm)", unit="шт.")
    assert row["state"] == "none"
    assert row["draft"]["name"] == "Network Cam EZVIZ CS-H7c-R200-9Z9ZZZZ IP PT, 8Mpx 4mm" and row["draft"]["group"] == cams.id


def test_decimal_comma_in_a_specification_stays_whole(bill):
    assert match(bill, "UGREEN Power Bank Mini with Foldable Stand 5000mAh, 22,5W, Grey")["draft"]["name"].endswith("5000mAh, 22.5W, Grey")


def test_draft_of_a_proposed_row_takes_group_and_kind_from_the_proposed_product(bill):
    banks = group("Alimentare", "Power bank")
    for number in range(4):
        item(f"PRO.00600{number}", f"Power Bank {number}0000 mAh, Baseus Bipow", banks)
    bank = item("PRO.006010", "Power Bank 5000 mAh, UGREEN Nexode Mini 22,5W", banks)
    # Produse fara legatura, care au in comun doar cuvinte rare din descrierea furnizorului.
    displays = group("Prezentare", "Interactive displays")
    item("PRO.006020", "Interactive Display Stand Foldable Mini", displays)
    row = match(bill, "UGREEN Power Bank Mini with Foldable Stand 5000mAh, 22,5W, Grey")
    assert (row["state"], row["product"]) == ("proposed", bank.id)
    assert row["draft"]["group"] == banks.id
