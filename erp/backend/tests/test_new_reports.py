"""Rapoartele adaugate meniului: miscarea stocului, marfa fara miscare, de platit, registrul de casa, vanzari pe grupa."""
from datetime import date
from decimal import Decimal

from cash.models import MoneyAccount, MoneyMove
from catalog.models import Product, ProductGroup
from documents.models import Document
from insights import extra, profit

from .conftest import D1, D2, D3
from .helpers import api_for, user_with_role


def test_stock_movement_ties_opening_to_closing(receipt, invoice, product):
    receipt(D1, 10, "50")
    invoice(D2, 3)
    receipt(D3, 2, "50")
    [row] = extra.stock_movement(D2, D3)["rows"]
    assert (row["opening"], row["incoming"], row["outgoing"], row["closing"]) == (Decimal("10"), Decimal("2"), Decimal("3"), Decimal("9"))
    assert row["opening"] + row["incoming"] - row["outgoing"] == row["closing"]
    # Inainte de prima intrare nu e nimic; un produs fara miscare si fara stoc nu apare.
    assert extra.stock_movement(date(2025, 1, 1), date(2025, 12, 31))["rows"] == []


def test_dead_stock_lists_what_has_not_sold(receipt, invoice, product):
    quiet = Product.objects.create(code="Q1", name="Cablu")
    receipt(D1, 5, "10")
    receipt(D1, 4, "20", item=quiet)
    invoice(D2, 1)
    rows = extra.dead_stock(days=30, today=date(2026, 3, 1))["rows"]
    assert [(row["product_code"], row["last_sale"], row["qty"]) for row in rows] == [("Q1", None, Decimal("4")), ("P1", D2, Decimal("4"))]
    # Vandut de curand: nu mai e „fara miscare”.
    assert [row["product_code"] for row in extra.dead_stock(days=30, today=date(2026, 2, 1))["rows"]] == ["Q1"]


def test_payables_list_what_we_owe_vendors(receipt, invoice, vendor, client):
    receipt(D1, 2, "100")
    invoice(D2, 1, "300")
    data = extra.payables()
    assert [(row["name"], row["total"]) for row in data["rows"]] == [(vendor.name, Decimal("200.00"))]
    assert data["total"] == Decimal("200.00") and data["rows"][0]["documents"] == 1


def test_cash_register_sums_each_day(company):
    cash = MoneyAccount.objects.create(company=company, name="Casa mare")
    doc = lambda kind, day: Document.objects.create(company=company, doc_type=kind, date=day)  # noqa: E731
    MoneyMove.objects.create(account=cash, document=doc("cash_in", D1), date=D1, amount=Decimal("500"))
    MoneyMove.objects.create(account=cash, document=doc("cash_in", D2), date=D2, amount=Decimal("100"))
    MoneyMove.objects.create(account=cash, document=doc("cash_out", D2), date=D2, amount=Decimal("-40"))
    data = extra.cash_register(cash, D2, D3)
    assert data["opening"] == Decimal("500") and data["closing"] == Decimal("560")
    assert data["rows"] == [{"date": D2, "opening": Decimal("500"), "incoming": Decimal("100"), "outgoing": Decimal("40"), "closing": Decimal("560"), "documents": 2}]


def test_sales_by_product_group_add_up_to_the_total(receipt, invoice, product):
    product.group = ProductGroup.objects.create(name="Monitoare")
    product.save()
    loose = Product.objects.create(code="C1", name="Cablu")
    receipt(D1, 10, "50")
    receipt(D1, 10, "5", item=loose)
    invoice(D2, 2, "100")
    invoice(D2, 4, "10", item=loose)
    by_group = profit.report(D1, D3, "pgroup")
    assert {row["label"]: row["revenue"] for row in by_group["rows"]} == {"Monitoare": Decimal("200.00"), "Fără grupă": Decimal("40.00")}
    assert sum(row["revenue"] for row in by_group["rows"]) == profit.report(D1, D3, "product")["totals"]["revenue"]


def test_new_reports_are_served_and_guarded(db, company):
    admin = api_for(user_with_role("sef", "admin"))
    for url in ("/api/reports/stock-movement/", "/api/reports/dead-stock/", "/api/reports/payables/", "/api/reports/cash-register/"):
        assert admin.get(url).status_code == 200, url
    keeper = api_for(user_with_role("dan", "storekeeper"))
    assert keeper.get("/api/reports/payables/").status_code == 403
    assert keeper.get("/api/reports/cash-register/").status_code == 403
