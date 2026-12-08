from datetime import date
from decimal import Decimal

import pytest

from core.exceptions import BusinessError
from core.models import AuditEntry
from documents.services import mark_paid, post_document, protect_document, unpost_document
from settlements.services import partner_balance

from .conftest import D1, D2


def test_numbers_are_sequential_per_type(receipt):
    assert receipt(D1, "1", "1").number == "REC-000001"
    assert receipt(D1, "1", "1").number == "REC-000002"


def test_posted_document_cannot_be_posted_twice(receipt):
    doc = receipt(D1, "1", "10")
    with pytest.raises(BusinessError):
        post_document(doc)


def test_document_without_lines_is_refused(make_doc, vendor):
    doc = make_doc("receipt", vendor, D1)
    with pytest.raises(BusinessError):
        post_document(doc)


def test_closed_period_refuses_posting(company, make_doc, vendor, product):
    company.locked_until = D1
    company.save()
    doc = make_doc("receipt", vendor, D1, [(product, "1", "1")])
    with pytest.raises(BusinessError):
        post_document(doc)


def test_price_includes_vat_like_in_tn(make_doc, vendor, product):
    """Pretul de pe rand este cu TVA inclus: totalul e cantitate x pret, iar TVA se scoate din el."""
    doc = make_doc("receipt", vendor, D1, [(product, "3", "12.12", "20")])
    post_document(doc)
    doc.refresh_from_db()
    line = doc.lines.get()
    assert doc.total == Decimal("36.36")
    assert doc.vat_total == Decimal("6.06")
    assert (line.amount, line.vat_amount, line.net_price) == (Decimal("30.30"), Decimal("6.06"), Decimal("10.1000"))


def test_line_discount_lowers_the_total_before_vat(make_doc, vendor, product):
    doc = make_doc("receipt", vendor, D1, [(product, "1", "1200", "20")])
    doc.lines.update(discount=Decimal("10"))
    post_document(doc)
    doc.refresh_from_db()
    assert (doc.total, doc.vat_total) == (Decimal("1080.00"), Decimal("180.00"))


def test_discount_over_100_is_refused(make_doc, vendor, product):
    doc = make_doc("receipt", vendor, D1, [(product, "1", "10")])
    doc.lines.update(discount=Decimal("120"))
    with pytest.raises(BusinessError):
        post_document(doc)


def test_posting_writes_audit_entry(receipt):
    doc = receipt(D1, "1", "1")
    assert AuditEntry.objects.filter(document=doc, action="post").exists()


def test_blocked_client_cannot_be_invoiced(receipt, invoice, client):
    receipt(D1, "1", "10")
    client.blocked = True
    client.save()
    with pytest.raises(BusinessError):
        invoice(D2, "1")


def test_credit_limit_refuses_invoice(receipt, invoice, client):
    receipt(D1, "2", "10")
    client.credit_limit = Decimal("150")
    client.save()
    invoice(D2, "1", "100")
    with pytest.raises(BusinessError):
        invoice(D2, "1", "100")


def test_mark_paid_creates_auto_cash_document_and_clears_balance(receipt, invoice, client):
    receipt(D1, "1", "10")
    sale = invoice(D2, "1", "100")
    assert partner_balance(client) == Decimal("100.00")
    cash = mark_paid(sale)
    assert cash.doc_type == "cash_in"
    assert cash.is_auto and cash.source == sale
    assert partner_balance(client) == Decimal("0.00")


def test_paid_invoice_cannot_be_unposted(receipt, invoice):
    receipt(D1, "1", "10")
    sale = invoice(D2, "1")
    mark_paid(sale)
    with pytest.raises(BusinessError):
        unpost_document(sale)


def test_auto_document_cannot_be_unposted_manually(receipt, invoice):
    receipt(D1, "1", "10")
    cash = mark_paid(invoice(D2, "1"))
    with pytest.raises(BusinessError):
        unpost_document(cash)


def test_protected_document_cannot_be_unposted(receipt):
    doc = receipt(D1, "1", "10")
    protect_document(doc)
    with pytest.raises(BusinessError):
        unpost_document(doc)


def test_vendor_receipt_creates_debt(receipt, vendor):
    receipt(date(2026, 1, 1), "2", "10")
    assert partner_balance(vendor) == Decimal("-20.00")


def test_copy_makes_a_draft_with_the_same_partner_and_lines(receipt, invoice, client, product):
    from documents.services import copy_document

    receipt(D1, 5, "50")
    original = invoice(D2, 2, "100")
    copy = copy_document(original)
    assert copy.pk != original.pk and copy.status == "draft" and copy.number == "" and copy.source is None
    assert copy.partner == client and copy.warehouse == original.warehouse and copy.date == date.today()
    assert [(line.product, line.qty, line.price) for line in copy.lines.all()] == [(product, Decimal("2"), Decimal("100"))]
    assert copy.total == original.total and not copy.paid


def test_copy_refuses_automatic_and_derived_only_documents(receipt, invoice, make_doc, client):
    from documents.services import copy_document

    receipt(D1, 5, "50")
    paid = invoice(D2, 1, "100")
    mark_paid(paid)
    auto = paid.derived.get(is_auto=True)
    with pytest.raises(BusinessError):
        copy_document(auto)
    with pytest.raises(BusinessError):
        copy_document(make_doc("client_return", client, D2))


def test_copy_through_the_api(receipt, invoice):
    from .helpers import api_for, user_with_role

    receipt(D1, 5, "50")
    original = invoice(D2, 1, "100")
    response = api_for(user_with_role("ana", "accountant")).post(f"/api/documents/{original.pk}/copy/")
    assert response.status_code == 201 and response.data["status"] == "draft" and response.data["id"] != original.pk
