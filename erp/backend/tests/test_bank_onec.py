"""Extrasele intre DM si 1C, cu un 1C fals care tine extrasele ca documentul „Выписки банка”."""
from datetime import date
from decimal import Decimal

import pytest

from bank import journal as bank_journal
from bank.models import BankDay, BankImport, BankLine
from cash.models import MoneyAccount
from partners.models import Partner
from sync1c import bank as onec_bank
from sync1c.models import ExchangeItem

IBAN = "MD72AG000000009000000001"
DAY = date(2026, 11, 2)


class FakeOneC:
    def __init__(self, statements=None):
        self.statements = statements or []
        self.saved = []

    def company_accounts(self):
        return [{"code": "1", "name": "maib", "iban": IBAN}]

    def bank_statements(self, date_from, date_to):
        return [doc for doc in self.statements if str(date_from) <= doc["date"] <= str(date_to)]

    def bank_balance(self, account, code, day):
        total = 1000.0
        for doc in self.statements:
            if doc["date"] <= str(day):
                total += sum(row["in"] - row["out"] for row in doc["rows"])
        return total

    def save_statement(self, data):
        self.saved.append(data)
        doc = next((d for d in self.statements if d["date"] == str(data["date"]) and d["account_code"] == data["company_account_code"]), None)
        if doc is None:
            doc = {"date": str(data["date"]), "number": f"V{len(self.statements) + 1}", "account_code": data["company_account_code"],
                   "bank_account": data["bank_account"], "posted": True, "rows": []}
            self.statements.append(doc)
        numbers = {row["number"] for row in data["rows"]}
        doc["rows"] = [row for row in doc["rows"] if row["number"] not in numbers]
        doc["rows"] += [{"corr": r["corr"], "subconto": {"code": r["sub_code"]}, "in": float(r["in"]), "out": float(r["out"]),
                         "in_lei": float(r["in_lei"]), "out_lei": float(r["out_lei"]), "comment": r["comment"], "number": r["number"]}
                        for r in data["rows"]]
        return doc["number"]


@pytest.fixture
def setup(company):
    account = MoneyAccount.objects.create(company=company, name="maib curent", kind="bank", iban=IBAN, bank_ref="9000000001",
                                          allow_negative=True, onec_account="242.1")
    buyer = Partner.objects.create(name="Client SRL", fiscal_code="1003600000001")
    ExchangeItem.objects.create(company=company, kind="partner", object_id=buyer.id, code_1c="00123", state=ExchangeItem.CONFIRMED)
    item = BankImport.objects.create(account=account, filename="maib")
    lines = []
    for number, amount, purpose, partner in [("15", "500", "Plata FAC-1", buyer), ("16", "-5", "Comision deservire", None)]:
        line = BankLine(bank_import=item, fingerprint=number, date=DAY, amount=Decimal(amount), purpose=purpose, partner=partner, number=number)
        bank_journal.fill(line)
        line.state = BankLine.READY if (line.partner_id or line.corr_account) else BankLine.NEW
        line.save()
        lines.append(line)
    BankDay.objects.create(account=account, date=DAY, opening=Decimal("1000"), closing=Decimal("1495"))
    return account, buyer, lines


def test_fee_line_gets_the_1c_subconto_like_the_old_loader(setup):
    _, _, (_, fee) = setup
    assert (fee.corr_account, fee.sub_kind, fee.sub_code, fee.sub2_kind, fee.sub2_code) == ("713.9", "Затраты", "12/10", "", "")


def test_push_sends_the_day_and_checks_it_back(company, setup):
    account, _, lines = setup
    lines[1].state = BankLine.READY  # comisionul are cont 1C si subconto, fara partener
    lines[1].save()
    onec = FakeOneC()
    report = onec_bank.push(company, onec)
    assert report["sent"] == [{"account": "maib curent", "date": "2026-11-02", "rows": 2, "document": "V1"}]
    data = onec.saved[0]
    assert (data["company_account_code"], data["bank_account"], data["currency_code"]) == ("1", "242.1", "")
    income, fee = data["rows"]
    assert (income["corr"], income["sub_kind"], income["sub_code"], income["in"], income["number"]) == ("221.1", "Контрагенты", "00123", Decimal("500"), "15")
    assert (fee["corr"], fee["out"], fee["sub_kind"], fee["sub_code"]) == ("713.9", Decimal("5"), "Затраты", "12/10")
    assert report["checks"] == [{"account": "maib curent", "date": "2026-11-02", "ok": True, "problems": []}]
    day = BankDay.objects.get(account=account, date=DAY)
    assert (day.onec_doc, day.onec_in, day.onec_out, day.onec_closing) == ("V1", Decimal("500.00"), Decimal("5.00"), Decimal("1495.00"))
    assert set(BankLine.objects.values_list("onec_state", flat=True)) == {"in1c"}
    assert onec_bank.push(company, onec)["sent"] == []  # a doua oara nu mai pleaca nimic


def test_day_with_problems_does_not_leave(company, setup):
    _, buyer, lines = setup
    ExchangeItem.objects.filter(object_id=buyer.id).update(code_1c="")
    report = onec_bank.push(company, FakeOneC())
    assert report["sent"] == []
    assert "partenerul Client SRL nu e încă în 1C" in report["skipped"][0]["problems"][0]


def test_incomplete_maib_day_is_refused(company, setup):
    account, _, _ = setup
    BankDay.objects.filter(account=account).update(closing=Decimal("9999"))
    problems = onec_bank.check(company)[0]["problems"]
    assert any("nu e complet" in problem for problem in problems)


def test_rows_loaded_by_the_old_1c_loader_are_recognized(company, setup):
    account, _, _ = setup
    onec = FakeOneC([{"date": "2026-11-02", "number": "V7", "account_code": "1", "bank_account": "242.1", "posted": True, "rows": [
        {"corr": "221.1", "subconto": {}, "in": 500.0, "out": 0.0, "in_lei": 500.0, "out_lei": 0.0, "comment": "", "number": "15"},
    ]}])
    result = onec_bank.read(company, onec, date(2026, 11, 1), date(2026, 11, 3))
    assert result["statements"] == 1 and result["last_day"] == {"maib curent": "2026-11-02"}
    states = dict(BankLine.objects.values_list("number", "onec_state"))
    assert states == {"15": "in1c", "16": ""}
    account.refresh_from_db()
    assert account.onec_code == "1"


def test_maib_pull_starts_after_the_last_1c_day(company, setup):
    account, _, _ = setup
    BankDay.objects.filter(account=account).update(onec_doc="V1")
    assert bank_journal.start_day(account, date(2026, 11, 20)) == date(2026, 11, 3)
    assert bank_journal.start_day(account, date(2026, 11, 4)) == date(2026, 11, 1)  # cel putin ultimele 3 zile


def test_journal_shows_what_is_in_1c(company, setup):
    onec_bank.read(company, FakeOneC([{"date": "2026-11-02", "number": "V7", "account_code": "1", "bank_account": "242.1", "posted": True,
                                       "rows": [{"corr": "221.1", "subconto": {}, "in": 500.0, "out": 5.0, "in_lei": 500.0, "out_lei": 5.0,
                                                 "comment": "", "number": "15"}]}]), date(2026, 11, 1), date(2026, 11, 3))
    [row] = bank_journal.journal()
    assert (row["onec_doc"], row["onec_in"], row["onec_closing"], row["onec_match"], row["in1c"]) == ("V7", Decimal("500.00"), Decimal("1495.00"), True, 1)


def test_bank_jobs_need_the_1c_link(company, settings):
    from core.exceptions import BusinessError
    from sync1c import direct

    settings.ONEC_BASE_PATH = ""
    with pytest.raises(BusinessError):
        direct.request_job(company, "bank_read")
    settings.ONEC_BASE_PATH = r"E:\1C"
    job = direct.request_job(company, "bank_push", {"date_from": "2026-11-01"})
    assert (job.action, job.params) == ("bank_push", {"date_from": "2026-11-01"})


def test_only_account_codes_reach_1c_expressions(company, setup):
    from sync1c.onec import account_code

    assert account_code("242.1") == "242.1"
    for bad in ('221.1") + Сообщить("x', "abc", "", "221.1.2.3.4"):
        with pytest.raises(ValueError):
            account_code(bad)
    _, _, lines = setup
    BankLine.objects.filter(pk=lines[0].pk).update(corr_account='221.1") + 1 + ("')
    problems = onec_bank.check(company)[0]["problems"]
    assert any("nu e valid" in problem for problem in problems)


def test_edited_account_must_look_like_an_account(setup):
    from .helpers import api_for, user_with_role

    _, _, lines = setup
    api = api_for(user_with_role("contabil", "accountant"))
    bad = api.patch(f"/api/bank/lines/{lines[0].id}/", {"corr_account": 'x") + Сообщить("'}, format="json")
    assert bad.status_code == 400
    good = api.patch(f"/api/bank/lines/{lines[0].id}/", {"corr_account": "221.2"}, format="json")
    assert good.data["corr_account"] == "221.2"


def test_old_account_numbers_in_1c_are_linked(company):
    current = MoneyAccount.objects.create(company=company, name="0002", kind="bank", iban="MD53AG000000090000000002", bank_ref="90000000002")
    card = MoneyAccount.objects.create(company=company, name="card", kind="bank", iban="MD39AG000000090000000004", bank_ref="90000000004")

    class OldNumbers(FakeOneC):
        def company_accounts(self):
            return [{"code": "2", "name": "maib", "iban": "90000000002"}, {"code": "3", "name": "card", "iban": "MD39 AG00 0000 0900 0000 0004"},
                    {"code": "4", "name": "scurt", "iban": "0004"}]

    assert onec_bank.link_accounts(OldNumbers()) == 2
    current.refresh_from_db()
    card.refresh_from_db()
    assert (current.onec_code, card.onec_code) == ("2", "3")


def test_day_booked_on_another_date_still_reconciles_with_the_neighbours(company, setup):
    """maib: o incasare de 100 apare la 02.11, dar soldul o ia la 03.11. Zilele singure nu se leaga, impreuna da."""
    from bank.journal import maib_consistent

    account, _, lines = setup  # 02.11: +500 si -5
    BankLine.objects.create(bank_import=lines[0].bank_import, fingerprint="x100", date=DAY, amount=Decimal("100"), number="17")
    BankDay.objects.filter(account=account, date=DAY).update(opening=Decimal("1000"), closing=Decimal("1495"))
    BankDay.objects.create(account=account, date=date(2026, 11, 3), opening=Decimal("1495"), closing=Decimal("1595"))
    assert maib_consistent(account, DAY) is True
    assert maib_consistent(account, date(2026, 11, 3)) is True
    assert not any("nu e complet" in p for d in onec_bank.check(company) for p in d["problems"])
    # O tranzactie lipsa de-a binelea: nici fereastra nu se mai leaga.
    BankDay.objects.filter(account=account, date=date(2026, 11, 3)).update(closing=Decimal("9999"))
    assert maib_consistent(account, DAY) is False
    assert any("nu e complet" in p for d in onec_bank.check(company) for p in d["problems"])


def test_daily_1c_balance_is_counted_back_from_today(company, setup):
    """1C 7.7 da soldul de acum; soldul fiecarei zile = acum minus miscarile extraselor de dupa ea."""
    account, _, _ = setup

    class Now(FakeOneC):
        def bank_balance(self, account_code, code, day):
            return 2000.0  # soldul de azi, oricare ar fi ziua ceruta

    onec = Now([
        {"date": "2026-11-02", "number": "V1", "account_code": "1", "bank_account": "242.1", "posted": True,
         "rows": [{"corr": "221.1", "subconto": {}, "in": 500.0, "out": 0.0, "in_lei": 500.0, "out_lei": 0.0, "comment": "", "number": "15"}]},
        {"date": "2026-11-03", "number": "V2", "account_code": "1", "bank_account": "242.1", "posted": True,
         "rows": [{"corr": "521.1", "subconto": {}, "in": 0.0, "out": 300.0, "in_lei": 0.0, "out_lei": 300.0, "comment": "", "number": "16"}]},
    ])
    onec_bank.read(company, onec, date(2026, 11, 1), date(2026, 11, 3))
    closing = dict(BankDay.objects.filter(account=account).values_list("date", "onec_closing"))
    assert closing[date(2026, 11, 3)] == Decimal("2000.00") and closing[date(2026, 11, 2)] == Decimal("2300.00")
    account.refresh_from_db()
    assert account.onec_balance == Decimal("2000.00")


def test_1c_balance_that_cannot_be_read_is_cleared_not_kept(company, setup):
    """Contul firmei negasit in 1C pe niciun subconto: DM nu arata un sold vechi sau gresit."""
    account, _, _ = setup
    MoneyAccount.objects.filter(pk=account.pk).update(onec_balance=Decimal("2386060.00"))

    class Missing(FakeOneC):
        def bank_balance(self, account_code, code, day):
            return None

    onec_bank.read(company, Missing(), date(2026, 11, 1), date(2026, 11, 3))
    account.refresh_from_db()
    assert account.onec_balance is None


def test_1c_balance_of_a_currency_account_is_asked_in_its_currency(company, setup):
    """Contul in valuta se compara cu banca in valuta lui, nu in lei."""
    account, _, _ = setup
    MoneyAccount.objects.filter(pk=account.pk).update(currencies=["USD"])
    asked = []

    class Currency(FakeOneC):
        def bank_balance(self, account_code, code, day, currency=""):
            asked.append(currency)
            return 190.63 if currency else 3381.93

    onec_bank.read(company, Currency(), date(2026, 11, 1), date(2026, 11, 3))
    account.refresh_from_db()
    assert asked == ["USD"] and account.onec_balance == Decimal("190.63")


def test_only_the_main_bank_account_goes_to_1c(company, setup):
    """In 1C merge doar contul bancar principal (cel bifat implicit); celelalte conturi raman in DM."""
    account, buyer, _ = setup
    other = MoneyAccount.objects.create(company=company, name="alt cont", kind="bank", iban="MD00XX0000000000000000001")
    item = BankImport.objects.create(account=other, filename="alt")
    BankLine.objects.create(bank_import=item, fingerprint="x1", date=DAY, amount=Decimal("7"), purpose="Plata", partner=buyer,
                            number="99", state=BankLine.READY)
    assert onec_bank.main_account(company) == account
    assert {a for a, _ in onec_bank.pending_days(company)} == {account.id}
    account.is_default = False
    account.save()
    other.is_default = True
    other.save()
    assert onec_bank.main_account(company) == other
    assert {a for a, _ in onec_bank.pending_days(company)} == {other.id}


def test_cash_default_does_not_hide_the_bank(company, setup):
    account, _, _ = setup
    MoneyAccount.objects.filter(company=company, kind="cash").update(is_default=False)
    cash = MoneyAccount.objects.create(company=company, name="Casa", kind="cash", is_default=True)
    assert cash.is_default
    assert onec_bank.main_account(company) == account
