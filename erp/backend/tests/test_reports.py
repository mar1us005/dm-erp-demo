# ruff: noqa: F811  (fixture-urile din test_serials sunt importate ca argumente)
from datetime import date, timedelta
from decimal import Decimal

import pytest

from insights import aging, bnm, profit, serials
from insights.models import CurrencyRate
from stock.models import SerialNumber

from .conftest import D1, D2, D3
from .helpers import api_for, user_with_role
from .test_serials import add_serials, laptop, serial_invoice, serial_receipt  # noqa: F401

pytestmark = pytest.mark.django_db

XML = """<?xml version="1.0" encoding="UTF-8"?>
<ValCurs Date="10.01.2026" name="Cursul oficial de schimb">
  <Valute ID="47"><NumCode>978</NumCode><CharCode>EUR</CharCode><Nominal>1</Nominal><Name>Euro</Name><Value>20.0701</Value></Valute>
  <Valute ID="44"><NumCode>840</NumCode><CharCode>USD</CharCode><Nominal>1</Nominal><Name>Dolar</Name><Value>17.5000</Value></Valute>
  <Valute ID="9"><NumCode>392</NumCode><CharCode>JPY</CharCode><Nominal>100</Nominal><Name>Yen</Name><Value>11.5000</Value></Valute>
</ValCurs>"""


def test_bnm_rates_are_parsed_per_unit():
    rates = bnm.parse(XML)
    assert rates["USD"] == Decimal("17.5")
    assert rates["JPY"] == Decimal("0.115")


def test_rate_on_uses_last_known_day():
    CurrencyRate.objects.create(code="USD", date=D1, rate=Decimal("17.5"))
    assert bnm.rate_on("USD", D2) == Decimal("17.5")
    assert bnm.rate_on("USD", D1 - timedelta(days=1)) is None


def test_store_saves_rates_once_per_day():
    bnm.store(D1, bnm.parse(XML))
    bnm.store(D1, bnm.parse(XML))
    assert CurrencyRate.objects.filter(date=D1).count() == 3


def test_serial_cost_in_lei_and_dollars(serial_receipt):
    CurrencyRate.objects.create(code="USD", date=D1, rate=Decimal("17.5"))
    serial_receipt(D1, "350", "SN1")
    row = serials.rows(today=D3)[0]
    assert row["cost"] == Decimal("350.00")
    assert row["cost_usd"] == Decimal("20.00")
    assert row["status"] == "În stoc"
    assert row["days"] == 20


def test_sold_serial_shows_margin(serial_receipt, serial_invoice):
    serial_receipt(D1, "350", "SN1")
    serial_invoice(D2, "SN1")
    row = serials.rows(today=D3)[0]
    assert row["status"] == "Vândut"
    assert row["sale_price"] == Decimal("500.00")
    assert row["margin"] == Decimal("150.00")
    assert row["days"] == 10


def test_serial_on_open_reservation_is_reserved(serial_receipt, make_doc, client, laptop):
    from documents.services import post_document

    serial_receipt(D1, "350", "SN1", "SN2")
    doc = make_doc("reservation", client, D2, [(laptop, "1", "500")])
    add_serials(doc, "SN2")
    post_document(doc)
    status = {row["number"]: row["status"] for row in serials.rows(today=D3)}
    assert status == {"SN1": "În stoc", "SN2": "Rezervat"}


def test_serial_sent_for_warranty_and_back(serial_receipt):
    serial_receipt(D1, "350", "SN1")
    serial = SerialNumber.objects.get(number="SN1")
    serials.send_to_rma(serial, "Ecran defect", D2)
    assert serials.rows(today=D3)[0]["status"] == "În garanție (RMA)"
    serials.back_from_rma(serial)
    assert serials.rows(today=D3)[0]["status"] == "În stoc"


def test_aging_buckets_remaining_stock(receipt, product):
    old = D1 - timedelta(days=400)
    receipt(old, "2", "10")
    receipt(D1, "3", "20")
    report = aging.report(today=D1 + timedelta(days=40))
    row = report["products"][0]
    assert row["qty"] == Decimal("5")
    assert row["buckets"]["31-90"] == Decimal("3")
    assert row["buckets"]["1-2 ani"] == Decimal("2")
    assert report["totals"]["over_30"]["qty"] == Decimal("5")
    assert report["totals"]["over_30"]["value"] == Decimal("80.00")


def test_aging_ignores_sold_stock(receipt, invoice):
    receipt(D1, "2", "10")
    invoice(D2, "2")
    assert aging.report(today=D3)["products"] == []


def test_profit_counts_sales_minus_cost_and_returns(receipt, invoice, make_doc, client, product):
    from documents.services import post_document

    receipt(D1, "10", "60")
    sale = invoice(D2, "4", "100")
    back = make_doc("client_return", client, D3, [(product, "1", "100")])
    back.source = sale
    back.save()
    post_document(back)
    result = profit.report(D1, D3)
    assert result["totals"]["revenue"] == Decimal("300.00")
    assert result["totals"]["cost"] == Decimal("180.00")
    assert result["totals"]["margin"] == Decimal("120.00")


def test_seller_cannot_open_profit_or_serial_costs(receipt):
    receipt(D1, "1", "10")
    seller = api_for(user_with_role("vanzator", "seller"))
    assert seller.get("/api/reports/profit/?date_from=2026-01-01&date_to=2026-01-31").status_code == 403
    rows = seller.get("/api/serials/register/").data["rows"]
    assert all(row.get("cost") is None for row in rows)


def test_admin_sees_aging_report(receipt):
    receipt(D1, "1", "10")
    admin = api_for(user_with_role("contabil", "accountant"))
    data = admin.get("/api/reports/aging/").data
    assert data["products"][0]["product_name"] == "Monitor"


def test_home_alert_counts_stock_older_than_30_days(receipt):
    receipt(date.today() - timedelta(days=45), "2", "10")
    admin = api_for(user_with_role("contabil", "accountant"))
    alert = admin.get("/api/reports/aging/").data["totals"]["over_30"]
    assert alert["qty"] == Decimal("2") or Decimal(alert["qty"]) == Decimal("2")


def test_serial_in_rma_cannot_be_sold(serial_receipt, serial_invoice):
    from core.exceptions import BusinessError

    serial_receipt(D1, "350", "SN1")
    serials.send_to_rma(SerialNumber.objects.get(number="SN1"), "defect", D1)
    with pytest.raises(BusinessError, match="garanție"):
        serial_invoice(D2, "SN1")
