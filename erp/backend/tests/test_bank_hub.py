"""Jurnalul de banca nou: cardurile conturilor, randurile introduse direct in 1C, istoricul, inregistrarea cu alegeri,
soldurile partenerilor DM (banca) fata de 1C."""
from datetime import date
from decimal import Decimal

from bank import hub as bank_hub
from bank.models import BankDay, BankLine, OneCBankRow
from cash.models import MoneyAccount
from partners.models import Contract
from sync1c import bank as onec_bank
from sync1c.models import ExchangeItem, OneCPartnerBalance, SyncJob

from .helpers import api_for, user_with_role
from .test_bank_onec import DAY, FakeOneC, setup  # noqa: F401 - setup e fixture

STATEMENT = {"date": "2026-11-02", "number": "V7", "account_code": "1", "bank_account": "242.1", "posted": True, "rows": [
    {"corr": "221.1", "subconto": {"code": "00123", "name": "Client SRL", "fiscal_code": "1003600000001"}, "in": 500.0, "out": 0.0,
     "in_lei": 500.0, "out_lei": 0.0, "comment": "Plata FAC-1", "number": "15"},
    {"corr": "521.1", "subconto": {"code": "00123", "name": "Client SRL", "fiscal_code": ""}, "in": 0.0, "out": 70.0,
     "in_lei": 0.0, "out_lei": 70.0, "comment": "Introdus de contabil", "number": ""},
    {"corr": "714.5", "subconto": {"code": "7", "name": "Altele", "fiscal_code": ""}, "in": 0.0, "out": 12.0,
     "in_lei": 0.0, "out_lei": 12.0, "comment": "Din procesarea veche", "number": "99"},
]}


def test_rows_entered_directly_in_1c_are_kept_and_can_be_taken(company, setup):  # noqa: F811
    account, buyer, _ = setup
    onec_bank.read(company, FakeOneC([dict(STATEMENT)]), date(2026, 11, 1), date(2026, 11, 3))
    rows = {r.comment: r for r in OneCBankRow.objects.all()}
    assert set(rows) == {"Introdus de contabil", "Din procesarea veche"}
    assert rows["Introdus de contabil"].manual and not rows["Din procesarea veche"].manual
    assert rows["Introdus de contabil"].amount == Decimal("-70.00")
    [day] = bank_hub.history(account)
    assert (day["document"], day["from_dm"], day["manual"], day["old_loader"]) == ("V7", 1, 1, 1)
    line = bank_hub.take_onec_row(rows["Introdus de contabil"])
    assert (line.partner, line.onec_state, line.state, line.corr_account) == (buyer, "in1c", BankLine.POSTED, "521.1")
    assert line.document.doc_type == "cash_out"
    onec_bank.read(company, FakeOneC([dict(STATEMENT)]), date(2026, 11, 1), date(2026, 11, 3))
    assert OneCBankRow.objects.filter(line__isnull=True).count() == 1  # cel preluat nu revine


def test_account_cards_show_balances_and_what_waits(company, setup):  # noqa: F811
    account, _, _ = setup
    [card] = [c for c in bank_hub.account_cards(company) if c["id"] == account.id]
    assert (card["bank"]["balance"], card["pending"], card["to1c"], card["status"]) == ("1495.00", 2, 2, "warn")
    BankDay.objects.filter(account=account).update(onec_closing=Decimal("1000"))
    [card] = [c for c in bank_hub.account_cards(company) if c["id"] == account.id]
    assert card["status"] == "danger" and card["onec"]["balance"] == "1000.00"


def test_register_chosen_days_in_dm_and_1c(company, setup):  # noqa: F811
    account, _, lines = setup
    lines[1].state = BankLine.READY
    lines[1].save()
    api = api_for(user_with_role("contabil", "accountant"))
    planned = api.get(f"/api/bank/journal/plan/?company={company.id}&accounts={account.id}").data
    assert [p["key"] for p in planned] == [f"{account.id}|2026-11-02"] and planned[0]["to_dm"] == 2
    done = api.post("/api/bank/journal/register/", {"company": company.id, "keys": planned[0]["key"].split(), "dm": True, "onec": False},
                    format="json").data
    assert done == {"posted": 2, "job": None}
    from django.conf import settings

    settings.ONEC_BASE_PATH = r"E:\1C"
    sent = api.post("/api/bank/journal/register/", {"company": company.id, "keys": [planned[0]["key"]], "dm": False, "onec": True},
                    format="json").data
    assert SyncJob.objects.get(pk=sent["job"]).params == {"days": [planned[0]["key"]]}


def test_push_only_the_chosen_days(company, setup):  # noqa: F811
    account, _, lines = setup
    lines[1].state = BankLine.READY
    lines[1].save()
    onec = FakeOneC()
    assert onec_bank.push(company, onec, {"days": [f"{account.id}|2026-11-05"]})["sent"] == []
    assert len(onec_bank.push(company, onec, {"days": [f"{account.id}|2026-11-02"]})["sent"]) == 1


def test_partner_balances_bank_vs_1c_cash_apart(company, setup, make_doc, product, receipt):  # noqa: F811
    from documents.services import post_document

    _, buyer, _ = setup
    receipt(date(2026, 11, 1), 5, "50")
    bank = Contract.objects.create(partner=buyer, kind=Contract.BANK, name="Banca", is_main=True)
    cash = Contract.objects.create(partner=buyer, kind=Contract.CASH, name="Numerar")
    on_bank = make_doc("invoice", buyer, DAY, lines=[(product, 1, Decimal("100"))])
    on_bank.contract = bank
    on_bank.save()
    post_document(on_bank)
    on_cash = make_doc("invoice", buyer, DAY, lines=[(product, 1, Decimal("40"))])
    on_cash.contract = cash
    on_cash.save()
    post_document(on_cash)
    OneCPartnerBalance.objects.create(code="00123", receivable=Decimal("100"), payable=Decimal("0"), read_at="2026-11-02T10:00Z")
    [row] = [r for r in bank_hub.partner_balances(company)["rows"] if r["partner"] == buyer.id]
    assert (row["dm_bank"], row["dm_cash"], row["onec"], row["difference"]) == ("100.00", "40.00", "100.00", "0.00")
    assert ExchangeItem.objects.filter(object_id=buyer.id, code_1c="00123").exists()


def test_new_bank_endpoints_need_treasury(company, setup):  # noqa: F811
    seller = api_for(user_with_role("ana", "seller"))
    for url in ("/api/bank/journal/accounts/", "/api/bank/journal/plan/", "/api/bank/journal/onec-rows/", "/api/reports/partners-1c/"):
        assert seller.get(url).status_code == 403
    assert MoneyAccount.objects.filter(kind="bank").exists()


def test_statement_for_the_period_prints_like_the_bank(company, setup):  # noqa: F811
    account, _, _ = setup
    api = api_for(user_with_role("contabil", "accountant"))
    page = api.get(f"/api/bank/journal/print/?account={account.id}&date_from=2026-11-01&date_to=2026-11-30")
    html = page.content.decode("utf-8")
    assert page.status_code == 200 and account.iban in html
    assert "Sold inițial" in html and "1 000,00" in html and "1 495,00" in html and "2 tranzacții" in html
    assert api.get(f"/api/bank/journal/print/?account={account.id}").status_code == 400


def test_cards_use_the_current_bank_and_1c_balances(company, setup):  # noqa: F811
    account, _, _ = setup
    MoneyAccount.objects.filter(pk=account.id).update(bank_balance=Decimal("-73.46"), onec_balance=Decimal("10"))
    [card] = [c for c in bank_hub.account_cards(company) if c["id"] == account.id]
    assert (card["bank"]["balance"], card["onec"]["balance"]) == ("-73.46", "10.00")


def test_other_bank_accounts_stay_in_dm(company, setup):  # noqa: F811
    """Doar contul principal are ceva „pentru 1C”; un alt cont se inregistreaza doar in DM."""
    account, buyer, _ = setup
    other = MoneyAccount.objects.create(company=company, name="alt cont", kind="bank", iban="MD00XX0000000000000000001")
    from bank.models import BankImport

    item = BankImport.objects.create(account=other, filename="alt")
    BankLine.objects.create(bank_import=item, fingerprint="x1", date=DAY, amount=Decimal("7"), purpose="Plata", partner=buyer,
                            number="99", state=BankLine.POSTED)
    cards = {card["name"]: card for card in bank_hub.account_cards(company)}
    assert (cards["alt cont"]["in_1c"], cards["alt cont"]["to1c"], cards["alt cont"]["onec"]) == (False, 0, None)
    assert cards[account.name]["in_1c"] is True
    assert all(row["account"] != other.id for row in bank_hub.plan(company))
