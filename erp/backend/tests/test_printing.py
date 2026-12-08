from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from cash.models import MoneyAccount
from core.exceptions import BusinessError
from documents.models import Document, LineSerial
from documents.services import post_document
from printing.services import render_document
from printing.words import amount_in_words

from .conftest import D1, D2
from .helpers import session_key, user_with_role


@pytest.mark.parametrize(
    "value, words",
    [
        ("0", "Zero lei 00 bani"),
        ("1", "Un leu 00 bani"),
        ("2.05", "Doi lei 05 bani"),
        ("19", "Nouăsprezece lei 00 bani"),
        ("20", "Douăzeci de lei 00 bani"),
        ("21", "Douăzeci și unu de lei 00 bani"),
        ("100", "O sută de lei 00 bani"),
        ("101", "O sută unu lei 00 bani"),
        ("200", "Două sute de lei 00 bani"),
        ("1000", "O mie de lei 00 bani"),
        ("2000", "Două mii de lei 00 bani"),
        ("12000", "Douăsprezece mii de lei 00 bani"),
        ("21000", "Douăzeci și una de mii de lei 00 bani"),
        ("1234.56", "O mie două sute treizeci și patru de lei 56 bani"),
        ("1000000", "Un milion de lei 00 bani"),
        ("2500000", "Două milioane cinci sute de mii de lei 00 bani"),
    ],
)
def test_amount_in_romanian(value, words):
    assert amount_in_words(Decimal(value), "ro") == words


@pytest.mark.parametrize(
    "value, words",
    [
        ("1", "Один лей 00 бань"),
        ("2", "Два лея 00 бань"),
        ("5", "Пять леев 00 бань"),
        ("11", "Одиннадцать леев 00 бань"),
        ("21", "Двадцать один лей 00 бань"),
        ("1000", "Одна тысяча леев 00 бань"),
        ("2000", "Две тысячи леев 00 бань"),
        ("5000", "Пять тысяч леев 00 бань"),
        ("1234.56", "Одна тысяча двести тридцать четыре лея 56 бань"),
        ("2000000", "Два миллиона леев 00 бань"),
    ],
)
def test_amount_in_russian(value, words):
    assert amount_in_words(Decimal(value), "ru") == words


def test_amount_in_english():
    assert amount_in_words(Decimal("1234.56"), "en") == "One thousand two hundred thirty-four lei 56 bani"


@pytest.fixture
def firm(company):
    company.address = "Chișinău, str. Test 1"
    company.vat_code = "0123456"
    company.save()
    MoneyAccount.objects.create(company=company, name="Banca", kind="bank", iban="MD24TEST")
    return company


@pytest.fixture
def sale(firm, receipt, invoice):
    receipt(D1, "5", "10")
    return invoice(D2, "2", "100.50")


def test_invoice_has_all_main_data(sale, firm, client):
    html = render_document(sale, "ro")
    for text in [
        "Factură", sale.number, "20.01.2026", firm.name, firm.fiscal_code, firm.address, firm.vat_code,
        "MD24TEST", client.name, "Monitor", "201,00", "Două sute unu lei 00 bani", "Semnătura",
    ]:
        assert text in html


def test_invoice_shows_vat_by_rate(firm, receipt, make_doc, client, product):
    receipt(D1, "5", "10")
    doc = make_doc("invoice", client, D2, [(product, "1", "100", "20"), (product, "1", "100", "8")])
    post_document(doc)
    html = render_document(doc, "ro")
    assert "20%" in html and "8%" in html
    assert "128,00" not in html or "228,00" in html


def test_invoice_shows_serial_numbers(firm, make_doc, vendor, client, product):
    product.tracks_serials = True
    product.save()
    entry = make_doc("receipt", vendor, D1, [(product, "1", "10")])
    LineSerial.objects.create(line=entry.lines.first(), number="SN-77")
    post_document(entry)
    doc = make_doc("invoice", client, D2, [(product, "1", "100")])
    LineSerial.objects.create(line=doc.lines.first(), number="SN-77")
    post_document(doc)
    assert "SN-77" in render_document(doc, "ro")


def test_draft_is_clearly_marked_and_has_calculated_totals(firm, invoice, receipt):
    receipt(D1, "1", "10")
    html = render_document(invoice(D2, "1", "100", post=False), "ro")
    assert "Ciornă" in html
    assert "100,00" in html


def test_posted_document_is_not_marked_as_draft(sale):
    assert "Ciornă" not in render_document(sale, "ro")


def test_text_is_escaped(sale, product):
    product.name = "<script>alert(1)</script>"
    product.save()
    html = render_document(sale, "ro")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_labels_change_with_language(sale):
    html = render_document(sale, "ru")
    assert "Счёт-фактура" in html and "Две­сти" not in html
    assert "Двести один лей 00 бань" in html
    assert "Invoice" in render_document(sale, "en")


def test_unknown_language_is_refused(sale):
    with pytest.raises(BusinessError):
        render_document(sale, "xx")


def test_receipt_puts_partner_as_supplier(firm, receipt, vendor):
    html = render_document(receipt(D1, "1", "10"), "ro")
    html = html[html.index("<body"):]  # numele partenerului e si in titlul paginii (numele fisierului PDF)
    assert html.index("Furnizor") < html.index(vendor.name) < html.index("Cumpărător")


def test_transfer_shows_both_warehouses_without_prices(firm, receipt, make_doc, warehouse, company, product):
    from catalog.models import Warehouse

    store = Warehouse.objects.create(company=company, name="Magazin")
    receipt(D1, "1", "10")
    doc = make_doc("transfer", None, D2, [(product, "1", "0")])
    doc.to_warehouse = store
    doc.save()
    post_document(doc)
    html = render_document(doc, "ro")
    assert warehouse.name in html and "Magazin" in html
    assert "Preț" not in html


def test_cash_document_has_amount_in_words(firm, client):
    account = MoneyAccount.objects.get(company=firm, is_default=True)
    doc = Document.objects.create(
        company=firm, doc_type="cash_in", date=D1, partner=client, money_account=account,
        total=Decimal("75.50"), note="Avans",
    )
    post_document(doc)
    html = render_document(doc, "ro")
    for text in ["Dispoziție de încasare", client.name, "75,50", "Șaptezeci și cinci de lei 50 bani", "Avans", "Casier"]:
        assert text in html


def test_payment_order_shows_bank_data(firm, vendor):
    vendor.iban = "MD99VENDOR"
    vendor.save()
    bank = MoneyAccount.objects.get(company=firm, kind="bank")
    doc = Document.objects.create(
        company=firm, doc_type="payment_order", date=D1, partner=vendor, money_account=bank, total=Decimal("50"),
    )
    post_document(doc)
    html = render_document(doc, "ro")
    assert "Ordin de plată" in html and "MD24TEST" in html and "MD99VENDOR" in html


# API


@pytest.fixture
def api(db):
    user = user_with_role("operator", "accountant")
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {session_key(user)}")
    return client


def test_print_needs_login(sale):
    assert APIClient().get(f"/api/documents/{sale.id}/print/").status_code == 401


def test_print_returns_html(api, sale):
    response = api.get(f"/api/documents/{sale.id}/print/?lang=ro")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/html")
    assert sale.number in response.content.decode()


def test_print_with_unknown_language_gives_message(api, sale):
    assert api.get(f"/api/documents/{sale.id}/print/?lang=xx").status_code == 400


def test_many_documents_print_as_one_sheet_with_a_page_each(make_doc, client, product):
    from .helpers import api_for

    first = make_doc("invoice", client, D1, [(product, "1", "100")])
    second = make_doc("offer", client, D1, [(product, "2", "50")])
    api = api_for(user_with_role("tipar-grup", "admin"))
    answer = api.get(f"/api/documents/print-many/?ids={first.id},{second.id}&lang=ro")
    html = answer.content.decode()
    assert answer.status_code == 200
    assert html.count('class="dm-sheet"') == 2
    assert "Ofertă Comercială" in html and "break-after: page" in html
    assert html.count("<html") == 1


def test_many_documents_respect_what_the_role_sees(make_doc, client, vendor, product):
    from .helpers import api_for

    receipt = make_doc("receipt", vendor, D1, [(product, "1", "100")])
    api = api_for(user_with_role("tipar-vanzator", "seller"))
    assert api.get(f"/api/documents/print-many/?ids={receipt.id}&lang=ro").status_code == 404
