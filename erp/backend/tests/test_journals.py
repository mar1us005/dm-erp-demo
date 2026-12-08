"""Filtrele jurnalelor: jurnalul general pe domenii si jurnalul pe clienti pe tipuri de document."""
from decimal import Decimal

from cash.models import MoneyAccount
from documents.models import Document

from .conftest import D1, D2
from .helpers import api_for, user_with_role


def numbers(api, **params):
    return sorted(row["number"] for row in api.get("/api/documents/", params).data)


def make(company, doc_type, number, **fields):
    return Document.objects.create(company=company, doc_type=doc_type, number=number, date=D1, total=Decimal("10"), **fields)


def test_filters_for_both_journals(company, warehouse, client, vendor):
    from catalog.models import Warehouse

    bank = MoneyAccount.objects.create(company=company, name="MAIB", kind="bank")
    cash = MoneyAccount.objects.get(company=company, name="Casa")
    shop = Warehouse.objects.create(company=company, name="Magazin")
    make(company, "invoice", "F1", partner=client, warehouse=warehouse, note="laptopuri pentru birou")
    make(company, "receipt", "R1", partner=vendor, warehouse=warehouse)
    make(company, "transfer", "T1", warehouse=warehouse, to_warehouse=shop)
    make(company, "cash_in", "C1", partner=client, money_account=cash)
    make(company, "cash_in", "B1", partner=client, money_account=bank)
    api = api_for(user_with_role("contabil", "accountant"))
    assert numbers(api, doc_types="invoice,receipt") == ["F1", "R1"]
    assert numbers(api, warehouse=shop.id) == ["T1"]  # si depozitul de destinatie
    assert numbers(api, doc_type="cash_in", money_kind="bank") == ["B1"]
    assert numbers(api, doc_type="cash_in", money_kind="cash") == ["C1"]
    assert numbers(api, with_partner=1) == ["B1", "C1", "F1", "R1"]
    assert numbers(api, q="birou") == ["F1"]
    assert numbers(api, q="furnizor") == ["R1"]  # si dupa numele partenerului
    row = api.get("/api/documents/", {"doc_type": "cash_in", "money_kind": "bank"}).data[0]
    assert row["money_account_kind"] == "bank" and "created_at" in row


def test_contract_filter(company, vendor):
    from partners.models import Contract

    bank = Contract.objects.create(partner=vendor, kind="bank", name="Principal", is_main=True)
    cash = Contract.objects.create(partner=vendor, kind="cash", name="Numerar")
    make(company, "receipt", "R1", partner=vendor, contract=bank)
    make(company, "receipt", "R2", partner=vendor, contract=cash)
    Document.objects.filter(number="R2").update(date=D2)
    api = api_for(user_with_role("contabil", "accountant"))
    assert numbers(api, contract=cash.id) == ["R2"]
