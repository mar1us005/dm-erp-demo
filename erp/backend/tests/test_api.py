import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from catalog.models import Warehouse
from core.models import Company
from efactura.models import IncomingInvoice, IncomingLine

from .helpers import session_key, user_with_role


@pytest.fixture
def api(db):
    user = user_with_role("operator", "accountant")
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {session_key(user)}")
    return client


def receipt_payload(company, warehouse, vendor, product, qty="2", price="12.00"):
    # Pretul este cu TVA inclus: 2 x 12 = 24, din care TVA 4.
    return {
        "company": company.id,
        "doc_type": "receipt",
        "date": "2026-01-10",
        "partner": vendor.id,
        "warehouse": warehouse.id,
        "lines": [{"product": product.id, "qty": qty, "price": price, "vat_rate": "20"}],
    }


def test_api_requires_login(db):
    assert APIClient().get("/api/products/").status_code == 401


def test_login_returns_token(db):
    User.objects.create_user("operator", password="parola-de-test-1")
    response = APIClient().post("/api/login/", {"username": "operator", "password": "parola-de-test-1"})
    assert response.status_code == 200
    assert response.data["token"]


def test_document_is_created_and_posted(api, company, warehouse, vendor, product):
    created = api.post("/api/documents/", receipt_payload(company, warehouse, vendor, product), format="json")
    assert created.status_code == 201
    posted = api.post(f"/api/documents/{created.data['id']}/post/")
    assert posted.status_code == 200
    assert posted.data["status"] == "posted"
    assert posted.data["total"] == "24.00"


def test_business_error_returns_readable_message(api, company, warehouse, client, product):
    payload = receipt_payload(company, warehouse, client, product)
    payload["doc_type"] = "invoice"
    created = api.post("/api/documents/", payload, format="json")
    response = api.post(f"/api/documents/{created.data['id']}/post/")
    assert response.status_code == 400
    assert "Stoc insuficient" in response.data["detail"]


def test_posted_document_cannot_be_edited(api, company, warehouse, vendor, product):
    payload = receipt_payload(company, warehouse, vendor, product)
    doc_id = api.post("/api/documents/", payload, format="json").data["id"]
    api.post(f"/api/documents/{doc_id}/post/")
    assert api.put(f"/api/documents/{doc_id}/", payload, format="json").status_code == 400


def test_posted_document_cannot_be_deleted(api, company, warehouse, vendor, product):
    payload = receipt_payload(company, warehouse, vendor, product)
    doc_id = api.post("/api/documents/", payload, format="json").data["id"]
    api.post(f"/api/documents/{doc_id}/post/")
    assert api.delete(f"/api/documents/{doc_id}/").status_code == 400


def test_draft_can_be_edited(api, company, warehouse, vendor, product):
    payload = receipt_payload(company, warehouse, vendor, product)
    doc_id = api.post("/api/documents/", payload, format="json").data["id"]
    payload["lines"][0]["qty"] = "5"
    updated = api.put(f"/api/documents/{doc_id}/", payload, format="json")
    assert updated.status_code == 200
    assert updated.data["lines"][0]["qty"] == "5.000"


def test_stock_report_shows_quantity_and_value(api, company, warehouse, vendor, product):
    doc_id = api.post(
        "/api/documents/", receipt_payload(company, warehouse, vendor, product), format="json"
    ).data["id"]
    api.post(f"/api/documents/{doc_id}/post/")
    row = api.get("/api/stock/").data[0]
    assert row["product_name"] == product.name
    assert row["qty"] == "2.000"
    assert row["value"] == "24.00"  # valoarea stocului se arata cu TVA


def test_documents_filter_by_type(api, company, warehouse, vendor, product):
    api.post("/api/documents/", receipt_payload(company, warehouse, vendor, product), format="json")
    assert len(api.get("/api/documents/?doc_type=invoice").data) == 0
    assert len(api.get("/api/documents/?doc_type=receipt").data) == 1


def test_partner_balance_has_two_decimals(api, company, warehouse, vendor, product):
    doc_id = api.post(
        "/api/documents/", receipt_payload(company, warehouse, vendor, product), format="json"
    ).data["id"]
    api.post(f"/api/documents/{doc_id}/post/")
    assert api.get(f"/api/partners/{vendor.id}/").data["balance"] == "-24.00"


def test_serials_are_saved_through_api_and_can_be_searched(api, company, warehouse, vendor):
    laptop = api.post(
        "/api/products/", {"code": "L1", "name": "Laptop", "tracks_serials": True}, format="json"
    ).data
    payload = {
        "company": company.id,
        "doc_type": "receipt",
        "date": "2026-01-10",
        "partner": vendor.id,
        "warehouse": warehouse.id,
        "lines": [{"product": laptop["id"], "qty": "1", "price": "100", "serials": ["SN-1"]}],
    }
    created = api.post("/api/documents/", payload, format="json")
    assert created.data["lines"][0]["serials"] == ["SN-1"]
    api.post(f"/api/documents/{created.data['id']}/post/")
    row = api.get("/api/serials/?q=sn-").data[0]
    assert row["number"] == "SN-1"
    assert row["status"] == "În stoc"
    assert row["product_name"] == "Laptop"


def test_invoice_is_derived_from_reservation_through_api(api, company, warehouse, vendor, client, product):
    receipt_id = api.post(
        "/api/documents/", receipt_payload(company, warehouse, vendor, product), format="json"
    ).data["id"]
    api.post(f"/api/documents/{receipt_id}/post/")
    payload = receipt_payload(company, warehouse, client, product, qty="1")
    payload.update(doc_type="reservation", due_date="2026-02-01")
    reservation_id = api.post("/api/documents/", payload, format="json").data["id"]
    api.post(f"/api/documents/{reservation_id}/post/")
    derived = api.post(f"/api/documents/{reservation_id}/derive/", {"doc_type": "invoice"}, format="json")
    assert derived.status_code == 201
    assert derived.data["source"] == reservation_id
    assert derived.data["status"] == "draft"


def post_receipt(api, company, warehouse, vendor, product, day="2026-01-10"):
    payload = receipt_payload(company, warehouse, vendor, product)
    payload["date"] = day
    doc_id = api.post("/api/documents/", payload, format="json").data["id"]
    api.post(f"/api/documents/{doc_id}/post/")
    return doc_id


def test_journal_filters_by_period_and_partner(api, company, warehouse, vendor, client, product):
    post_receipt(api, company, warehouse, vendor, product, "2026-01-10")
    post_receipt(api, company, warehouse, vendor, product, "2026-03-10")
    in_period = api.get("/api/documents/?date_from=2026-02-01&date_to=2026-12-31").data
    assert [row["date"] for row in in_period] == ["2026-03-10"]
    assert len(api.get(f"/api/documents/?partner={client.id}").data) == 0
    assert len(api.get(f"/api/documents/?partner={vendor.id}").data) == 2


def test_journal_filters_by_company(api, company, warehouse, vendor, product):
    post_receipt(api, company, warehouse, vendor, product)
    other = Company.objects.create(name="Alta")
    assert len(api.get(f"/api/documents/?company={other.id}").data) == 0


def test_products_filter_includes_subgroups(api):
    parent = api.post("/api/product-groups/", {"name": "PC"}, format="json").data
    child = api.post("/api/product-groups/", {"name": "CPU", "parent": parent["id"]}, format="json").data
    api.post("/api/products/", {"code": "C1", "name": "Procesor", "group": child["id"]}, format="json")
    api.post("/api/products/", {"code": "X1", "name": "Altceva"}, format="json")
    assert [p["code"] for p in api.get(f"/api/products/?group={parent['id']}").data] == ["C1"]


def test_partners_filter_by_group(api):
    group = api.post("/api/partner-groups/", {"name": "Retail"}, format="json").data
    api.post("/api/partners/", {"name": "In grup", "group": group["id"]}, format="json")
    api.post("/api/partners/", {"name": "In afara"}, format="json")
    assert [p["name"] for p in api.get(f"/api/partners/?group={group['id']}").data] == ["In grup"]


def test_stock_report_at_date_and_warehouse(api, company, warehouse, vendor, product):
    post_receipt(api, company, warehouse, vendor, product, "2026-03-10")
    assert api.get("/api/stock/?at=2026-02-01").data == []
    assert len(api.get("/api/stock/?at=2026-04-01").data) == 1
    other = Warehouse.objects.create(company=company, name="Alt")
    assert api.get(f"/api/stock/?warehouse={other.id}").data == []


def test_transfer_through_api_shows_destination(api, company, warehouse, vendor, product):
    post_receipt(api, company, warehouse, vendor, product)
    store = {"id": Warehouse.objects.create(company=company, name="Magazin").id}
    created = api.post(
        "/api/documents/",
        {
            "company": company.id,
            "doc_type": "transfer",
            "date": "2026-01-11",
            "warehouse": warehouse.id,
            "to_warehouse": store["id"],
            "lines": [{"product": product.id, "qty": "1", "price": "0"}],
        },
        format="json",
    )
    posted = api.post(f"/api/documents/{created.data['id']}/post/")
    assert posted.status_code == 200
    assert posted.data["to_warehouse_name"] == "Magazin"
    assert {row["warehouse_name"] for row in api.get("/api/stock/").data} == {warehouse.name, "Magazin"}


def test_document_types_describe_menu_needs(api):
    rows = {row["code"]: row for row in api.get("/api/document-types/").data}
    assert rows["client_return"]["needs_source"] is True
    assert rows["invoice"]["needs_source"] is False
    assert rows["transfer"]["new_title"] == "Transfer nou"
    assert {"code": "client_return", "title": "Retur de la client"} in rows["invoice"]["derives"]


def test_money_accounts_show_balance(api, company, client):
    account = api.get("/api/money-accounts/").data[0]
    created = api.post(
        "/api/documents/",
        {
            "company": company.id,
            "doc_type": "cash_in",
            "date": "2026-01-10",
            "partner": client.id,
            "money_account": account["id"],
            "total": "75.50",
        },
        format="json",
    )
    posted = api.post(f"/api/documents/{created.data['id']}/post/")
    assert posted.data["money_account_name"] == account["name"]
    assert api.get("/api/money-accounts/").data[0]["balance"] == "75.50"


def test_categories_can_be_created(api):
    created = api.post("/api/categories/", {"name": "Abonament internet", "kind": "expense"}, format="json")
    assert created.status_code == 201


def test_statements_are_available(api, company, warehouse, vendor, product):
    post_receipt(api, company, warehouse, vendor, product)
    data = api.get(f"/api/partners/{vendor.id}/statement/?date_from=2026-01-01&date_to=2026-12-31").data
    assert data["closing"] == "-24.00"
    assert data["rows"][0]["credit"] == "24.00"
    account = api.get("/api/money-accounts/").data[0]
    assert api.get(f"/api/money-accounts/{account['id']}/statement/").data["closing"] == "0.00"


def test_invoice_is_paid_in_parts_and_unpaid_through_api(api, company, warehouse, vendor, client, product):
    post_receipt(api, company, warehouse, vendor, product)
    payload = receipt_payload(company, warehouse, client, product, qty="1", price="120")
    payload["doc_type"] = "invoice"
    doc_id = api.post("/api/documents/", payload, format="json").data["id"]
    api.post(f"/api/documents/{doc_id}/post/")
    till = api.get("/api/money-accounts/").data[0]
    bank = api.post(
        "/api/money-accounts/", {"company": company.id, "name": "Banca", "kind": "bank"}, format="json"
    ).data
    parts = [{"account": till["id"], "amount": "20"}, {"account": bank["id"], "amount": "100"}]
    paid = api.post(f"/api/documents/{doc_id}/pay/", {"parts": parts}, format="json")
    assert paid.data["paid"] is True
    assert api.post(f"/api/documents/{doc_id}/unpay/").data["paid"] is False


def test_efactura_status_says_when_not_configured(api, settings):
    settings.EFACTURA_URL = ""
    assert api.get("/api/efactura/status/").data == {"configured": False}


def test_efactura_send_without_configuration_gives_message(api, settings, company, warehouse, vendor, client, product):
    settings.EFACTURA_URL = ""
    post_receipt(api, company, warehouse, vendor, product)
    company.fiscal_code = "1000000000001"
    company.save()
    client.fiscal_code = "1000000000002"
    client.save()
    bank = {"company": company.id, "name": "Banca", "kind": "bank", "iban": "MD00"}
    api.post("/api/money-accounts/", bank, format="json")
    payload = receipt_payload(company, warehouse, client, product, qty="1")
    payload["doc_type"] = "invoice"
    doc_id = api.post("/api/documents/", payload, format="json").data["id"]
    posted = api.post(f"/api/documents/{doc_id}/post/")
    assert posted.data["efactura"] is None
    response = api.post(f"/api/documents/{doc_id}/efactura-send/")
    assert response.status_code == 400
    assert "Configurează" in response.data["detail"]


def test_incoming_invoice_becomes_draft_receipt_through_api(api, company, warehouse, vendor, product):
    vendor.fiscal_code = "1000000000003"
    vendor.save()
    incoming = IncomingInvoice.objects.create(
        company=company, seria="EAB", number="1", supplier_idno="1000000000003",
        total="120", vat_total="20", xml="<x/>",
    )
    line = IncomingLine.objects.create(invoice=incoming, name="Articol", qty="1", price="100", vat_rate="20")
    rows = api.get("/api/efactura/incoming/").data
    assert rows[0]["lines"][0]["name"] == "Articol"
    response = api.post(
        f"/api/efactura/incoming/{incoming.id}/receipt/",
        {"warehouse": warehouse.id, "mapping": {str(line.id): product.id}},
        format="json",
    )
    assert response.status_code == 201
    assert response.data["status"] == "draft"
    assert api.get("/api/efactura/incoming/").data[0]["receipt"] == response.data["id"]


def test_document_types_come_from_modules(api):
    codes = {row["code"] for row in api.get("/api/document-types/").data}
    assert {"receipt", "invoice", "cash_in"} <= codes
