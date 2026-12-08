from decimal import Decimal

import pytest

from core.exceptions import BusinessError
from documents.services import post_document, unpost_document
from stock.models import StockMove
from stock.services import stock_on_hand

from .conftest import D1, D2, D3


def issued_cost(doc):
    return -sum(m.cost for m in StockMove.objects.filter(document=doc))


def test_issue_consumes_oldest_lot_first(receipt, invoice):
    receipt(D1, "2", "10")
    receipt(D2, "2", "20")
    sale = invoice(D3, "3")
    assert issued_cost(sale) == Decimal("40.00")


def test_cost_is_proportional_and_last_unit_takes_rounding_rest(receipt, invoice):
    receipt(D1, "3", "3.3333")  # 10.00 pe lot
    costs = [issued_cost(invoice(D2, "1")) for _ in range(3)]
    assert costs == [Decimal("3.33"), Decimal("3.33"), Decimal("3.34")]


def test_insufficient_stock_leaves_document_draft_without_moves(receipt, invoice):
    receipt(D1, "1", "10")
    sale = invoice(D2, "2", post=False)
    with pytest.raises(BusinessError):
        post_document(sale)
    sale.refresh_from_db()
    assert sale.status == "draft"
    assert not StockMove.objects.filter(document=sale).exists()


def test_issue_cannot_use_lot_dated_after_document(receipt, invoice):
    receipt(D2, "5", "10")
    with pytest.raises(BusinessError):
        invoice(D1, "1")


def test_backdated_invoice_reallocates_later_invoice(receipt, invoice):
    receipt(D1, "1", "10")
    receipt(D1, "1", "20")
    later = invoice(D3, "1")
    assert issued_cost(later) == Decimal("10.00")
    earlier = invoice(D2, "1")
    assert issued_cost(earlier) == Decimal("10.00")
    assert issued_cost(later) == Decimal("20.00")


def test_backdated_receipt_changes_later_cost(receipt, invoice):
    receipt(D2, "1", "20")
    sale = invoice(D3, "1")
    assert issued_cost(sale) == Decimal("20.00")
    receipt(D1, "1", "10")
    assert issued_cost(sale) == Decimal("10.00")


def test_unpost_receipt_with_consumed_stock_is_refused(receipt, invoice):
    doc = receipt(D1, "1", "10")
    invoice(D2, "1")
    with pytest.raises(BusinessError):
        unpost_document(doc)
    doc.refresh_from_db()
    assert doc.status == "posted"


def test_unpost_invoice_restores_stock(receipt, invoice, product, warehouse):
    receipt(D1, "2", "10")
    sale = invoice(D2, "2")
    assert stock_on_hand(product, warehouse) == Decimal("0")
    unpost_document(sale)
    assert stock_on_hand(product, warehouse) == Decimal("2")


def test_backdated_invoice_cannot_make_later_stock_negative(receipt, invoice):
    receipt(D1, "1", "10")
    invoice(D3, "1")
    with pytest.raises(BusinessError):
        invoice(D2, "1")
