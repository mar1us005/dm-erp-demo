"""Trecerea bancii pe DM: ziua de trecere, soldurile initiale ale conturilor si ale partenerilor, zilele dinainte inchise."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from bank import cutover
from bank import hub as bank_hub
from bank.models import BankDay, BankImport, BankLine, OneCBankRow
from bank.statements import post_line
from cash.models import MoneyAccount
from cash.services import account_balance
from core.exceptions import BusinessError
from documents.models import Document
from documents.services import post_document
from partners.models import Contract
from settlements.services import partner_balance
from sync1c import bank as onec_bank
from sync1c.models import ExchangeItem, OneCPartnerBalance

from .helpers import api_for, user_with_role

DAY = date(2026, 11, 1)  # ziua de trecere
BEFORE = DAY - timedelta(days=1)


@pytest.fixture
def account(company):
    return MoneyAccount.objects.create(
        company=company, name="maib lei", kind="bank", currencies=["MDL"], iban="MD00TEST", bank_ref="1", onec_code="1",
        onec_account="242.1", onec_balance=Decimal("1300.00"), onec_balance_at=timezone.now(), allow_negative=True,
    )


@pytest.fixture
def days(account):
    """In 1C: 31.10 se inchide cu 1000; pe 02.11 intra 300, deci soldul de acum e 1300. Banca spune la fel."""
    BankDay.objects.create(account=account, date=BEFORE, opening=Decimal("900"), closing=Decimal("1000"), onec_doc="V1", onec_in=Decimal("100"),
                           onec_out=Decimal("0"), onec_closing=Decimal("1000"))
    BankDay.objects.create(account=account, date=date(2026, 11, 2), opening=Decimal("1000"), closing=Decimal("1300"), onec_doc="V2",
                           onec_in=Decimal("300"), onec_out=Decimal("0"), onec_closing=Decimal("1300"))


def line(account, day, amount, partner=None, state=BankLine.READY, number="1"):
    bank_import = BankImport.objects.create(account=account, filename="test")
    return BankLine.objects.create(bank_import=bank_import, date=day, amount=Decimal(amount), partner=partner, state=state, number=number,
                                   fingerprint=f"{account.pk}-{day}-{amount}-{number}", corr_account="221.1")


def test_opening_document_puts_money_in_an_account(company, account):
    doc = Document.objects.create(company=company, doc_type="opening", date=BEFORE, money_account=account, total=Decimal("1000"))
    post_document(doc)
    assert account_balance(account) == Decimal("1000.00") and doc.number.startswith("SLD")


def test_opening_document_can_be_a_debt_to_a_vendor(company, vendor):
    doc = Document.objects.create(company=company, doc_type="opening", date=BEFORE, partner=vendor, total=Decimal("-250"))
    post_document(doc)
    assert partner_balance(vendor) == Decimal("-250.00")


def test_opening_document_needs_exactly_one_side_and_a_sum(company, account, vendor):
    for fields in ({"total": Decimal("5")}, {"money_account": account, "partner": vendor, "total": Decimal("5")}, {"partner": vendor, "total": Decimal("0")}):
        with pytest.raises(BusinessError):
            post_document(Document.objects.create(company=company, doc_type="opening", date=BEFORE, **fields))


def test_preview_shows_1c_bank_and_dm_balances_at_the_cutover_day(company, account, days):
    [row] = cutover.preview(company, DAY)["accounts"]
    assert (row["onec"], row["bank"], row["dm"], row["opening"], row["differs"]) == ("1000.00", "1000.00", "0.00", "1000.00", False)


def test_preview_flags_an_account_where_1c_and_the_bank_disagree(company, account, days):
    BankDay.objects.filter(date=BEFORE).update(closing=Decimal("990"))
    BankDay.objects.filter(date=date(2026, 11, 2)).update(opening=Decimal("990"))
    [row] = cutover.preview(company, DAY)["accounts"]
    assert row["differs"] and row["bank"] == "990.00"
    assert cutover.preview(company, DAY, source="bank")["accounts"][0]["opening"] == "990.00"


def test_apply_sets_the_day_and_makes_draft_openings_for_accounts_and_partners(company, account, days, client, vendor):
    Contract.objects.create(partner=client, kind="bank", name="Contract", is_main=True)
    for partner, code, receivable, payable in ((client, "C1", "700", "0"), (vendor, "V1", "0", "450")):
        ExchangeItem.objects.create(company=company, kind="partner", object_id=partner.pk, code_1c=code)
        OneCPartnerBalance.objects.create(code=code, receivable=Decimal(receivable), payable=Decimal(payable), read_at=timezone.now())
    result = cutover.apply(company, DAY)
    assert result == {"accounts": 1, "partners": 2} and cutover.cutover_day(company) == DAY
    drafts = Document.objects.filter(doc_type="opening")
    assert drafts.count() == 3 and all(doc.status == "draft" and doc.date == BEFORE for doc in drafts)
    assert drafts.get(partner=client).contract.name == "Contract"
    assert cutover.post_drafts(company) == {"posted": 3, "errors": []}
    assert account_balance(account) == Decimal("1000.00")
    assert partner_balance(client) == Decimal("700.00") and partner_balance(vendor) == Decimal("-450.00")
    assert all(row["difference"] == "0.00" for row in bank_hub.partner_balances(company)["rows"])


def test_apply_twice_replaces_drafts_and_keeps_posted_openings(company, account, days):
    cutover.apply(company, DAY)
    cutover.apply(company, DAY)
    assert Document.objects.filter(doc_type="opening").count() == 1
    cutover.post_drafts(company)
    assert cutover.apply(company, DAY) == {"accounts": 0, "partners": 0}
    assert cutover.preview(company, DAY)["accounts"][0]["done"]


def test_days_before_the_cutover_are_closed(company, account, days, client):
    old, new = line(account, BEFORE, "100", client, number="1"), line(account, date(2026, 11, 2), "300", client, number="2")
    OneCBankRow.objects.create(account=account, date=BEFORE, amount=Decimal("5"))
    OneCBankRow.objects.create(account=account, date=date(2026, 11, 2), amount=Decimal("7"))
    cutover.apply(company, DAY)
    assert [row["date"] for row in bank_hub.plan(company)] == ["2026-11-02"]
    assert onec_bank.pending_days(company) == [(account.pk, date(2026, 11, 2))]
    assert [row["amount"] for row in bank_hub.onec_rows(company)] == ["7.00"]
    with pytest.raises(BusinessError, match="trecerii"):
        post_line(old)
    assert post_line(new) is not None


def test_cutover_api_is_for_treasury_and_shows_the_preview(company, account, days):
    url = f"/api/bank/cutover/?company={company.pk}"
    assert api_for(user_with_role("vanzator", "seller")).get(f"{url}&day=2026-11-01").status_code == 403
    api = api_for(user_with_role("ana", "accountant"))
    preview = api.get(f"{url}&day=2026-11-01").data
    assert preview["day"] is None and preview["accounts"][0]["opening"] == "1000.00"
    made = api.post("/api/bank/cutover/", {"company": company.pk, "day": "2026-11-01"}, format="json").data
    assert made["created"] == {"accounts": 1, "partners": 0} and made["drafts"] == 1
    assert api.get(url).data["day"] == date(2026, 11, 1)
    assert api.post("/api/bank/cutover/post/", {"company": company.pk}, format="json").data["posted"] == 1


def test_apply_takes_back_what_dm_posted_from_the_bank_before_the_day(company, account, days, client):
    """Inaintea trecerii banca a fost in 1C. Ce a inregistrat DM din extrase inainte de zi se scoate, ca soldul initial sa fie exact cel din 1C."""
    old = line(account, BEFORE, "100", client, number="1")
    doc = post_line(old)
    assert account_balance(account) == Decimal("100.00")
    [row] = cutover.preview(company, DAY)["accounts"]
    assert (row["dm"], row["opening"]) == ("0.00", "1000.00")  # ce se va scoate nu mai conteaza ca „deja in DM”
    cutover.apply(company, DAY)
    assert not Document.objects.filter(pk=doc.pk).exists() and account_balance(account) == Decimal("0.00")
    old.refresh_from_db()
    assert old.document is None and old.state == BankLine.READY
    assert Document.objects.get(doc_type="opening", money_account=account).total == Decimal("1000.00")
    cutover.post_drafts(company)
    assert account_balance(account) == Decimal("1000.00")


def test_fresh_apply_throws_away_openings_already_posted(company, account, days):
    """„Sterge toate soldurile”: si cele inregistrate se scot si se iau din nou din 1C."""
    cutover.apply(company, DAY)
    cutover.post_drafts(company)
    MoneyAccount.objects.filter(pk=account.pk).update(onec_balance=Decimal("1500.00"))
    assert cutover.apply(company, DAY) == {"accounts": 0, "partners": 0}
    assert cutover.apply(company, DAY, fresh=True) == {"accounts": 1, "partners": 0}
    [doc] = Document.objects.filter(doc_type="opening")
    assert doc.status == "draft" and doc.total == Decimal("1200.00") and account_balance(account) == Decimal("0.00")


def test_account_card_shows_the_dm_balance_next_to_bank_and_1c(company, account, days):
    cutover.apply(company, DAY)
    cutover.post_drafts(company)
    [card] = [c for c in bank_hub.account_cards(company) if c["id"] == account.pk]
    assert card["dm"] == "1000.00"
