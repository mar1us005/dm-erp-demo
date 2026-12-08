"""Jurnalul de banca: un rand pe zi si pe cont, conturile 1C propuse ca in incarcarea din 1C, aducerea automata din maib."""
from datetime import date
from decimal import Decimal

import pytest

from bank import journal as bank_journal
from bank import maib
from bank.models import BankDay, BankImport, BankLine
from cash.models import MoneyAccount
from partners.models import Contract, Partner

from .helpers import api_for, user_with_role
from .test_maib import OUR, FakeBank


@pytest.fixture(autouse=True)
def access(settings):
    maib._tokens.clear()
    settings.MAIB_CLIENT_ID, settings.MAIB_CLIENT_SECRET, settings.MAIB_TEST = "id-test", "secret-test", False


@pytest.fixture
def linked(company):
    return MoneyAccount.objects.create(company=company, name="maib lei", kind="bank", iban=OUR, bank_ref="22516850000", allow_negative=True)


@pytest.fixture
def buyer(db):
    return Partner.objects.create(name="Client SRL", fiscal_code="1003600000001")


def line(account, amount, purpose="", partner=None, day=date(2026, 11, 2)):
    item = BankImport.objects.get_or_create(account=account, filename="test")[0]
    row = BankLine(bank_import=item, fingerprint=f"{amount}-{purpose}-{day}", date=day, amount=Decimal(amount), purpose=purpose, partner=partner)
    bank_journal.fill(row)
    row.state = BankLine.READY if row.partner_id or row.category_id else BankLine.NEW
    row.save()
    return row


def test_accounts_like_the_1c_loader(linked, buyer):
    assert line(linked, "100", partner=buyer).corr_account == "221.1"
    assert line(linked, "-80", "Plata marfa", partner=buyer).corr_account == "521.1"
    assert line(linked, "-5", "Comision deservire").corr_account == "713.9"
    assert line(linked, "-900", "/P102/900 Taxa pe valoarea adaugata la marfurile produse").corr_account == "534.2"
    assert line(linked, "-300", "/P102/300 Contributii de asigurari sociale de stat obligatorii virate de angajatori").corr_account == "533.1"
    assert line(linked, "-1", "/P102/1 altceva").corr_account == ""
    assert line(linked, "-2", "Fara partener").corr_account == ""


def test_single_bank_contract_is_chosen(linked, buyer):
    bank = Contract.objects.create(partner=buyer, kind=Contract.BANK, name="Contract banca")
    Contract.objects.create(partner=buyer, kind=Contract.CASH, name="Numerar")
    assert line(linked, "10", partner=buyer).contract == bank


def test_auto_pull_keeps_day_balances_and_never_duplicates(linked, buyer):
    first = bank_journal.pull_all(days=3, today=date(2026, 11, 3), transport=FakeBank())
    assert first[0] == {"account": linked.id, "name": "maib lei", "new": 2, "error": ""}
    assert [item["name"] for item in first] == ["maib lei", "maib curent USD ··0001"]  # contul USD din maib s-a adaugat singur
    again = bank_journal.pull_all(days=3, today=date(2026, 11, 3), transport=FakeBank())
    assert again[0]["new"] == 0
    assert BankImport.objects.count() == 1  # aducerea fara randuri noi nu lasa importuri goale
    day = BankDay.objects.get(account=linked, date=date(2026, 11, 2))
    assert (day.opening, day.closing) == (Decimal("100.00"), Decimal("1050.00"))
    [row] = bank_journal.journal(date_from=date(2026, 11, 1), date_to=date(2026, 11, 3))
    assert (row["in"], row["out"], row["closing"], row["mismatch"], row["ready"]) == (Decimal("1000.00"), Decimal("50.00"), Decimal("1050.00"), False, 2)


def test_missing_line_shows_as_mismatch(linked):
    BankDay.objects.create(account=linked, date=date(2026, 11, 2), opening=Decimal("100"), closing=Decimal("500"))
    line(linked, "300")
    [row] = bank_journal.journal()
    assert row["mismatch"] is True


def test_one_failing_account_does_not_stop_the_others(company, linked):
    MoneyAccount.objects.create(company=company, name="maib alt", kind="bank", bank_ref="999")

    def flaky(url, data, headers):
        if "999" in data.decode():
            raise maib.MaibError("maib nu răspunde. Verifică dacă serverul are acces la internet.")
        return FakeBank()(url, data, headers)

    result = {item["name"]: item for item in bank_journal.pull_all(today=date(2026, 11, 3), transport=flaky)}
    assert result["maib lei"]["new"] == 2 and "nu răspunde" in result["maib alt"]["error"]


def test_nothing_is_asked_without_access(settings, linked):
    settings.MAIB_CLIENT_SECRET = ""
    assert bank_journal.pull_all(transport=FakeBank()) == []


def test_day_api_edit_and_post(linked, buyer):
    bank_journal.pull_all(today=date(2026, 11, 3), transport=FakeBank())
    contract = Contract.objects.create(partner=buyer, kind=Contract.BANK, name="Principal", is_main=True)
    Contract.objects.create(partner=buyer, kind=Contract.BANK, name="Al doilea")
    api = api_for(user_with_role("contabil", "accountant"))
    journal = api.get("/api/bank/journal/").data
    assert journal[0]["closing"] == "1050.00"
    day = api.get(f"/api/bank/journal/day/?account={linked.id}&date=2026-11-02").data
    income = next(row for row in day["lines"] if row["amount"] > 0)
    assert {c["name"] for c in income["contracts"]} == {"Principal (MDL)", "Al doilea (MDL)"}
    changed = api.patch(f"/api/bank/lines/{income['id']}/", {"contract": contract.id, "corr_account": "221.2"}, format="json").data
    assert (changed["contract"], changed["corr_account"]) == (contract.id, "221.2")
    posted = api.post("/api/bank/journal/day/", {"account": linked.id, "date": "2026-11-02"}, format="json").data
    assert posted == {"posted": 2}
    income_line = BankLine.objects.get(pk=income["id"])
    assert income_line.document.contract_id == contract.id


def test_seller_cannot_open_the_bank_journal(linked):
    assert api_for(user_with_role("ana", "seller")).get("/api/bank/journal/").status_code == 403


def test_pull_from_screen_starts_at_the_chosen_period(linked):
    asked = []

    def bank(url, data, headers):
        asked.append(data.decode())
        return FakeBank()(url, data, headers)

    bank_journal.pull_all(days=3, today=date(2026, 11, 20), transport=bank)
    assert "<From>20261117</From>" in [b for b in asked if "<From>" in b][-1]  # fara 1C si fara perioada: ultimele 3 zile
    bank_journal.pull_all(days=3, today=date(2026, 11, 20), transport=bank, since=date(2026, 11, 1))
    assert "<From>20261101</From>" in [b for b in asked if "<From>" in b][-1]
