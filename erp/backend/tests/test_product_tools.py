"""Fisa produsului, rezervat/disponibil, ultima intrare, stocul minim, lista De comandat si modificarea in bloc."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from catalog.models import Product
from documents.models import Document
from documents.services import post_document

from .conftest import D1, D2
from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db


@pytest.fixture
def api():
    return api_for(user_with_role("contabil", "accountant"))


def reserve(make_doc, client, product, qty, due=None):
    doc = make_doc("reservation", client, D2, [(product, qty, "100")])
    doc.due_date = due
    doc.save()
    post_document(doc)
    return doc


def rows_by_code(api, query="stock=1"):
    return {row["code"]: row for row in api.get(f"/api/products/?{query}").data}


def test_reserved_and_available(api, receipt, make_doc, client, product):
    receipt(D1, "5", "50")
    reserve(make_doc, client, product, "2")
    row = rows_by_code(api)["P1"]
    assert Decimal(row["reserved"]) == Decimal("2")
    assert Decimal(row["available"]) == Decimal("3")


def test_expired_reservation_does_not_block(api, receipt, make_doc, client, product):
    receipt(D1, "5", "50")
    reserve(make_doc, client, product, "2", due=date.today() - timedelta(days=1))
    assert Decimal(rows_by_code(api)["P1"]["available"]) == Decimal("5")


def test_last_receipt_and_last_move(api, receipt, vendor):
    receipt(D1, "5", "50")
    receipt(D2, "1", "60")
    row = rows_by_code(api)["P1"]
    assert row["last_in_date"] == D2.isoformat()
    assert row["last_in_price"] == "60.00"
    assert row["last_in_vendor"] == vendor.name
    assert row["last_move"] == D2.isoformat()


def test_seller_does_not_see_receipt_price(receipt):
    receipt(D1, "5", "50")
    row = rows_by_code(api_for(user_with_role("ana", "seller")))["P1"]
    assert row["last_in_price"] is None and row["last_in_vendor"] is None


def test_reorder_list_and_draft_receipt(api, receipt, vendor, product):
    receipt(D1, "1", "50")
    Product.objects.filter(pk=product.pk).update(min_stock=Decimal("4"))
    Product.objects.create(code="P2", name="Fără minim")
    rows = api.get("/api/products/reorder/").data
    assert [r["code"] for r in rows] == ["P1"]
    assert Decimal(rows[0]["needed"]) == Decimal("3")
    assert rows[0]["vendor"] == vendor.id
    response = api.post("/api/products/reorder/receipt/", {"partner": vendor.id, "items": [{"product": product.id, "qty": "3"}]}, format="json")
    assert response.status_code == 201, response.data
    doc = Document.objects.get(pk=response.data["id"])
    assert doc.doc_type == "receipt" and doc.status == Document.DRAFT and doc.partner == vendor
    line = doc.lines.get()
    assert line.qty == Decimal("3") and line.price == Decimal("50.00")


def test_seller_cannot_create_reorder_receipt(vendor, product):
    seller = api_for(user_with_role("ana", "seller"))
    response = seller.post("/api/products/reorder/receipt/", {"partner": vendor.id, "items": [{"product": product.id, "qty": "1"}]}, format="json")
    assert response.status_code == 403


def test_bulk_edit(api, product):
    other = Product.objects.create(code="P2", name="Altul", warranty_months=12)
    response = api.post("/api/products/bulk/", {"ids": [product.id, other.id], "changes": {"warranty_months": 36, "min_stock": "2"}}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["changed"] == 2
    assert set(Product.objects.values_list("warranty_months", flat=True)) == {36}


def test_bulk_serials_skip_products_with_history(api, receipt, product):
    receipt(D1, "1", "50")
    clean = Product.objects.create(code="P2", name="Nou")
    response = api.post("/api/products/bulk/", {"ids": [product.id, clean.id], "changes": {"tracks_serials": True}}, format="json")
    assert response.data["changed"] == 1
    assert response.data["skipped"] == [product.name]
    assert Product.objects.get(pk=clean.pk).tracks_serials


def test_bulk_rejects_unknown_fields(api, product):
    response = api.post("/api/products/bulk/", {"ids": [product.id], "changes": {"code": "X"}}, format="json")
    assert response.status_code == 400


def test_bulk_needs_products_rights(product):
    seller = api_for(user_with_role("ana", "seller"))
    assert seller.post("/api/products/bulk/", {"ids": [product.id], "changes": {"warranty_months": 1}}, format="json").status_code == 403


def test_product_card(api, receipt, invoice, make_doc, client, product, vendor):
    receipt(D1, "5", "50")
    invoice(D2, "2", "100")
    reserve(make_doc, client, product, "1")
    card = api.get(f"/api/products/{product.id}/card/").data
    assert card["name"] == "Monitor"
    assert Decimal(card["stock"]) == Decimal("3")
    assert Decimal(card["reserved"]) == Decimal("1")
    assert [m["balance"] for m in card["moves"]] == ["5.000", "3.000"]
    assert card["moves"][0]["partner"] == vendor.name
    assert card["last_in"]["price"] == "50.00"
    assert card["reservations"][0]["qty"] == "1.000"
    assert Decimal(card["margin"]["revenue"]) == Decimal("200.00")
    assert Decimal(card["margin"]["margin"]) == Decimal("100.00")


def test_seller_card_has_no_costs(receipt, invoice, product):
    receipt(D1, "5", "50")
    invoice(D2, "1", "100")
    card = api_for(user_with_role("ana", "seller")).get(f"/api/products/{product.id}/card/").data
    assert card["last_in"] is None and card["margin"] is None
    assert all("cost" not in m for m in card["moves"])


def test_product_card_shows_1c_balance(api, product):
    from django.utils import timezone

    from sync1c.models import OneCBalance

    Product.objects.filter(pk=product.pk).update(vat_rate=Decimal("20"))
    OneCBalance.objects.create(code=product.code, qty=Decimal("2"), amount=Decimal("200"), read_at=timezone.now())
    card = api.get(f"/api/products/{product.id}/card/").data
    assert card["onec"]["qty"] == "2.000"
    assert card["onec"]["cost_vat"] == "120.00"
    assert card["onec"]["value_vat"] == "240.00"
    seller = api_for(user_with_role("ana", "seller")).get(f"/api/products/{product.id}/card/").data
    assert seller["onec"]["qty"] == "2.000" and seller["onec"]["cost_vat"] is None


def test_serials_turn_on_for_all_goods_without_stock_history(company, receipt):
    from catalog.tools import serials_on_everywhere
    from sync1c import services as sync
    from sync1c.models import ExchangeItem

    plain = Product.objects.create(code="FARA.1", name="Marfa fara miscari")
    service = Product.objects.create(code="S1", name="Montaj", kind="service")
    doc = receipt(D1, "2", "10")
    moved = doc.lines.first().product
    Product.objects.filter(pk=moved.pk).update(tracks_serials=False)
    synced = ExchangeItem.objects.create(company=company, kind="product", object_id=plain.pk, state="confirmed",
                                         code_1c="FARA.1", payload_hash=sync._hash(sync._product(plain)))

    preview = serials_on_everywhere(apply=False)
    assert preview == {"changed": 1, "with_history": 1}
    plain.refresh_from_db()
    assert plain.tracks_serials is False

    assert serials_on_everywhere(apply=True) == {"changed": 1, "with_history": 1}
    plain.refresh_from_db()
    service.refresh_from_db()
    moved.refresh_from_db()
    assert plain.tracks_serials is True and service.tracks_serials is False and moved.tracks_serials is False
    # Produsul sincronizat ramane sincronizat: schimbarea nu il retrimite in 1C.
    sync.queue_references(company, kinds=("product",))
    synced.refresh_from_db()
    assert synced.state == "confirmed"
