# ruff: noqa: F811  (fixture-urile din test_serials sunt importate ca argumente)
from decimal import Decimal

import pytest

from catalog.models import PriceList, ProductPrice
from catalog.prices import price_for
from documents.models import Document, LineSerial
from documents.services import derive_document, post_document
from partners.models import PartnerContact, PartnerNote
from printing.services import render_document

from .conftest import D1, D2
from .helpers import api_for, user_with_role
from .test_serials import laptop, serial_receipt  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def lists():
    return {lst.name: lst for lst in PriceList.objects.all()}


def test_three_price_lists_exist_retail_is_default(lists):
    assert set(lists) == {"Retail", "B2B Standard", "Partener/Dealer"}
    assert lists["Retail"].is_default


def test_price_comes_from_client_grid(lists, client, product):
    product.sale_price = Decimal("1000")
    product.save()
    lists["B2B Standard"].discount = Decimal("5")
    lists["B2B Standard"].save()
    assert price_for(product, client) == Decimal("1000.00")
    client.price_list = lists["B2B Standard"]
    client.save()
    assert price_for(product, client) == Decimal("950.00")
    ProductPrice.objects.create(price_list=lists["B2B Standard"], product=product, price=Decimal("920"))
    assert price_for(product, client) == Decimal("920.00")


def test_grid_api_for_partner(lists, client, product):
    client.price_list = lists["Partener/Dealer"]
    client.save()
    ProductPrice.objects.create(price_list=lists["Partener/Dealer"], product=product, price=Decimal("700"))
    api = api_for(user_with_role("vanzator", "seller"))
    data = api.get(f"/api/price-lists/for-partner/?partner={client.id}").data
    assert data["name"] == "Partener/Dealer"
    assert data["prices"][str(product.id)] == "700.00"


def test_setting_prices_in_grid(lists, product):
    api = api_for(user_with_role("contabil", "accountant"))
    api.post("/api/prices/", {"product": product.id, "price_list": lists["Retail"].id, "price": "1500"}, format="json")
    product.refresh_from_db()
    assert product.sale_price == Decimal("1500")
    api.post("/api/prices/", {"product": product.id, "price_list": lists["B2B Standard"].id, "price": "1400"}, format="json")
    assert ProductPrice.objects.get(product=product).price == Decimal("1400")
    api.post("/api/prices/", {"product": product.id, "price_list": lists["B2B Standard"].id, "price": None}, format="json")
    assert not ProductPrice.objects.exists()


def test_sales_flow_offer_proforma_reservation_invoice(make_doc, client, receipt, product):
    receipt(D1, "5", "10")
    offer = make_doc("offer", client, D2, [(product, "2", "100", "20")])
    post_document(offer)
    proforma = derive_document(offer, "proforma")
    post_document(proforma)
    reservation = derive_document(proforma, "reservation")
    post_document(reservation)
    invoice = derive_document(reservation, "invoice")
    assert invoice.lines.get().qty == Decimal("2")
    assert proforma.source == offer and reservation.source == proforma


def test_offer_moves_no_stock(make_doc, client, product):
    from stock.models import StockMove

    offer = make_doc("offer", client, D2, [(product, "2", "100")])
    post_document(offer)
    assert not StockMove.objects.filter(document=offer).exists()


def test_proforma_print_shows_bank_details(make_doc, client, product, company):
    from cash.models import MoneyAccount

    MoneyAccount.objects.create(company=company, name="MAIB", kind="bank", iban="MD24AG000000022512345678")
    doc = make_doc("proforma", client, D2, [(product, "1", "100")])
    post_document(doc)
    html = render_document(doc)
    assert "Cont de plată" in html and "MD24AG000000022512345678" in html


def test_warranty_certificate_lists_serials_and_months(serial_receipt, make_doc, client, laptop):
    laptop.warranty_months = 24
    laptop.save()
    serial_receipt(D1, "300", "SN-77")
    invoice = make_doc("invoice", client, D2, [(laptop, "1", "500")])
    LineSerial.objects.create(line=invoice.lines.get(), number="SN-77")
    post_document(invoice)
    html = render_document(invoice, form="warranty")
    assert "Certificat de garanție" in html and "SN-77" in html and "24" in html
    assert "20.01.2028" in html


def test_client_card_has_contacts_notes_and_history(client, make_doc, product):
    api = api_for(user_with_role("vanzator", "seller"))
    api.post(f"/api/partners/{client.id}/contacts/", {"name": "Ion Popescu", "role": "Achiziții", "phone": "069000000"}, format="json")
    api.post(f"/api/partners/{client.id}/notes/", {"kind": "call", "text": "Vrea ofertă la 10 monitoare"}, format="json")
    make_doc("offer", client, D2, [(product, "10", "100")])
    card = api.get(f"/api/partners/{client.id}/card/").data
    assert card["contacts"][0]["name"] == "Ion Popescu"
    assert card["notes"][0]["text"] == "Vrea ofertă la 10 monitoare"
    assert card["notes"][0]["author"] == "vanzator"
    assert card["documents"][0]["doc_type"] == "offer"
    assert PartnerContact.objects.count() == 1 and PartnerNote.objects.count() == 1


def test_document_types_include_offer_and_proforma():
    api = api_for(user_with_role("contabil", "accountant"))
    codes = {row["code"] for row in api.get("/api/document-types/").data}
    assert {"offer", "proforma"} <= codes
    assert Document.objects.count() == 0


def test_invoice_from_reservation_keeps_reserved_serials(serial_receipt, make_doc, client, laptop):
    serial_receipt(D1, "300", "SN-1", "SN-2")
    reservation = make_doc("reservation", client, D2, [(laptop, "1", "500")])
    LineSerial.objects.create(line=reservation.lines.get(), number="SN-2")
    post_document(reservation)
    invoice = derive_document(reservation, "invoice")
    assert invoice.lines.get().serial_numbers == ["SN-2"]


def test_warehouse_role_cannot_read_client_card(client):
    store = api_for(user_with_role("depozit", "warehouse"))
    assert store.get(f"/api/partners/{client.id}/card/").status_code == 403
    assert store.get(f"/api/partners/{client.id}/notes/").status_code == 403
