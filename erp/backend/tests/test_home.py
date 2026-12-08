from datetime import date, timedelta
from decimal import Decimal

import pytest

from catalog.models import Product
from documents.models import Document
from documents.services import post_document
from insights import home

from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db
TODAY = date(2026, 11, 9)


@pytest.fixture
def ana(db):
    return user_with_role("ana", "seller")


def sell(invoice, day, qty, price, seller=None, due=None):
    doc = invoice(day, qty, price, post=False)
    Document.objects.filter(pk=doc.pk).update(seller=seller, due_date=due)
    doc.refresh_from_db()
    post_document(doc)
    return doc


def test_kpis_compare_month_with_previous(receipt, invoice, product):
    receipt(date(2026, 9, 1), "10", "50")
    sell(invoice, date(2026, 10, 5), "1", "100")
    sell(invoice, date(2026, 11, 3), "2", "100")
    sell(invoice, TODAY, "1", "100")
    data = home.summary(user_with_role("contabil", "accountant"), today=TODAY)
    kpis = data["kpis"]
    assert kpis["sales_today"] == Decimal("100.00")
    assert kpis["sales_month"] == Decimal("300.00")
    assert kpis["sales_previous"] == Decimal("100.00")   # 1-9 octombrie
    assert kpis["margin_month"] == Decimal("150.00")
    assert kpis["stock_value"] == Decimal("300.00")


def test_overdue_invoices_and_expiring_reservations_are_todo(receipt, invoice, make_doc, client, product):
    receipt(date(2026, 10, 1), "10", "50")
    sell(invoice, date(2026, 10, 10), "1", "100", due=date(2026, 10, 20))
    reservation = make_doc("reservation", client, TODAY, [(product, "1", "100")])
    reservation.due_date = TODAY
    reservation.save()
    post_document(reservation)
    todo = {item["key"]: item for item in home.summary(user_with_role("contabil", "accountant"), today=TODAY)["todo"]}
    assert todo["overdue"]["count"] == 1
    assert todo["overdue"]["amount"] == Decimal("100.00")
    assert todo["reservations_today"]["count"] == 1
    assert todo["old_stock"]["count"] == 9


def test_chart_has_30_days_and_tops(receipt, invoice, product, ana):
    receipt(date(2026, 10, 1), "10", "50")
    sell(invoice, TODAY - timedelta(days=1), "3", "100", seller=ana)
    data = home.summary(user_with_role("sef", "admin"), today=TODAY)
    assert len(data["chart"]) == 30
    assert data["chart"][-2]["revenue"] == Decimal("300.00")
    assert data["tops"]["products"][0]["label"].endswith("Monitor")
    assert data["tops"]["sellers"][0]["label"] == "ana"


def test_seller_sees_only_own_numbers_without_costs(receipt, invoice, make_doc, client, product, ana):
    receipt(date(2026, 10, 1), "10", "50")
    sell(invoice, TODAY, "1", "100", seller=ana)
    sell(invoice, TODAY, "2", "100")
    offer = make_doc("offer", client, TODAY, [(product, "1", "100")])
    Document.objects.filter(pk=offer.pk).update(seller=ana)
    post_document(offer)
    data = home.summary(ana, today=TODAY)
    assert data["role"] == "seller"
    assert data["kpis"]["sales_today"] == Decimal("100.00")
    assert data["kpis"]["margin_month"] is None
    assert data["kpis"]["stock_value"] is None
    assert "sellers" not in data["tops"]
    assert data["mine"]["offers"] == 1
    assert data["mine"]["bonus"] is not None


def test_warehouse_gets_its_own_block(receipt, product):
    receipt(date(2026, 10, 1), "2", "50")
    data = home.summary(user_with_role("depozit", "warehouse"), today=TODAY)
    assert data["role"] == "warehouse"
    assert data["kpis"]["sales_month"] is None
    assert "assemblies_month" in data["mine"]


def test_home_api(receipt, product):
    receipt(date(2026, 10, 1), "2", "50")
    response = api_for(user_with_role("contabil", "accountant")).get("/api/home/")
    assert response.status_code == 200
    assert {"todo", "kpis", "chart", "tops", "mine"} <= set(response.data)


def test_search_finds_products_and_partners(client, product):
    Product.objects.create(code="LAP-77", name="Laptop Lenovo")
    api = api_for(user_with_role("contabil", "accountant"))
    assert api.get("/api/search/?q=lap").data["products"][0]["code"] == "LAP-77"
    assert api.get("/api/search/?q=client").data["partners"][0]["name"] == client.name


def test_search_finds_serial_and_document_number(make_doc, vendor, company):
    from documents.models import LineSerial

    laptop = Product.objects.create(code="LAP-9", name="Laptop", tracks_serials=True)
    doc = make_doc("receipt", vendor, date(2026, 10, 1), [(laptop, "1", "500")])
    LineSerial.objects.create(line=doc.lines.get(), number="SN-ABC-123")
    post_document(doc)
    api = api_for(user_with_role("contabil", "accountant"))
    assert api.get("/api/search/?q=abc-12").data["serials"][0]["number"] == "SN-ABC-123"
    assert api.get(f"/api/search/?q={doc.number}").data["documents"][0]["id"] == doc.id


def test_search_hides_partners_from_warehouse(client):
    data = api_for(user_with_role("depozit", "warehouse")).get("/api/search/?q=client").data
    assert data["partners"] == []


def test_search_documents_follow_journal_rules(make_doc, vendor, product):
    doc = make_doc("receipt", vendor, date(2026, 10, 1), [(product, "1", "50")])
    post_document(doc)
    assert len(doc.number) >= 2
    assert api_for(user_with_role("contabil", "accountant")).get(f"/api/search/?q={doc.number}").data["documents"]
    seller = api_for(user_with_role("ana", "seller")).get(f"/api/search/?q={doc.number}").data
    assert seller["documents"] == []


# Rolurile de acum: operatorul isi vede munca lui, ca vanzatorul de odinioara.


def test_operator_sees_only_own_sales_and_gets_my_work_block(receipt, invoice, make_doc, client, product):
    ion = user_with_role("ion", "operator")
    receipt(date(2026, 10, 1), "10", "50")
    sell(invoice, TODAY, "1", "100", seller=ion)
    sell(invoice, TODAY, "2", "100")
    data = home.summary(ion, today=TODAY)
    assert data["kpis"]["sales_today"] == Decimal("100.00")
    assert data["kpis"]["margin_month"] is None
    assert data["mine"]["offers"] == 0
    assert data["mine"]["bonus"] is not None


def test_operator_drafts_are_only_his(make_doc, client, product):
    ion = user_with_role("ion", "operator")
    mine = make_doc("invoice", client, TODAY, [(product, "1", "100")])
    Document.objects.filter(pk=mine.pk).update(seller=ion)
    make_doc("invoice", client, TODAY, [(product, "1", "100")])
    todo = {item["key"]: item for item in home.summary(ion, today=TODAY)["todo"]}
    assert todo["drafts"]["count"] == 1


# Ce mai e de rezolvat: furnizorii cu scadenta trecuta, contractele, stocul minim, sarcinile automate.


def test_overdue_supplier_receipts_are_todo(make_doc, vendor, product):
    doc = make_doc("receipt", vendor, date(2026, 10, 1), [(product, "2", "50")])
    doc.due_date = date(2026, 10, 15)
    doc.save()
    post_document(doc)
    todo = {item["key"]: item for item in home.summary(user_with_role("sef", "admin"), today=TODAY)["todo"]}
    assert todo["payables_overdue"]["count"] == 1
    assert todo["payables_overdue"]["amount"] == Decimal("100.00")


def test_payables_kpi_for_who_sees_money(make_doc, vendor, product):
    post_document(make_doc("receipt", vendor, date(2026, 10, 1), [(product, "2", "50")]))
    assert home.summary(user_with_role("sef", "admin"), today=TODAY)["kpis"]["payables"] == Decimal("100.00")
    assert home.summary(user_with_role("ion", "operator"), today=TODAY)["kpis"]["payables"] is None


def test_contracts_ending_and_low_stock_are_todo(vendor, product):
    from partners.models import Contract

    Contract.objects.create(partner=vendor, name="Furnizare", ends=TODAY + timedelta(days=5))
    product.min_stock = Decimal("3")
    product.save()
    todo = {item["key"]: item for item in home.summary(user_with_role("sef", "admin"), today=TODAY)["todo"]}
    assert todo["contracts"]["count"] == 1
    assert todo["reorder"]["count"] == 1


def test_failed_tasks_are_todo_for_the_admin(db):
    from core import tasks
    from core.exceptions import BusinessError

    def broken():
        raise BusinessError("Certificatul HTTPS al serverului a expirat.")

    original = tasks.TASKS["https"]
    tasks.TASKS["https"] = (*original[:2], broken)
    try:
        tasks.run("https")
    finally:
        tasks.TASKS["https"] = original
    todo = {item["key"]: item for item in home.summary(user_with_role("sef", "admin"), today=TODAY)["todo"]}
    assert todo["tasks"]["count"] >= 1 and todo["tasks"]["tone"] == "danger"
    assert "tasks" not in {item["key"] for item in home.summary(user_with_role("ion", "operator"), today=TODAY)["todo"]}


def test_recent_documents_can_hide_automatic_ones(make_doc, vendor, product):
    doc = make_doc("receipt", vendor, TODAY, [(product, "1", "50")])
    Document.objects.create(company=doc.company, doc_type="receipt_cost", date=TODAY, is_auto=True, source=doc)
    rows = api_for(user_with_role("sef", "admin")).get("/api/documents/?limit=6&auto=0").json()
    rows = rows.get("results", rows) if isinstance(rows, dict) else rows
    assert [row["doc_type"] for row in rows] == ["receipt"]
