"""Verificarea lunara cu agentul in valuta: citirea rapoartelor, potrivirea cu DM, verificarile si inchiderea."""
from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook

from documents.models import Document
from insights.models import CurrencyRate
from partners.models import Contract
from reconcile import services
from reconcile.models import DocumentRate, Line
from reconcile.parsers import parse
from settlements.models import PartnerMove

from .helpers import api_for, user_with_role


def xlsx(rows):
    book = Workbook()
    sheet = book.active
    for row in rows:
        sheet.append(row)
    out = BytesIO()
    book.save(out)
    return out.getvalue()


HEAD = ["ПП", "Дата операции", "Документ", "", "Приход", "Расход", "Сумма в у.е.", "Остаток в у.е.", "Сумма, MDL"]


def report(lines, opening=100, name="Основной USD", cash=None):
    """Raportul pe client: lei si USD pe fiecare document, un bloc pe contract."""
    rows = [["", "", "Отчет по клиенту"], ["", "", "за период от 01.03.2026 до 31.03.2026"], HEAD,
            ["", f"Остаток на начало по {name}", "", "", "", "", "", opening]]
    balance = Decimal(opening)
    for i, (day, title, note, lei, usd) in enumerate(lines, 1):
        balance += Decimal(str(usd))
        paid_in, paid_out = (abs(lei), "") if usd < 0 else ("", lei)
        rows.append([i, day, title, note, paid_in, paid_out, usd, float(balance), lei if usd > 0 else ""])
        rows.append(["", "COD-1", "Produs oarecare", "", "", "", "", "", ""])
    rows.append(["", f"Остаток на конец по {name}", "", "", "", "", "", float(balance)])
    if cash:
        rows.append(["", "Остаток на начало по Залог USD", "", "", "", "", "", 0])
        rest = Decimal("0")
        for i, (day, title, note, lei, usd) in enumerate(cash, 1):
            rest += Decimal(str(usd))
            paid_in, paid_out = (abs(lei), "") if usd < 0 else ("", lei)
            rows.append([i, day, title, note, paid_in, paid_out, usd, float(rest), ""])
        rows.append(["", "Остаток на конец по Залог USD", "", "", "", "", "", float(rest)])
    return xlsx(rows)


def act(lines, opening=50):
    """Actul de verificare din 1C, doar in valuta."""
    rows = [["Акт сверки взаиморасчетов с контрагентами."], ["Параметры:", "", "Дата кон: 31.03.2026 23:59:59"],
            ["", "", "Дата нач: 01.03.2026 0:00:00"],
            ["Клиент", "Сделка", "Сальдо на начало", "", "Увеличение долга клиента", "Уменьшение долга клиента", "Сальдо на конец", ""],
            ["", "", "Нам", "Мы", "", "", "Нам", "Мы"]]
    total = Decimal(opening) + sum(Decimal(str(up)) - Decimal(str(down)) for _, _, up, down in lines)
    rows.append(["DemoTrade SRL", "", opening, "", "", "", float(total), ""])
    balance = Decimal(opening)
    for title, number, up, down in lines:
        rows.append([f"{title} {number} от 05.03.2026 12:00:00", "", float(balance), "", up or "", down or "", 0, ""])
        rows.append(["220752", "", "", "", "", "", "", ""])
        balance += Decimal(str(up)) - Decimal(str(down))
    return xlsx(rows)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Testele nu descarca nimic de la BNM."""
    from insights import bnm

    def fail(day):
        raise OSError("fara internet in teste")

    monkeypatch.setattr(bnm, "fetch", fail)


def test_missing_bnm_days_are_fetched_once(db, monkeypatch):
    from insights import bnm

    asked = []
    monkeypatch.setattr(bnm, "fetch", lambda day: asked.append(day) or {"USD": Decimal("17.3")})
    CurrencyRate.objects.create(code="USD", date=date(2026, 3, 2), rate=Decimal("17.2"))
    assert bnm.ensure({date(2026, 3, 2), date(2026, 3, 3)}) == 1
    assert asked == [date(2026, 3, 3)] and bnm.rate_on("USD", date(2026, 3, 3)) == Decimal("17.3")


@pytest.fixture
def rates(db):
    for day in range(1, 32):
        CurrencyRate.objects.create(code="USD", date=date(2026, 3, day), rate=Decimal("17.50"))


@pytest.fixture
def dm(company, vendor):
    """Documentele din DM in lei: facturile furnizorului cresc datoria noastra (miscare negativa), platile o scad."""

    def _make(doc_type, day, lei, number=""):
        doc = Document.objects.create(company=company, doc_type=doc_type, date=day, partner=vendor, number=number,
                                      total=Decimal(str(abs(lei))), status=Document.POSTED)
        sign = 1 if doc_type == "payment_order" else -1
        PartnerMove.objects.create(partner=vendor, document=doc, date=day, amount=sign * Decimal(str(lei)))
        return doc

    return _make


def test_report_is_read_with_sections_and_written_rates():
    data = parse("r.xlsx", report(
        [("05.03.2026", "Расход товара № 300 от 05.03.2026", "", 1750, 100),
         ("10.03.2026", "Банк приход № 77 от 10.03.2026", "Курс MAIB: 17.4000", -1740, -100)],
        cash=[("12.03.2026", "Расход товара № 9 от 12.03.2026", "", 350, 20)],
    ))
    assert data["format"] == "report"
    assert (data["date_from"], data["date_to"]) == (date(2026, 3, 1), date(2026, 3, 31))
    main, cash = data["sections"]
    assert main["name"] == "Основной USD" and main["opening"] == Decimal("100") and main["closing"] == Decimal("100")
    assert [line["kind"] for line in main["lines"]] == ["invoice", "payment"]
    assert main["lines"][1]["lei"] == Decimal("-1740") and main["lines"][1]["written_rate"] == Decimal("17.4000")
    assert cash["name"] == "Залог USD" and cash["closing"] == Decimal("20") and main["consistent"]


def test_act_is_read_in_currency_only():
    data = parse("a.xlsx", act([("Расходная накладная (РН)", "00000004935", 200, 0),
                                ("Платежное поручение входящее", "00000002293", 0, 150)]))
    section = data["sections"][0]
    assert data["format"] == "act" and section["opening"] == Decimal("50") and section["closing"] == Decimal("100")
    assert [(line["kind"], line["amount"], line["lei"]) for line in section["lines"]] == [
        ("invoice", Decimal("200"), None), ("payment", Decimal("-150"), None)]


def test_unknown_file_is_refused():
    from core.exceptions import BusinessError

    with pytest.raises(BusinessError):
        parse("x.xlsx", xlsx([["oarecare"], ["tabel", "fara", "antet"]]))


def test_report_lines_match_dm_by_lei_and_problems_are_flagged(vendor, rates, dm):
    invoice = dm("receipt", date(2026, 3, 5), 1750)
    payment = dm("payment_order", date(2026, 3, 10), 1740)
    dm("receipt", date(2026, 3, 20), 500)  # nu e la agent
    rec = services.create(vendor, "r.xlsx", report(
        [("05.03.2026", "Расход товара № 300 от 05.03.2026", "", 1750, 100),
         ("10.03.2026", "Банк приход № 77 от 10.03.2026", "Курс MAIB: 17.8500", -1740, -100),
         ("15.03.2026", "Расход товара № 301 от 15.03.2026", "", 3000, 150),
         ("25.03.2026", "Банк приход № 78 от 25.03.2026", "", -3500, -200)],
        opening=0,
    ))
    lines = {line.number: line for line in Line.objects.filter(section__reconciliation=rec)}
    assert lines["300"].document == invoice and lines["300"].state == Line.MATCHED and lines["300"].rate == Decimal("17.5000")
    assert lines["77"].document == payment and lines["77"].state == Line.CHECK
    assert any("17.85" in issue for issue in lines["77"].issues)  # cursul scris nu bate cu sumele
    assert lines["301"].state == Line.AGENT_ONLY  # factura n-a ajuns in DM
    assert lines["301"].issues and "BNM" in lines["301"].issues[0]  # 20 lei/USD fata de 17.50
    assert any("avans" in issue for issue in lines["78"].issues)  # dupa plata soldul trece sub zero
    summary = services.summary(rec)
    assert [row["lei"] for row in summary["dm_only"]] == [Decimal("500")]
    contract = Contract.objects.get(partner=vendor)
    assert (contract.currency, contract.kind, contract.is_main) == ("USD", Contract.BANK, True)


def test_cash_block_goes_to_a_cash_contract(vendor, rates, dm):
    dm("receipt", date(2026, 3, 12), 350)
    rec = services.create(vendor, "r.xlsx", report([], opening=5, cash=[("12.03.2026", "Расход товара № 9 от 12.03.2026", "", 350, 20)]))
    kinds = sorted(rec.sections.values_list("name", "contract__kind"))
    assert kinds == [("Залог USD", Contract.CASH), ("Основной USD", Contract.BANK)]


def test_act_lines_match_by_rate_close_to_bnm(vendor, rates, dm):
    right = dm("receipt", date(2026, 3, 5), 3510)    # 200 USD la 17.55
    dm("receipt", date(2026, 3, 6), 5000)            # alt document, curs absurd
    paid = dm("payment_order", date(2026, 3, 5), 2620)  # 150 USD la 17.47
    rec = services.create(vendor, "a.xlsx", act([("Расходная накладная (РН)", "1", 200, 0),
                                                  ("Платежное поручение входящее", "2", 0, 150)]))
    lines = {line.number: line for line in Line.objects.filter(section__reconciliation=rec)}
    assert lines["1"].document == right and lines["1"].rate == Decimal("17.5500")
    assert lines["2"].document == paid and lines["2"].state == Line.MATCHED


def test_close_keeps_agent_rates_for_the_currency_statement(vendor, rates, dm):
    invoice = dm("receipt", date(2026, 3, 5), 1760)
    dm("receipt", date(2026, 3, 20), 875)  # nu e in raport: in fisa intra la cursul agentului din acea zi (17.60)
    rec = services.create(vendor, "r.xlsx", report(
        [("05.03.2026", "Расход товара № 300 от 05.03.2026", "", 1760, 100)], opening=10))
    services.close(rec)
    contract = Contract.objects.get(partner=vendor)
    assert DocumentRate.objects.get(document=invoice).rate == Decimal("17.6000")
    sheet = services.statement(contract)
    assert sheet["opening"] == Decimal("10")
    assert [(row["source"], row["amount"]) for row in sheet["rows"]] == [("agent", Decimal("100")), ("dealer", Decimal("49.72"))]
    assert sheet["closing"] == Decimal("159.72")
    from core.exceptions import BusinessError

    with pytest.raises(BusinessError):  # aceeasi luna nu se incarca de doua ori
        services.create(vendor, "r.xlsx", report([], opening=10))
    services.reopen(rec)
    assert not DocumentRate.objects.exists()


def test_api_upload_relink_ignore_and_close(vendor, rates, dm):
    first = dm("receipt", date(2026, 3, 5), 1750)
    other = dm("receipt", date(2026, 3, 7), 1700)
    api = api_for(user_with_role("contabil", "accountant"))
    from django.core.files.uploadedfile import SimpleUploadedFile

    body = report([("05.03.2026", "Расход товара № 300 от 05.03.2026", "", 1750, 100),
                   ("06.03.2026", "Расход товара № 301 от 06.03.2026", "", 999, 57)], opening=0)
    response = api.post("/api/reconciliations/", {"partner": vendor.id, "file": SimpleUploadedFile("r.xlsx", body)})
    assert response.status_code == 201, response.data
    data = response.data
    line = next(row for row in data["lines"] if row["number"] == "300")
    assert line["document"] == first.id
    missing = next(row for row in data["lines"] if row["number"] == "301")
    assert missing["state"] == Line.AGENT_ONLY
    assert [row["document"] for row in data["dm_only"]] == [other.id]
    data = api.post(f"/api/reconciliations/{data['id']}/line/", {"line": missing["id"], "document": other.id}, format="json").data
    linked = next(row for row in data["lines"] if row["number"] == "301")
    assert linked["document"] == other.id and linked["state"] == Line.ACCEPTED and data["dm_only"] == []
    data = api.post(f"/api/reconciliations/{data['id']}/line/", {"line": line["id"], "state": "ignored"}, format="json").data
    assert next(row for row in data["lines"] if row["number"] == "300")["state"] == Line.IGNORED
    data = api.post(f"/api/reconciliations/{data['id']}/close/").data
    assert data["state"] == "closed"
    assert list(DocumentRate.objects.values_list("document_id", flat=True)) == [other.id]
    seller = api_for(user_with_role("vanzator", "seller"))
    assert seller.get("/api/reconciliations/").status_code == 403
