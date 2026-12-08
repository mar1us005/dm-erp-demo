"""Graficele paginii de start: ritmul lunii, banii pe 14 zile, vechimea datoriilor si a stocului, marja pe grupe,
cand se vinde, ce e mai scump decat piata, cursul BNM. Fiecare rol primeste doar ce are voie sa vada."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from catalog.models import ProductGroup
from documents.models import Document
from documents.services import post_document
from insights import home, home_charts

from .helpers import user_with_role

pytestmark = pytest.mark.django_db
TODAY = date(2026, 11, 9)


def sell(invoice, day, qty, price, due=None):
    doc = invoice(day, qty, price, post=False)
    if due:
        Document.objects.filter(pk=doc.pk).update(due_date=due)
        doc.refresh_from_db()
    post_document(doc)
    return doc


def test_pace_adds_up_day_by_day_and_forecasts_the_month(receipt, invoice):
    receipt(date(2026, 9, 1), "20", "50")
    sell(invoice, date(2026, 10, 2), "1", "100")
    sell(invoice, date(2026, 11, 2), "1", "100")
    sell(invoice, date(2026, 11, 5), "2", "100")
    pace = home_charts.pace(TODAY)
    assert pace["current"][:6] == [0, 100, 100, 100, 300, 300]
    assert len(pace["current"]) == 9 and len(pace["previous"]) == 31
    assert pace["previous"][-1] == 100
    assert pace["forecast"] == Decimal("1000.00")  # 300 in 9 zile, luna are 30


def test_cashflow_adds_what_clients_owe_and_takes_what_we_owe(make_doc, vendor, client, product, receipt, invoice):
    receipt(date(2026, 9, 1), "20", "50")
    sell(invoice, date(2026, 11, 1), "1", "100", due=TODAY + timedelta(days=3))
    late = sell(invoice, date(2026, 10, 1), "1", "100", due=date(2026, 10, 20))
    bill = make_doc("receipt", vendor, TODAY, [(product, "1", "40")])
    bill.due_date = TODAY + timedelta(days=5)
    bill.save()
    post_document(bill)
    flow = home_charts.cashflow(TODAY, Decimal("1000"))
    days = {row["date"]: row for row in flow["days"]}
    assert len(flow["days"]) == 14
    assert days[TODAY + timedelta(days=3)]["in"] == Decimal("100.00")
    assert days[TODAY + timedelta(days=5)]["out"] == Decimal("40.00")
    assert flow["days"][-1]["balance"] == Decimal("1060.00")
    assert flow["overdue_in"] == Decimal("100.00") and late.pk


def test_receivables_aging_has_the_five_buckets_and_top_debtors(receipt, invoice):
    receipt(date(2026, 9, 1), "20", "50")
    sell(invoice, date(2026, 10, 1), "1", "100", due=date(2026, 10, 20))
    aging = home_charts.receivables_aging(TODAY)
    assert [row["label"] for row in aging["buckets"]][0] == "În termen"
    assert sum(row["value"] for row in aging["buckets"]) == Decimal("100.00")
    assert aging["top"][0]["overdue"] == Decimal("100.00")


def test_stock_aging_puts_value_in_buckets(receipt):
    receipt(date(2026, 1, 1), "2", "50")
    receipt(TODAY, "1", "50")
    buckets = {row["label"]: row["value"] for row in home_charts.stock_aging(TODAY)["buckets"]}
    assert buckets["0-30"] == Decimal("50.00") and buckets["91-365"] == Decimal("100.00")


def test_group_margins_fold_small_groups(receipt, invoice, product):
    product.group = ProductGroup.objects.create(name="Monitoare")
    product.save()
    receipt(date(2026, 9, 1), "10", "50")
    sell(invoice, TODAY, "2", "100")
    rows = home_charts.group_margins(TODAY.replace(day=1), TODAY)
    assert rows[0]["label"] == "Monitoare" and rows[0]["percent"] == Decimal("50.0")


def test_heatmap_counts_sales_by_weekday_and_hour(receipt, invoice):
    receipt(date(2026, 9, 1), "10", "50")
    sell(invoice, TODAY, "1", "100")
    heat = home_charts.heatmap(TODAY)
    assert len(heat["cells"]) == 7 and len(heat["cells"][0]) == len(heat["hours"])
    assert sum(sum(row) for row in heat["cells"]) == Decimal("100.00")


def test_above_market_lists_products_cheaper_elsewhere(product):
    from insights.models import CompetitorOffer

    product.sale_price = Decimal("1200")
    product.save()
    CompetitorOffer.objects.create(product=product, site="ultra", url="https://x/1", price=Decimal("1000"), state="confirmed")
    rows = home_charts.above_market()
    assert rows["count"] == 1 and rows["top"][0]["diff"] == Decimal("20.0")


def test_rates_give_thirty_days_of_usd_and_eur(db):
    from insights.models import CurrencyRate

    CurrencyRate.objects.create(code="USD", date=TODAY, rate=Decimal("17.5"))
    rates = home_charts.rates(TODAY)
    assert rates["USD"][-1]["rate"] == Decimal("17.500000")


def test_charts_follow_the_role(receipt, invoice):
    receipt(date(2026, 9, 1), "10", "50")
    admin = home.summary(user_with_role("sef", "admin"), today=TODAY)["charts"]
    operator = home.summary(user_with_role("ion", "operator"), today=TODAY)["charts"]
    assert {"pace", "cashflow", "receivables", "stock", "groups", "heatmap"} <= set(admin)
    assert "cashflow" not in operator and "groups" not in operator and "pace" in operator
