"""Contractul pe document: se alege dupa partener; pe „Numerar” documentul nu pleaca in 1C."""
from datetime import date
from decimal import Decimal

import pytest

from core.exceptions import BusinessError
from documents.services import derive_document, post_document
from partners.models import Contract
from sync1c.models import ExchangeItem
from sync1c.services import collect

from .helpers import api_for, user_with_role

DAY = date(2026, 3, 5)


@pytest.fixture
def contracts(vendor):
    bank = Contract.objects.create(partner=vendor, kind=Contract.BANK, name="Principal", is_main=True)
    cash = Contract.objects.create(partner=vendor, kind=Contract.CASH, name="Numerar")
    return bank, cash


def test_without_a_choice_the_main_contract_is_used(make_doc, vendor, product, contracts):
    doc = make_doc("receipt", vendor, DAY, [(product, 1, 100)])
    post_document(doc)
    doc.refresh_from_db()
    assert doc.contract == contracts[0]


def test_two_contracts_alike_and_no_main_means_the_user_must_choose(make_doc, vendor, product, contracts):
    Contract.objects.filter(partner=vendor).update(is_main=False)
    Contract.objects.create(partner=vendor, kind="bank", name="Al doilea de banca")
    doc = make_doc("receipt", vendor, DAY, [(product, 1, 100)])
    with pytest.raises(BusinessError, match="Alege contractul"):
        post_document(doc)


def test_without_a_main_contract_the_bank_one_is_taken(make_doc, vendor, product, contracts):
    bank, _cash = contracts
    Contract.objects.filter(partner=vendor).update(is_main=False)
    doc = make_doc("receipt", vendor, DAY, [(product, 1, 100)])
    post_document(doc)
    doc.refresh_from_db()
    assert doc.contract == bank


def test_closed_or_foreign_contract_is_refused(make_doc, vendor, client, product, contracts):
    bank, cash = contracts
    cash.closed = True
    cash.save()
    doc = make_doc("receipt", vendor, DAY, [(product, 1, 100)])
    doc.contract = cash
    doc.save()
    with pytest.raises(BusinessError, match="închis"):
        post_document(doc)
    other = make_doc("invoice", client, DAY, [(product, 1, 100)])
    other.contract = bank
    other.save()
    with pytest.raises(BusinessError, match="nu este al acestui partener"):
        post_document(other)


def test_partners_without_contracts_work_as_before(make_doc, client, product, receipt):
    receipt(DAY, 5, 50)
    doc = make_doc("invoice", client, DAY, [(product, 1, 100)])
    post_document(doc)
    doc.refresh_from_db()
    assert doc.contract is None


def test_cash_contract_documents_do_not_go_to_1c(company, make_doc, vendor, product, contracts):
    bank, cash = contracts
    on_bank = make_doc("receipt", vendor, DAY, [(product, 1, 100)])
    on_bank.contract = bank
    on_bank.save()
    on_cash = make_doc("receipt", vendor, DAY, [(product, 2, 100)])
    on_cash.contract = cash
    on_cash.save()
    post_document(on_bank)
    post_document(on_cash)
    collect(company)
    queued = set(ExchangeItem.objects.filter(kind="document").values_list("object_id", flat=True))
    assert on_bank.id in queued and on_cash.id not in queued


def test_derived_document_keeps_the_contract(make_doc, vendor, product, contracts):
    cash = contracts[1]
    doc = make_doc("receipt", vendor, DAY, [(product, 3, 100)])
    doc.contract = cash
    doc.save()
    post_document(doc)
    returned = derive_document(doc, "vendor_return")
    assert returned.contract == cash


def test_api_shows_the_contract_and_clears_it_when_the_partner_changes(company, warehouse, vendor, client, contracts):
    api = api_for(user_with_role("contabil", "accountant"))
    body = {"company": company.id, "doc_type": "receipt", "date": "2026-03-05", "partner": vendor.id,
            "warehouse": warehouse.id, "contract": contracts[1].id, "lines": []}
    created = api.post("/api/documents/", body, format="json")
    assert created.status_code == 201, created.data
    assert (created.data["contract_name"], created.data["contract_kind"]) == ("Numerar", "cash")
    changed = api.patch(f"/api/documents/{created.data['id']}/", {"partner": client.id}, format="json")
    assert changed.status_code == 200 and changed.data["contract"] is None
    wrong = api.patch(f"/api/documents/{created.data['id']}/", {"contract": contracts[0].id}, format="json")
    assert wrong.status_code == 400


def test_reconciliation_keeps_contracts_apart(vendor, contracts, make_doc, product):
    """O linie din blocul de numerar nu se leaga de un document de pe contractul de banca."""
    from documents.models import Document
    from reconcile.models import Line, Reconciliation, Section
    from reconcile.services import match
    from settlements.models import PartnerMove

    bank, cash = contracts
    doc = Document.objects.create(company=make_doc("receipt", vendor, DAY).company, doc_type="receipt", date=DAY,
                                  partner=vendor, contract=bank, total=Decimal("350"), status=Document.POSTED)
    PartnerMove.objects.create(partner=vendor, document=doc, date=DAY, amount=Decimal("-350"))
    rec = Reconciliation.objects.create(partner=vendor, date_from=DAY, date_to=DAY)
    section = Section.objects.create(reconciliation=rec, name="Залог USD", contract=cash)
    line = Line.objects.create(section=section, date=DAY, kind="invoice", lei=Decimal("350"), amount=Decimal("20"))
    match(rec)
    line.refresh_from_db()
    assert line.document is None and line.state == Line.AGENT_ONLY
    doc.contract = cash
    doc.save()
    match(rec)
    line.refresh_from_db()
    assert line.document == doc


def test_an_agent_with_only_cash_contracts_still_uses_the_main_one(make_doc, vendor, product):
    main = Contract.objects.create(partner=vendor, kind=Contract.CASH, name="Cash lei", is_main=True)
    Contract.objects.create(partner=vendor, kind=Contract.CASH, name="Cash USD", currency="USD")
    doc = make_doc("receipt", vendor, DAY, [(product, 1, 100)])
    post_document(doc)
    doc.refresh_from_db()
    assert doc.contract == main
