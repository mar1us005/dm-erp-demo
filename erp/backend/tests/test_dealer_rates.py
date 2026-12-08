"""Cursurile dilerilor pe zile: se completeaza singure din raportul dilerului, se aplica singure documentelor
din acea zi si dau corectia de curs fata de cursul implicit (maib, altfel BNM)."""
from datetime import date
from decimal import Decimal

import pytest

from catalog.models import Currency, Product
from insights.models import BankRate, CurrencyRate
from partners.models import Contract
from reconcile import dealer, services
from reconcile.models import DealerRate

from .helpers import api_for, user_with_role
from .test_reconcile import dm, offline, rates, report  # noqa: F401  (fixturile verificarii cu agentul)

pytestmark = pytest.mark.django_db

MARCH = [
    ("05.03.2026", "Расход товара № 300 от 05.03.2026", "", 1750, 100),   # 17.50
    ("05.03.2026", "Расход товара № 301 от 05.03.2026", "", 5310, 300),   # 17.70
    ("10.03.2026", "Банк приход № 77 от 10.03.2026", "", -1760, -100),    # 17.60
]


def test_report_upload_fills_the_dealer_rate_of_each_day(vendor, rates, dm):  # noqa: F811
    rec = services.create(vendor, "r.xlsx", report(MARCH, opening=0))
    rows = {row.date: row for row in DealerRate.objects.filter(partner=vendor)}
    assert sorted(rows) == [date(2026, 3, 5), date(2026, 3, 10)]
    # Doua operatiuni in aceeasi zi: media ponderata cu suma in valuta.
    first = rows[date(2026, 3, 5)]
    assert (first.currency, first.rate, first.amount, first.count) == ("USD", Decimal("17.6500"), Decimal("400.00"), 2)
    assert (first.low, first.high) == (Decimal("17.5000"), Decimal("17.7000"))
    assert rows[date(2026, 3, 10)].rate == Decimal("17.6000") and first.reconciliation == rec


def test_days_without_operations_take_the_last_rate_and_days_without_report_an_estimate(vendor, rates, dm):  # noqa: F811
    services.create(vendor, "r.xlsx", report(MARCH, opening=0))
    assert dealer.rate_on_day(vendor.id, "USD", date(2026, 3, 5)) == (Decimal("17.6500"), "report")
    assert dealer.rate_on_day(vendor.id, "USD", date(2026, 3, 7)) == (Decimal("17.6500"), "carried")
    assert dealer.rate_on_day(vendor.id, "USD", date(2026, 3, 31)) == (Decimal("17.6000"), "carried")
    # Inaintea primei operatiuni si dupa perioada raportului: cursul implicit, ca estimare.
    assert dealer.rate_on_day(vendor.id, "USD", date(2026, 3, 2)) == (Decimal("17.50"), "bnm")
    CurrencyRate.objects.create(code="USD", date=date(2026, 4, 2), rate=Decimal("17.40"))
    BankRate.objects.create(date=date(2026, 4, 2), name="maib", kind="bank", code="USD", buy=Decimal("17.30"), sell=Decimal("17.62"))
    assert dealer.rate_on_day(vendor.id, "USD", date(2026, 4, 2)) == (Decimal("17.62"), "estimate")


def test_a_new_upload_of_the_same_month_replaces_the_rates(vendor, rates, dm):  # noqa: F811
    services.create(vendor, "r.xlsx", report(MARCH, opening=0))
    services.create(vendor, "r2.xlsx", report([("12.03.2026", "Расход товара № 400 от 12.03.2026", "", 1780, 100)], opening=0))
    assert list(DealerRate.objects.filter(partner=vendor).values_list("date", "rate")) == [(date(2026, 3, 12), Decimal("17.8000"))]


def test_the_dealer_rate_is_applied_to_documents_without_closing(vendor, rates, dm):  # noqa: F811
    dm("receipt", date(2026, 3, 5), 1760)
    dm("receipt", date(2026, 3, 20), 880)  # nu e in raport: ia cursul dilerului valabil in acea zi
    services.create(vendor, "r.xlsx", report([("05.03.2026", "Расход товара № 300 от 05.03.2026", "", 1760, 100)], opening=10))
    sheet = services.statement(Contract.objects.get(partner=vendor, currency="USD"))
    assert [(row["source"], row["rate"], row["amount"]) for row in sheet["rows"]] == [
        ("agent", Decimal("17.6000"), Decimal("100.00")), ("dealer", Decimal("17.6000"), Decimal("50.00"))]
    assert sheet["closing"] == Decimal("160.00")


def test_documents_on_the_lei_contract_of_the_same_kind_count_for_the_dealer(vendor, rates, dm):  # noqa: F811
    from partners.services import ensure_contracts

    ensure_contracts(vendor)
    lei = Contract.objects.get(partner=vendor, kind=Contract.BANK, currency="MDL")
    doc = dm("receipt", date(2026, 3, 5), 1760)
    doc.contract = lei
    doc.save()
    rec = services.create(vendor, "r.xlsx", report([("05.03.2026", "Расход товара № 300 от 05.03.2026", "", 1760, 100)], opening=0))
    assert rec.sections.get().lines.get().document == doc
    usd = Contract.objects.get(partner=vendor, currency="USD")
    assert [row["document"] for row in services.statement(usd)["rows"]] == [doc.id]


def test_dealers_come_from_the_reports_and_can_be_named(vendor, client, rates, dm):  # noqa: F811
    assert dealer.dealers() == []
    services.create(vendor, "r.xlsx", report(MARCH, opening=0))
    assert dealer.dealers() == [{"partner": vendor.id, "label": "Furnizor", "name": "Furnizor SRL", "currencies": ["USD"]}]
    dealer.save_dealers([{"partner": vendor.id, "label": "Alfa"}, {"partner": client.id, "label": " Beta "}])
    assert [(row["partner"], row["label"]) for row in dealer.dealers()] == [(vendor.id, "Alfa"), (client.id, "Beta")]
    from core.exceptions import BusinessError

    with pytest.raises(BusinessError):
        dealer.save_dealers([{"partner": vendor.id, "label": "Alfa"}, {"partner": client.id, "label": "alfa"}])


def test_month_table_has_every_day_with_all_rates(vendor, rates, dm):  # noqa: F811
    services.create(vendor, "r.xlsx", report(MARCH, opening=0))
    dealer.save_dealers([{"partner": vendor.id, "label": "Alfa"}])
    BankRate.objects.create(date=date(2026, 3, 5), name="maib", kind="bank", code="USD", buy=Decimal("17.30"), sell=Decimal("17.62"))
    BankRate.objects.create(date=date(2026, 3, 5), name="Deghest", kind="csv", code="USD", buy=Decimal("17.45"), sell=Decimal("17.55"))
    data = dealer.month(2026, 3, today=date(2026, 4, 15))
    assert data["month"] == "2026-03" and data["codes"] == ["USD", "EUR"] and len(data["days"]) == 31
    assert [d["label"] for d in data["dealers"]] == ["Alfa"]
    day = data["days"][4]
    usd = day["rates"]["USD"]
    assert day["date"] == date(2026, 3, 5)
    assert (usd["bnm"], usd["maib_buy"], usd["maib_sell"], usd["deghest_buy"], usd["deghest_sell"]) == (
        "17.5000", "17.30", "17.62", "17.45", "17.55")
    assert usd["dealers"][str(vendor.id)] == {"rate": "17.6500", "source": "report", "count": 2, "low": "17.5000", "high": "17.7000"}
    assert data["days"][6]["rates"]["USD"]["dealers"][str(vendor.id)] == {"rate": "17.6500", "source": "carried"}
    assert data["days"][0]["rates"]["USD"]["dealers"][str(vendor.id)] == {"rate": "17.5000", "source": "bnm"}
    assert usd["avg12"] == "17.5000"
    # Rezumatul lunii: media cursurilor; la diler, media zilelor cu operatiuni.
    assert data["summary"]["USD"]["bnm"] == "17.5000"
    assert data["summary"]["USD"]["dealers"][str(vendor.id)] == "17.6250"
    # Luna curenta se opreste la ziua de azi.
    assert len(dealer.month(2026, 3, today=date(2026, 3, 10))["days"]) == 10


def test_corrections_show_what_the_dealer_rate_changes_in_the_currency_balance(vendor, rates, dm):  # noqa: F811
    invoice = dm("receipt", date(2026, 3, 5), 1760, number="A1")
    lonely = dm("receipt", date(2026, 3, 20), 880, number="A2")
    services.create(vendor, "r.xlsx", report(
        [("05.03.2026", "Расход товара № 300 от 05.03.2026", "", 1760, 100),
         ("15.03.2026", "Расход товара № 301 от 15.03.2026", "", 3000, 150)], opening=0))
    dealer.save_dealers([{"partner": vendor.id, "label": "Alfa"}])
    data = dealer.month(2026, 3, today=date(2026, 4, 15))
    rows = {row["document"]: row for row in data["corrections"]}
    first = rows[invoice.id]
    # 1760 lei: la cursul implicit (BNM 17.50) fac 100.57 USD, la cursul dilerului 100 USD.
    assert (first["lei"], first["ref_rate"], first["ref_source"]) == (Decimal("1760"), Decimal("17.50"), "bnm")
    assert (first["rate"], first["source"]) == (Decimal("17.6000"), "agent")
    assert (first["amount_ref"], first["amount"], first["correction"]) == (Decimal("100.57"), Decimal("100.00"), Decimal("-0.57"))
    # Documentul care nu e in raport ia cursul dilerului din ziua lui (20 lei/USD, ultimul din raport).
    assert (rows[lonely.id]["source"], rows[lonely.id]["amount"]) == ("dealer", Decimal("44.00"))
    total = data["totals"][0]
    assert (total["label"], total["currency"], total["count"]) == ("Alfa", "USD", 2)
    assert total["correction"] == Decimal("-0.57") + (Decimal("44.00") - Decimal("50.29"))
    assert data["days"][4]["corrections"] == {"count": 1, "USD": Decimal("-0.57")}
    texts = [signal["text"] for signal in data["signals"]]
    assert any("nu e în raportul dilerului" in text for text in texts)      # A2
    assert any("lipsește din DM" in text for text in texts)                  # linia 301
    assert any("față de" in text and "20.0000" in text for text in texts)    # cursul zilei 15.03, departe de BNM


def test_month_endpoint_hides_corrections_from_those_without_treasury(vendor, rates, dm):  # noqa: F811
    dm("receipt", date(2026, 3, 5), 1760)
    services.create(vendor, "r.xlsx", report([("05.03.2026", "Расход товара № 300 от 05.03.2026", "", 1760, 100)], opening=0))
    seller = api_for(user_with_role("ana", "seller")).get("/api/rates/month/?month=2026-03").data
    assert len(seller["days"]) == 31 and seller["corrections"] is None and seller["signals"] == []
    assert "corrections" not in seller["days"][4]
    accountant = api_for(user_with_role("contabil", "accountant"))
    assert len(accountant.get("/api/rates/month/?month=2026-03").data["corrections"]) == 1
    assert accountant.get("/api/rates/month/?month=gresit").status_code == 400


def test_dealers_endpoint_reads_for_all_and_saves_with_treasury(vendor, rates, dm):  # noqa: F811
    seller = api_for(user_with_role("ana", "seller"))
    assert seller.get("/api/rates/dealers/").data == []
    assert seller.put("/api/rates/dealers/", [{"partner": vendor.id, "label": "Alfa"}], format="json").status_code == 403
    accountant = api_for(user_with_role("contabil", "accountant"))
    saved = accountant.put("/api/rates/dealers/", [{"partner": vendor.id, "label": "Alfa"}], format="json")
    assert saved.status_code == 200 and saved.data[0]["label"] == "Alfa"


def test_rates_endpoint_gives_the_dealer_rates_for_own_columns(vendor, rates, dm):  # noqa: F811
    services.create(vendor, "r.xlsx", report(MARCH, opening=0))
    dealer.save_dealers([{"partner": vendor.id, "label": "Alfa"}])
    data = api_for(user_with_role("ana", "seller")).get("/api/rates/").data
    # Azi e dupa perioada raportului: ramane ultimul curs al dilerului.
    assert Decimal(data["rates"]["USD_ALFA"]) == Decimal("17.60")
    assert data["dealers"] == [{"label": "Alfa", "name": "curs_alfa_usd", "code": "USD_ALFA", "currency": "USD"}]


def test_price_written_in_currency_is_sold_in_lei_at_the_rate_of_the_day():
    from catalog.prices import in_lei, price_for

    usd = Currency.objects.create(code="840", name="USD")
    lei = Currency.objects.create(code="498", name="Lei")
    day = date(2026, 11, 13)
    CurrencyRate.objects.create(code="USD", date=day, rate=Decimal("18.1762"))
    phone = Product.objects.create(code="P1", name="Telefon", sale_price=Decimal("100"), currency=usd)
    cable = Product.objects.create(code="P2", name="Cablu", sale_price=Decimal("100"), currency=lei)
    # Fara cursul maib: cel oficial. Cu el: maib vinde.
    assert price_for(phone, day=day) == Decimal("1817.62")
    BankRate.objects.create(date=day, name="maib", kind="bank", code="USD", buy=Decimal("18.05"), sell=Decimal("18.38"))
    assert price_for(phone, day=day) == Decimal("1838.00")
    assert price_for(cable, day=day) == Decimal("100.00")
    assert in_lei(phone, Decimal("10"), day) == (Decimal("183.80"), "USD", Decimal("18.38"))
    assert in_lei(cable, Decimal("10"), day) == (Decimal("10.00"), "", None)
    # Fara niciun curs pretul nu se inventeaza.
    from core.exceptions import BusinessError

    with pytest.raises(BusinessError):
        price_for(phone, day=date(2020, 1, 1))


def test_rates_endpoint_answers_for_the_day_of_a_document():
    for day, sell in ((10, "18.20"), (13, "18.38")):
        BankRate.objects.create(date=date(2026, 11, day), name="maib", kind="bank", code="USD", buy=Decimal("18.00"), sell=Decimal(sell))
    api = api_for(user_with_role("ana", "seller"))
    data = api.get("/api/rates/?date=2026-11-11").data
    assert Decimal(data["rates"]["USD"]) == Decimal("18.20") and data["date"] == date(2026, 11, 10)
    assert api.get("/api/rates/?date=ieri").status_code == 400


def test_site_feed_gives_currency_prices_in_lei():
    from insights import feed

    usd = Currency.objects.create(code="840", name="USD")
    Product.objects.create(code="P1", name="Telefon", sale_price=Decimal("100"), currency=usd)
    Product.objects.create(code="P2", name="Cablu", sale_price=Decimal("100"))
    Product.objects.create(code="P3", name="Fara curs", sale_price=Decimal("5"), currency=Currency.objects.create(code="978", name="EUR"))
    BankRate.objects.create(date=date(2026, 1, 5), name="maib", kind="bank", code="USD", buy=Decimal("18.05"), sell=Decimal("18.38"))
    assert {row["code"]: row["price"] for row in feed.rows()} == {"P1": "1838.00", "P2": "100.00", "P3": "0.00"}
