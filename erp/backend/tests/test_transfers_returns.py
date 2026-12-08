from decimal import Decimal

import pytest

from catalog.models import Product, Warehouse
from core.exceptions import BusinessError
from documents.models import Document, LineSerial
from documents.services import derive_document, mark_paid, post_document, unpost_document
from settlements.services import partner_balance
from stock.models import SerialNumber, StockMove
from stock.services import stock_on_hand

from .conftest import D1, D2, D3


@pytest.fixture
def store(company):
    return Warehouse.objects.create(company=company, name="Magazin")


@pytest.fixture
def laptop(db):
    return Product.objects.create(code="L1", name="Laptop", tracks_serials=True)


@pytest.fixture
def transfer(make_doc, product, store):
    def _transfer(day, qty, item=None, target=None, post=True, numbers=()):
        doc = make_doc("transfer", None, day, [(item or product, qty, "0")])
        doc.to_warehouse = target or store
        doc.save()
        add_serials(doc, *numbers)
        if post:
            post_document(doc)
        return doc

    return _transfer


def add_serials(doc, *numbers):
    line = doc.lines.first()
    for number in numbers:
        LineSerial.objects.create(line=line, number=number)


def out_cost(doc):
    return -sum(m.cost for m in StockMove.objects.filter(document=doc, qty__lt=0))


def sale_from(make_doc, client, item, day, qty, warehouse, numbers=()):
    doc = make_doc("invoice", client, day, [(item, qty, "100")])
    doc.warehouse = warehouse
    doc.save()
    add_serials(doc, *numbers)
    post_document(doc)
    return doc


def received_serials(make_doc, vendor, laptop, day, price, *numbers):
    doc = make_doc("receipt", vendor, day, [(laptop, len(numbers), price)])
    add_serials(doc, *numbers)
    return post_document(doc)


# Transfer


def test_transfer_moves_quantity_and_value(receipt, transfer, product, warehouse, store):
    receipt(D1, "3", "10")
    doc = transfer(D2, "2")
    assert stock_on_hand(product, warehouse) == Decimal("1")
    assert stock_on_hand(product, store) == Decimal("2")
    assert out_cost(doc) == Decimal("20.00")
    assert doc.total == Decimal("0.00")


def test_transfer_keeps_fifo_age_in_destination(receipt, transfer, make_doc, client, product, store, vendor):
    receipt(D1, "1", "10")
    newer = make_doc("receipt", vendor, D2, [(product, "1", "20")])
    newer.warehouse = store
    newer.save()
    post_document(newer)
    transfer(D3, "1")
    assert out_cost(sale_from(make_doc, client, product, D3, "1", store)) == Decimal("10.00")


def test_transfer_without_stock_is_refused(transfer):
    with pytest.raises(BusinessError):
        transfer(D1, "1")


def test_transfer_to_same_warehouse_is_refused(receipt, transfer, warehouse):
    receipt(D1, "1", "10")
    with pytest.raises(BusinessError):
        transfer(D2, "1", target=warehouse)


def test_transfer_needs_destination(receipt, make_doc, product):
    receipt(D1, "1", "10")
    doc = make_doc("transfer", None, D2, [(product, "1", "0")])
    with pytest.raises(BusinessError):
        post_document(doc)


def test_reserved_stock_cannot_be_transferred(receipt, transfer, make_doc, client, product):
    receipt(D1, "1", "10")
    post_document(make_doc("reservation", client, D1, [(product, "1", "100")]))
    with pytest.raises(BusinessError, match="rezervat"):
        transfer(D2, "1")


def test_unposting_transfer_restores_stock(receipt, transfer, product, warehouse, store):
    receipt(D1, "1", "10")
    doc = transfer(D2, "1")
    unpost_document(doc)
    assert stock_on_hand(product, warehouse) == Decimal("1")
    assert stock_on_hand(product, store) == Decimal("0")


def test_unposting_transfer_after_sale_in_destination_is_refused(
    receipt, transfer, make_doc, client, product, store
):
    receipt(D1, "1", "10")
    doc = transfer(D2, "1")
    sale_from(make_doc, client, product, D3, "1", store)
    with pytest.raises(BusinessError):
        unpost_document(doc)
    doc.refresh_from_db()
    assert doc.status == "posted"


def test_backdated_receipt_recosts_through_transfer_and_sale(
    receipt, transfer, make_doc, client, product, store
):
    receipt(D2, "1", "20")
    transfer(D3, "1")
    sale = sale_from(make_doc, client, product, D3, "1", store)
    assert out_cost(sale) == Decimal("20.00")
    receipt(D1, "1", "10")
    assert out_cost(sale) == Decimal("10.00")


def test_same_day_documents_replay_in_posting_order(receipt, transfer, make_doc, client, product, store):
    receipt(D1, "1", "10")
    draft_sale = make_doc("invoice", client, D2, [(product, "1", "100")])
    draft_sale.warehouse = store
    draft_sale.save()
    transfer(D2, "1")
    post_document(draft_sale)
    assert draft_sale.status == "posted"


def test_serial_moves_with_transfer(make_doc, vendor, client, laptop, store, warehouse, transfer):
    received_serials(make_doc, vendor, laptop, D1, "100", "A1", "A2")
    transfer(D2, "1", item=laptop, numbers=["A1"])
    assert SerialNumber.objects.get(number="A1").lot.warehouse == store
    with pytest.raises(BusinessError):
        sale_from(make_doc, client, laptop, D3, "1", warehouse, numbers=["A1"])
    assert out_cost(sale_from(make_doc, client, laptop, D3, "1", store, numbers=["A1"])) == Decimal("100.00")


# Retur de la client


def test_client_return_restores_stock_at_sale_cost(receipt, invoice, product, warehouse, client):
    receipt(D1, "1", "10")
    receipt(D1, "1", "30")
    sale = invoice(D2, "2", "100")
    assert out_cost(sale) == Decimal("40.00")
    back = derive_document(sale, "client_return")
    line = back.lines.first()
    line.qty = Decimal("1")
    line.save()
    post_document(back)
    assert stock_on_hand(product, warehouse) == Decimal("1")
    assert sum(m.cost for m in StockMove.objects.filter(document=back)) == Decimal("10.00")
    assert partner_balance(client) == Decimal("100.00")


def test_client_return_needs_invoice(receipt, make_doc, client, product):
    doc = make_doc("client_return", client, D2, [(product, "1", "100")])
    with pytest.raises(BusinessError):
        post_document(doc)


def test_client_cannot_return_more_than_bought(receipt, invoice):
    receipt(D1, "1", "10")
    back = derive_document(invoice(D2, "1"), "client_return")
    line = back.lines.first()
    line.qty = Decimal("2")
    line.save()
    with pytest.raises(BusinessError):
        post_document(back)


def test_second_return_gets_only_remaining_quantity(receipt, invoice):
    receipt(D1, "3", "10")
    sale = invoice(D2, "3")
    first = derive_document(sale, "client_return")
    line = first.lines.first()
    line.qty = Decimal("1")
    line.save()
    post_document(first)
    assert derive_document(sale, "client_return").lines.first().qty == Decimal("2")


def test_fully_returned_invoice_cannot_be_derived(receipt, invoice):
    receipt(D1, "1", "10")
    sale = invoice(D2, "1")
    post_document(derive_document(sale, "client_return"))
    with pytest.raises(BusinessError):
        derive_document(sale, "client_return")


def test_return_cannot_be_dated_before_invoice(receipt, invoice):
    receipt(D1, "1", "10")
    back = derive_document(invoice(D2, "1"), "client_return")
    Document.objects.filter(pk=back.pk).update(date=D1)
    back.refresh_from_db()
    with pytest.raises(BusinessError):
        post_document(back)


def test_invoice_with_return_cannot_be_unposted(receipt, invoice):
    receipt(D1, "1", "10")
    sale = invoice(D2, "1")
    post_document(derive_document(sale, "client_return"))
    with pytest.raises(BusinessError):
        unpost_document(sale)


def test_returned_serial_can_be_sold_again(make_doc, vendor, client, laptop, warehouse):
    received_serials(make_doc, vendor, laptop, D1, "100", "A1")
    sale = sale_from(make_doc, client, laptop, D2, "1", warehouse, numbers=["A1"])
    back = derive_document(sale, "client_return")
    Document.objects.filter(pk=back.pk).update(date=D2)
    add_serials(back, "A1")
    post_document(back)
    assert SerialNumber.objects.get(number="A1").sold_line is None
    assert out_cost(sale_from(make_doc, client, laptop, D3, "1", warehouse, numbers=["A1"])) == Decimal("100.00")


def test_serial_cannot_be_resold_before_its_return_date(make_doc, vendor, client, laptop, warehouse):
    received_serials(make_doc, vendor, laptop, D1, "100", "A1")
    sale = sale_from(make_doc, client, laptop, D1, "1", warehouse, numbers=["A1"])
    back = derive_document(sale, "client_return")
    Document.objects.filter(pk=back.pk).update(date=D3)
    add_serials(back, "A1")
    post_document(back)
    with pytest.raises(BusinessError):
        sale_from(make_doc, client, laptop, D2, "1", warehouse, numbers=["A1"])


def test_serial_not_on_invoice_cannot_be_returned(make_doc, vendor, client, laptop, warehouse):
    received_serials(make_doc, vendor, laptop, D1, "100", "A1", "A2")
    sale = sale_from(make_doc, client, laptop, D2, "1", warehouse, numbers=["A1"])
    back = derive_document(sale, "client_return")
    add_serials(back, "A2")
    with pytest.raises(BusinessError):
        post_document(back)


def test_paid_invoice_can_be_returned_and_client_gets_credit(receipt, invoice, client):
    receipt(D1, "1", "10")
    sale = invoice(D2, "1", "100")
    mark_paid(sale)
    post_document(derive_document(sale, "client_return"))
    assert partner_balance(client) == Decimal("-100.00")


# Retur la furnizor


def test_vendor_return_takes_goods_from_that_receipt(receipt, product, warehouse, vendor):
    receipt(D1, "1", "10")
    second = receipt(D2, "1", "30")
    back = derive_document(second, "vendor_return")
    post_document(back)
    assert out_cost(back) == Decimal("30.00")
    assert stock_on_hand(product, warehouse) == Decimal("1")
    assert partner_balance(vendor) == Decimal("-10.00")


def test_vendor_return_needs_receipt(receipt, make_doc, vendor, product):
    receipt(D1, "1", "10")
    with pytest.raises(BusinessError):
        post_document(make_doc("vendor_return", vendor, D2, [(product, "1", "10")]))


def test_sold_goods_cannot_be_returned_to_vendor(receipt, invoice):
    doc = receipt(D1, "1", "10")
    back = derive_document(doc, "vendor_return")
    invoice(D2, "1")
    with pytest.raises(BusinessError):
        post_document(back)


def test_second_vendor_return_gets_only_remaining_quantity(receipt):
    doc = receipt(D1, "3", "10")
    first = derive_document(doc, "vendor_return")
    line = first.lines.first()
    line.qty = Decimal("1")
    line.save()
    post_document(first)
    assert derive_document(doc, "vendor_return").lines.first().qty == Decimal("2")


def test_vendor_return_follows_goods_moved_to_other_warehouse(receipt, transfer, store):
    doc = receipt(D1, "1", "10")
    transfer(D2, "1")
    back = derive_document(doc, "vendor_return")
    back.warehouse = store
    back.save()
    post_document(back)
    assert out_cost(back) == Decimal("10.00")


def test_receipt_with_vendor_return_cannot_be_unposted(receipt):
    doc = receipt(D1, "1", "10")
    post_document(derive_document(doc, "vendor_return"))
    with pytest.raises(BusinessError):
        unpost_document(doc)
