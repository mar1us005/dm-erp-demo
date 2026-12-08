"""Oferta si contul de plata pe formele DemoTrade (structura formelor din Excel, stilul „linia rosie”)."""
from datetime import timedelta
from decimal import Decimal

import pytest

from cash.models import MoneyAccount
from documents.models import LineSerial
from partners.models import Bank, BankAccount
from printing.services import render_document

from .conftest import D2


@pytest.fixture
def firm(company):
    company.name = "„DemoTrade” SRL"
    company.vat_code = "0000001"
    company.address = "mun. Chișinău, str. Mircea cel Bătrân 10, ap. 28"
    company.postal_address = "str. Exemplu 1, of. 1"
    company.phone, company.mobile, company.email = "022 000000", "60000000", "contact@example.com"
    company.director, company.accountant = "Popescu Ion", "Ionescu Ana"
    company.save()
    MoneyAccount.objects.create(company=company, name="maib", kind="bank", iban="MD72AG000000009000000001",
                                bank_name="Moldova-Agroindbank SA")
    Bank.objects.create(name="BC Moldova-Agroindbank SA", bic="AGRNMD2X")
    return company


def test_offer_has_the_demotrade_structure(firm, make_doc, client, product):
    doc = make_doc("offer", client, D2, [(product, "1", "1990", "20")])
    html = render_document(doc, "ro")
    for text in ["Ofertă Comercială", "20 ianuarie 2026", "Cod fiscal", "0000001", "MD72AG000000009000000001",
                 "AGRNMD2X", "str. Exemplu 1, of. 1", "contact@example.com", "Monitor", "1.990,00",
                 "Total (inclusiv TVA)", "Popescu Ion"]:
        assert text in html, text
    assert "Preț special" not in html  # fara reducere nu se inventeaza un pret special


def test_offer_shows_special_price_from_discount(firm, make_doc, client, product):
    doc = make_doc("offer", client, D2, [(product, "2", "100", "20")])
    line = doc.lines.get()
    line.discount = Decimal("10")
    line.save()
    html = render_document(doc, "ro")
    assert "Preț special" in html
    assert "100,00" in html and "90,00" in html and "180,00" in html
    assert "Total preț (inclusiv TVA)" in html and "200,00" in html
    assert "Total preț special (inclusiv TVA)" in html


def test_offer_takes_the_list_price_from_the_product(firm, make_doc, client, product):
    product.sale_price = Decimal("2099")
    product.save()
    doc = make_doc("offer", client, D2, [(product, "1", "1990", "20")])
    html = render_document(doc, "ro")
    assert "Preț special" in html and "2.099,00" in html and "1.990,00" in html


def test_proforma_is_bilingual_with_both_bank_details(firm, make_doc, client, product):
    client.fiscal_code = "1000000000066"
    client.save()
    bank = Bank.objects.create(name="Victoriabank", bic="VICBMD2X")
    BankAccount.objects.create(partner=client, name="principal", account="MD87VI000000090000000005", bank=bank, main=True)
    doc = make_doc("proforma", client, D2, [(product, "1", "20800", "20")])
    html = render_document(doc, "ro")
    for text in ["Cont de plată", "Счёт-фактура", "Плательщик", "Client SRL", "MD87VI000000090000000005", "VICBMD2X",
                 "1000000000066", "MD72AG000000009000000001", "AGRNMD2X", "20.800,00", "3.466,67",
                 "Douăzeci de mii opt sute de lei 00 bani (20.800-00)", "TREI zile", "ТРЕХ", "Contabil-șef", "Ionescu Ana"]:
        assert text in html, text


def test_proforma_validity_follows_the_due_date(firm, make_doc, client, product):
    doc = make_doc("proforma", client, D2, [(product, "1", "100")])
    doc.due_date = D2 + timedelta(days=5)
    doc.save()
    html = render_document(doc, "ro")
    assert "CINCI zile" in html and "ПЯТИ" in html


def test_offer_and_proforma_have_no_serials(firm, make_doc, client, product):
    for doc_type in ("offer", "proforma"):
        doc = make_doc(doc_type, client, D2, [(product, "1", "100")])
        LineSerial.objects.create(line=doc.lines.get(), number="SN-PRINT-1")
        assert "SN-PRINT-1" not in render_document(doc, "ro")


def test_offer_has_one_form_whatever_the_language(firm, make_doc, client, product):
    doc = make_doc("offer", client, D2, [(product, "1", "100")])
    assert "Ofertă Comercială" in render_document(doc, "ru")


def test_printed_name_carries_number_and_client(firm, make_doc, client, product):
    doc = make_doc("proforma", client, D2, [(product, "1", "100")])
    doc.number = "CP-000007"
    doc.save()
    assert "<title>Cont de plata CP-000007 Client SRL</title>" in render_document(doc, "ro")


def test_print_page_is_not_taller_than_the_sheet(firm, make_doc, client, product):
    """O a doua pagina goala aparea cand foaia avea fix 297 mm; la tipar inaltimea e libera."""
    html = render_document(make_doc("offer", client, D2, [(product, "1", "100")]), "ro")
    assert "@media print" in html and "min-height: 0" in html


def test_proforma_from_offer_keeps_the_seller_and_is_valid_three_days(firm, make_doc, client, product):
    from django.contrib.auth.models import User
    from django.utils import timezone

    from documents.services import derive_document, post_document

    seller = User.objects.create(username="vanzator-forma")
    offer = make_doc("offer", client, D2, [(product, "1", "100")])
    offer.seller = seller
    offer.save()
    post_document(offer)
    proforma = derive_document(offer, "proforma")
    assert proforma.seller == seller
    assert proforma.due_date == timezone.localdate() + timedelta(days=3)


def test_offer_shows_the_list_price_kept_on_the_line(firm, make_doc, client, product):
    """Pe oferta pretul de lista (din piata sau din fisa) sta pe rand, iar pretul randului e pretul special."""
    doc = make_doc("offer", client, D2, [(product, "2", "2500", "20")])
    line = doc.lines.get()
    line.list_price = Decimal("2899")
    line.save()
    html = render_document(doc, "ro")
    assert "Preț special" in html and "2.899,00" in html and "2.500,00" in html and "5.000,00" in html
    assert "5.798,00" in html  # totalul la pretul de lista


def test_proforma_from_offer_keeps_the_list_price(firm, make_doc, client, product):
    from documents.services import derive_document, post_document

    offer = make_doc("offer", client, D2, [(product, "1", "2500")])
    offer.lines.update(list_price=Decimal("2899"))
    post_document(offer)
    proforma = derive_document(offer, "proforma")
    line = proforma.lines.get()
    assert line.list_price == Decimal("2899") and line.price == Decimal("2500")


def test_offer_and_proforma_show_the_product_code(firm, make_doc, client, product):
    for doc_type in ("offer", "proforma"):
        html = render_document(make_doc(doc_type, client, D2, [(product, "1", "100")]), "ro")
        assert ">Cod<" in html and ">P1<" in html, doc_type
