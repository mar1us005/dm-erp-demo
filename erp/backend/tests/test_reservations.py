from decimal import Decimal

import pytest

from core.exceptions import BusinessError
from documents.models import Document
from documents.services import derive_document, post_document, unpost_document
from reservations.services import reserved_qty

from .conftest import D1, D2, D3


@pytest.fixture
def reserve(make_doc, client, product):
    def _reserve(day, qty, due=None):
        doc = make_doc("reservation", client, day, [(product, qty, "100")])
        doc.due_date = due
        doc.save()
        post_document(doc)
        return doc

    return _reserve


def test_reserved_stock_cannot_be_sold_without_reservation(receipt, reserve, invoice):
    receipt(D1, "2", "10")
    reserve(D1, "2")
    with pytest.raises(BusinessError, match="rezervat"):
        invoice(D2, "1")


def test_free_stock_can_still_be_sold(receipt, reserve, invoice):
    receipt(D1, "3", "10")
    reserve(D1, "2")
    assert invoice(D2, "1").status == "posted"


def test_reservation_cannot_exceed_stock(receipt, reserve):
    receipt(D1, "1", "10")
    with pytest.raises(BusinessError):
        reserve(D1, "2")


def test_second_reservation_counts_first_one(receipt, reserve):
    receipt(D1, "3", "10")
    reserve(D1, "2")
    with pytest.raises(BusinessError):
        reserve(D1, "2")


def test_invoice_from_reservation_sells_reserved_stock(receipt, reserve, product, warehouse):
    receipt(D1, "2", "10")
    reservation = reserve(D1, "2")
    sale = derive_document(reservation, "invoice")
    post_document(sale)
    assert sale.status == "posted"
    assert sale.source == reservation
    assert reserved_qty(product, warehouse, D2) == Decimal("0")


def test_partial_invoice_leaves_rest_reserved(receipt, reserve, product, warehouse):
    receipt(D1, "3", "10")
    reservation = reserve(D1, "3")
    sale = derive_document(reservation, "invoice")
    line = sale.lines.first()
    line.qty = Decimal("1")
    line.save()
    post_document(sale)
    assert reserved_qty(product, warehouse, D2) == Decimal("2")


def test_derived_invoice_copies_only_remaining_quantity(receipt, reserve):
    receipt(D1, "3", "10")
    reservation = reserve(D1, "3")
    first = derive_document(reservation, "invoice")
    line = first.lines.first()
    line.qty = Decimal("1")
    line.save()
    post_document(first)
    second = derive_document(reservation, "invoice")
    assert second.lines.first().qty == Decimal("2")


def test_fully_used_reservation_cannot_be_derived(receipt, reserve):
    receipt(D1, "1", "10")
    reservation = reserve(D1, "1")
    post_document(derive_document(reservation, "invoice"))
    with pytest.raises(BusinessError):
        derive_document(reservation, "invoice")


def test_expired_reservation_does_not_block_sale(receipt, reserve, invoice):
    receipt(D1, "1", "10")
    reserve(D1, "1", due=D2)
    assert invoice(D3, "1").status == "posted"


def test_unposting_reservation_frees_stock(receipt, reserve, invoice):
    receipt(D1, "1", "10")
    reservation = reserve(D1, "1")
    unpost_document(reservation)
    assert invoice(D2, "1").status == "posted"


def test_used_reservation_cannot_be_unposted(receipt, reserve):
    receipt(D1, "1", "10")
    reservation = reserve(D1, "1")
    post_document(derive_document(reservation, "invoice"))
    with pytest.raises(BusinessError):
        unpost_document(reservation)


def test_unposting_invoice_restores_reservation(receipt, reserve, product, warehouse):
    receipt(D1, "1", "10")
    reservation = reserve(D1, "1")
    sale = post_document(derive_document(reservation, "invoice"))
    unpost_document(sale)
    assert reserved_qty(product, warehouse, D2) == Decimal("1")


def test_invoice_source_must_be_posted(receipt, make_doc, client, product):
    receipt(D1, "1", "10")
    draft = make_doc("reservation", client, D1, [(product, "1", "100")])
    with pytest.raises(BusinessError):
        derive_document(draft, "invoice")


def test_invoice_must_keep_reservation_client(receipt, reserve, vendor):
    receipt(D1, "1", "10")
    sale = derive_document(reserve(D1, "1"), "invoice")
    Document.objects.filter(pk=sale.pk).update(partner=vendor)
    sale.refresh_from_db()
    with pytest.raises(BusinessError):
        post_document(sale)
