from decimal import Decimal

import pytest

from cash.models import Category, MoneyAccount
from cash.services import account_balance, account_statement
from core.exceptions import BusinessError
from core.models import Company
from documents.models import Document
from documents.services import (
    derive_document,
    mark_paid,
    post_document,
    unmark_paid,
    unpost_document,
)
from settlements.services import partner_balance, partner_statement

from .conftest import D1, D2, D3


@pytest.fixture
def till(company):
    return MoneyAccount.objects.get(company=company, is_default=True)


@pytest.fixture
def bank(company):
    return MoneyAccount.objects.create(company=company, name="Banca", kind="bank", allow_negative=True)


@pytest.fixture
def rent(db):
    return Category.objects.create(name="Chirie", kind="expense")


@pytest.fixture
def money_doc(company):
    def _make(doc_type, day, total, account, partner=None, to_account=None, category=None, post=True):
        doc = Document.objects.create(
            company=company,
            doc_type=doc_type,
            date=day,
            total=Decimal(total),
            partner=partner,
            money_account=account,
            to_money_account=to_account,
            category=category,
        )
        if post:
            post_document(doc)
        return doc

    return _make


def test_cash_in_increases_account_and_reduces_partner_balance(money_doc, till, client):
    money_doc("cash_in", D1, "100", till, partner=client)
    assert account_balance(till) == Decimal("100.00")
    assert partner_balance(client) == Decimal("-100.00")


def test_money_document_needs_account(money_doc, client):
    with pytest.raises(BusinessError):
        money_doc("cash_in", D1, "100", None, partner=client)


def test_money_document_needs_partner_or_category(money_doc, till):
    with pytest.raises(BusinessError):
        money_doc("cash_in", D1, "100", till)


def test_account_must_belong_to_document_company(money_doc):
    other = Company.objects.create(name="Alta")
    account = MoneyAccount.objects.create(company=other, name="Casa alta")
    with pytest.raises(BusinessError):
        money_doc("cash_in", D1, "100", account, category=Category.objects.create(name="Altele", kind="income"))


def test_payment_clears_vendor_debt(receipt, money_doc, bank, vendor):
    receipt(D1, "2", "10")
    money_doc("cash_out", D2, "20", bank, partner=vendor)
    assert partner_balance(vendor) == Decimal("0.00")
    assert account_balance(bank) == Decimal("-20.00")


def test_refund_clears_client_credit(money_doc, till, client):
    money_doc("cash_in", D1, "100", till, partner=client)
    money_doc("cash_out", D2, "100", till, partner=client)
    assert partner_balance(client) == Decimal("0.00")
    assert account_balance(till) == Decimal("0.00")


def test_expense_has_no_partner_move(money_doc, bank, rent):
    money_doc("cash_out", D1, "50", bank, category=rent)
    assert account_balance(bank) == Decimal("-50.00")


def test_cash_cannot_go_negative(money_doc, till, vendor):
    doc = money_doc("cash_out", D1, "10", till, partner=vendor, post=False)
    with pytest.raises(BusinessError):
        post_document(doc)
    doc.refresh_from_db()
    assert doc.status == "draft"
    assert account_balance(till) == Decimal("0.00")


def test_payment_before_money_arrived_is_refused(money_doc, till, client, vendor):
    money_doc("cash_in", D3, "100", till, partner=client)
    with pytest.raises(BusinessError):
        money_doc("cash_out", D2, "50", till, partner=vendor)


def test_unposting_cash_in_already_spent_is_refused(money_doc, till, client, vendor):
    income = money_doc("cash_in", D1, "100", till, partner=client)
    money_doc("cash_out", D2, "100", till, partner=vendor)
    with pytest.raises(BusinessError):
        unpost_document(income)


def test_unposting_payment_restores_balances(money_doc, bank, vendor):
    doc = money_doc("cash_out", D1, "20", bank, partner=vendor)
    unpost_document(doc)
    assert account_balance(bank) == Decimal("0.00")
    assert partner_balance(vendor) == Decimal("0.00")


def test_money_move_changes_both_accounts(money_doc, till, bank, client):
    money_doc("cash_in", D1, "100", till, partner=client)
    money_doc("money_move", D2, "60", till, to_account=bank)
    assert account_balance(till) == Decimal("40.00")
    assert account_balance(bank) == Decimal("60.00")


def test_money_move_to_same_account_is_refused(money_doc, till):
    with pytest.raises(BusinessError):
        money_doc("money_move", D1, "10", till, to_account=till)


def test_money_move_needs_enough_cash(money_doc, till, bank):
    with pytest.raises(BusinessError):
        money_doc("money_move", D1, "10", till, to_account=bank)


# Plata facturii


def test_mark_paid_uses_default_account(receipt, invoice, till):
    receipt(D1, "1", "10")
    mark_paid(invoice(D2, "1", "100"))
    assert account_balance(till) == Decimal("100.00")


def test_mark_paid_without_default_account_is_refused(receipt, invoice, till):
    till.is_default = False
    till.save()
    receipt(D1, "1", "10")
    with pytest.raises(BusinessError):
        mark_paid(invoice(D2, "1"))


def test_split_payment_goes_to_two_accounts(receipt, invoice, till, bank, client):
    receipt(D1, "1", "10")
    sale = invoice(D2, "1", "100")
    mark_paid(sale, parts=[(till, Decimal("30")), (bank, Decimal("70"))])
    assert account_balance(till) == Decimal("30.00")
    assert account_balance(bank) == Decimal("70.00")
    assert partner_balance(client) == Decimal("0.00")


def test_split_payment_must_equal_invoice_total(receipt, invoice, till, bank):
    receipt(D1, "1", "10")
    sale = invoice(D2, "1", "100")
    with pytest.raises(BusinessError):
        mark_paid(sale, parts=[(till, Decimal("30")), (bank, Decimal("60"))])
    sale.refresh_from_db()
    assert sale.paid is False


def test_unmark_paid_removes_payment(receipt, invoice, till, client):
    receipt(D1, "1", "10")
    sale = invoice(D2, "1", "100")
    mark_paid(sale)
    unmark_paid(sale)
    assert sale.paid is False
    assert account_balance(till) == Decimal("0.00")
    assert partner_balance(client) == Decimal("100.00")
    assert not Document.objects.filter(source=sale).exists()
    assert unpost_document(sale).status == "draft"


def test_unmark_paid_refused_when_money_was_spent(receipt, invoice, money_doc, till, vendor):
    receipt(D1, "1", "10")
    sale = invoice(D2, "1", "100")
    mark_paid(sale)
    money_doc("cash_out", D3, "100", till, partner=vendor)
    with pytest.raises(BusinessError):
        unmark_paid(sale)
    sale.refresh_from_db()
    assert sale.paid is True


# Ordin de plata


def test_payment_order_moves_no_money(money_doc, bank, vendor):
    money_doc("payment_order", D1, "50", bank, partner=vendor)
    assert account_balance(bank) == Decimal("0.00")
    assert partner_balance(vendor) == Decimal("0.00")


def test_payment_order_needs_bank_account(money_doc, till, vendor):
    with pytest.raises(BusinessError):
        money_doc("payment_order", D1, "50", till, partner=vendor)


def test_payment_from_order_copies_remaining_sum(money_doc, bank, vendor):
    order = money_doc("payment_order", D1, "50", bank, partner=vendor)
    first = derive_document(order, "cash_out")
    assert first.total == Decimal("50.00")
    assert first.money_account == bank
    Document.objects.filter(pk=first.pk).update(total=Decimal("20"))
    first.refresh_from_db()
    post_document(first)
    assert derive_document(order, "cash_out").total == Decimal("30.00")


def test_paid_order_cannot_be_derived_again(money_doc, bank, vendor):
    order = money_doc("payment_order", D1, "50", bank, partner=vendor)
    post_document(derive_document(order, "cash_out"))
    with pytest.raises(BusinessError):
        derive_document(order, "cash_out")


# Fise


def test_partner_statement_has_opening_rows_and_closing(receipt, invoice, money_doc, till, client):
    receipt(D1, "5", "10")
    invoice(D1, "1", "100")
    invoice(D2, "1", "50")
    money_doc("cash_in", D3, "30", till, partner=client)
    data = partner_statement(client, D2, D3)
    assert data["opening"] == Decimal("100.00")
    assert data["closing"] == Decimal("120.00")
    assert [(row["debit"], row["credit"], row["balance"]) for row in data["rows"]] == [
        (Decimal("50.00"), Decimal("0"), Decimal("150.00")),
        (Decimal("0"), Decimal("30.00"), Decimal("120.00")),
    ]


def test_account_statement_has_opening_rows_and_closing(money_doc, till, client, vendor):
    money_doc("cash_in", D1, "100", till, partner=client)
    money_doc("cash_out", D2, "30", till, partner=vendor)
    data = account_statement(till, D2, D3)
    assert data["opening"] == Decimal("100.00")
    assert data["closing"] == Decimal("70.00")
    assert data["rows"][0]["partner"] == vendor.name


# Mesaj clar la anulare


def test_document_with_derived_documents_gives_clear_message(receipt, invoice):
    receipt(D1, "1", "10")
    sale = invoice(D2, "1")
    post_document(derive_document(sale, "client_return"))
    with pytest.raises(BusinessError, match="documente create din el"):
        unpost_document(sale)
