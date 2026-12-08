"""Cursurile bancilor comerciale, citite din tabelul public de pe curs.md: EUR si USD, la banci si la Deghest."""
from datetime import date
from decimal import Decimal

import pytest

from insights import cursmd
from insights.models import BankRate, CurrencyRate

from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db


def row(badge, name, eur, usd, gbp=("23,90", "23,98")):
    cells = "".join(
        f'<td class="column-{code} column-ind-{i}">{buy}</td>\n<td class="column-{code} column-ind-{i}">{sell}</td>'
        for i, (code, (buy, sell)) in enumerate((("EUR", eur), ("USD", usd), ("GBP", gbp)))
    )
    return f'''<tr class="x">
      <td class="bank_name"><span class="badge badge-bank">{badge}</span>
        <a href="/ro/office/x" title="str. Exemplu 1">
            {name}
        </a> <sup>2</sup></td>
      {cells}
    </tr>'''


PAGE = f'''<html><body>
<table class="table"><tr><td class="column-EUR">99,99</td><td class="column-EUR">99,99</td></tr></table>
<table id="tabelBankValute" class="tablesorter">
  <thead>
    <tr><th rowspan="2" class="bank_name header">Nume banca</th><td colspan="2" class="column-EUR column-ind-0">EUR</td>
        <td colspan="2" class="column-USD column-ind-1">USD</td></tr>
    <tr><th class="column-EUR column-ind-0 header">cump.</th><th class="column-EUR column-ind-0 header">vanz.</th>
        <th class="column-USD column-ind-1 header">cump.</th><th class="column-USD column-ind-1 header">vanz.</th></tr>
  </thead>
  <tbody>
    {row("BNM", "Banca Nationala", ("20,1574", "20,1574"), ("18,1762", "18,1762"))}
    {row("Bancă", "maib", ("20,07", "20,33"), ("18,05", "18,38"))}
    {row("Bancă", "Victoriabank", ("20,11", "20,32"), ("18,10", ""))}
    {row("CSV", "Deghest", ("20,10", "20,15"), ("18,06", "18,12"))}
    {row("CSV", "Deghest Filiala 1", ("20,10", "20,15"), ("18,06", "18,12"))}
    {row("CSV", "Blago", ("20,05", "20,14"), ("18,00", "18,10"))}
  </tbody>
</table></body></html>'''


def test_reads_banks_and_deghest_with_euro_and_dollar():
    rows = cursmd.parse(PAGE)
    assert [(r["name"], r["kind"]) for r in rows] == [("maib", "bank"), ("Victoriabank", "bank"), ("Deghest", "csv"), ("Deghest Filiala 1", "csv")]
    assert rows[0]["rates"] == {"EUR": (Decimal("20.07"), Decimal("20.33")), "USD": (Decimal("18.05"), Decimal("18.38"))}
    # O celula goala inseamna ca banca nu da acel curs; restul randului ramane.
    assert rows[1]["rates"] == {"EUR": (Decimal("20.11"), Decimal("20.32")), "USD": (Decimal("18.10"), None)}


def test_a_changed_page_is_reported_not_stored_as_empty():
    with pytest.raises(cursmd.PageChanged):
        cursmd.parse("<html><body><p>Pagina noua, fara tabel.</p></body></html>")


def test_refresh_stores_today_and_updates_on_the_next_read():
    day = date(2026, 11, 13)
    assert cursmd.refresh(today=day, fetch=lambda: PAGE) == 8
    assert BankRate.objects.count() == 8
    maib = BankRate.objects.get(date=day, name="maib", code="EUR")
    assert (maib.kind, maib.buy, maib.sell) == ("bank", Decimal("20.07"), Decimal("20.33"))
    later = PAGE.replace("20,33", "20,40")
    assert cursmd.refresh(today=day, fetch=lambda: later) == 8
    assert BankRate.objects.count() == 8
    assert BankRate.objects.get(date=day, name="maib", code="EUR").sell == Decimal("20.40")


def test_a_failed_read_keeps_what_was_stored():
    day = date(2026, 11, 13)
    cursmd.refresh(today=day, fetch=lambda: PAGE)

    def broken():
        raise OSError("fara internet")

    assert cursmd.refresh(today=day, fetch=broken) == 0
    assert BankRate.objects.count() == 8


def test_rates_screen_gets_the_day_with_bnm_and_the_best_rates():
    day = date(2026, 11, 13)
    cursmd.refresh(today=day, fetch=lambda: PAGE)
    CurrencyRate.objects.create(code="EUR", date=day, rate=Decimal("20.1574"))
    CurrencyRate.objects.create(code="USD", date=day, rate=Decimal("18.1762"))
    api = api_for(user_with_role("contabil", "accountant"))
    data = api.get("/api/rates/banks/?date=2026-11-13").data
    assert data["date"] == day and data["codes"] == ["EUR", "USD"]
    assert data["bnm"] == {"EUR": "20.1574", "USD": "18.1762"}
    names = [r["name"] for r in data["rows"]]
    assert names == ["maib", "Victoriabank", "Deghest", "Deghest Filiala 1"]
    assert data["rows"][0]["rates"]["EUR"] == {"buy": "20.07", "sell": "20.33"}
    assert data["rows"][1]["rates"]["USD"] == {"buy": "18.10", "sell": None}
    # Cel mai bun pentru noi: cine cumpara cel mai scump si cine vinde cel mai ieftin.
    assert data["best"]["EUR"] == {"buy": "20.11", "sell": "20.15"}
    assert data["best"]["USD"] == {"buy": "18.10", "sell": "18.12"}


def test_without_a_date_the_screen_shows_the_last_day_read():
    cursmd.refresh(today=date(2026, 11, 12), fetch=lambda: PAGE)
    api = api_for(user_with_role("ana", "seller"))
    assert api.get("/api/rates/banks/").data["date"] == date(2026, 11, 12)
    empty = api.get("/api/rates/banks/?date=2026-01-01").data
    assert empty["rows"] == [] and empty["date"] == date(2026, 1, 1)


def test_default_rate_for_display_is_maib_by_direction_with_bnm_as_fallback():
    from insights.rates import display_rate, rate_for

    day = date(2026, 11, 13)
    CurrencyRate.objects.create(code="USD", date=day, rate=Decimal("18.1762"))
    CurrencyRate.objects.create(code="EUR", date=day, rate=Decimal("20.1574"))
    # Fara cursul maib ramane cel oficial.
    assert display_rate("USD", day) == (Decimal("18.1762"), "bnm")
    cursmd.refresh(today=day, fetch=lambda: PAGE)
    # Calculele si platile: cat te costa valuta (maib vinde). Incasarile: cat iti da banca pe ea (maib cumpara).
    assert display_rate("USD", day) == (Decimal("18.38"), "maib")
    assert display_rate("USD", day, side="buy") == (Decimal("18.05"), "maib")
    assert display_rate("EUR", day) == (Decimal("20.33"), "maib")
    # A doua zi, pana la prima citire, ramane ultimul curs maib cunoscut.
    assert display_rate("USD", date(2026, 11, 14)) == (Decimal("18.38"), "maib")
    # Inaintea primei citiri maib: cursul oficial al acelei zile.
    assert display_rate("USD", date(2026, 11, 12)) == (None, "bnm")
    assert display_rate("MDL", day) == (Decimal("1"), "")
    # Documentele de bani raman la cursul oficial BNM.
    assert rate_for("USD", day) == Decimal("18.1762")


def test_rates_endpoint_gives_maib_first_and_keeps_bnm_beside_it():
    day = date(2026, 11, 13)
    CurrencyRate.objects.create(code="USD", date=day, rate=Decimal("18.1762"))
    CurrencyRate.objects.create(code="EUR", date=day, rate=Decimal("20.1574"))
    api = api_for(user_with_role("ana", "seller"))
    before = api.get("/api/rates/").data
    assert before["source"] == "bnm" and Decimal(before["rates"]["USD"]) == Decimal("18.1762")
    cursmd.refresh(today=day, fetch=lambda: PAGE)
    data = api.get("/api/rates/").data
    assert data["source"] == "maib" and data["date"] == day
    assert {code: Decimal(value) for code, value in data["rates"].items()} == {
        "USD": Decimal("18.38"), "EUR": Decimal("20.33"),
        "USD_BUY": Decimal("18.05"), "EUR_BUY": Decimal("20.07"),
        "USD_BNM": Decimal("18.1762"), "EUR_BNM": Decimal("20.1574"),
    }
