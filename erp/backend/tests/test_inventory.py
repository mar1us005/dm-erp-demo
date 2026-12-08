from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from cash.models import Category
from catalog.models import Product
from core.exceptions import BusinessError
from documents.models import Document, DocumentLine, LineSerial
from documents.services import post_document, unpost_document
from inventory.services import fill_from_stock
from printing.services import render_document
from stock.models import SerialNumber, StockMove
from stock.services import stock_on_hand

from .conftest import D1, D2, D3
from .helpers import session_key, user_with_role


@pytest.fixture
def loss(db):
    return Category.objects.create(name="Lipsuri", kind="expense")


@pytest.fixture
def count(company, warehouse, loss):
    def _count(day, rows, post=True, category=loss):
        doc = Document.objects.create(company=company, doc_type="inventory", date=day, warehouse=warehouse, category=category)
        for product, qty, *price in rows:
            DocumentLine.objects.create(document=doc, product=product, qty=Decimal(qty), price=Decimal(price[0] if price else 0))
        if post:
            post_document(doc)
        return doc

    return _count


@pytest.fixture
def laptop(db):
    return Product.objects.create(code="L1", name="Laptop", tracks_serials=True)


def serials_on(doc, *numbers):
    line = doc.lines.first()
    for number in numbers:
        LineSerial.objects.create(line=line, number=number)


def receive_serials(make_doc, vendor, laptop, day, *numbers):
    doc = make_doc("receipt", vendor, day, [(laptop, len(numbers), "100")])
    serials_on(doc, *numbers)
    return post_document(doc)


def test_shortage_reduces_stock_at_fifo_cost(receipt, count, product, warehouse):
    receipt(D1, "2", "10")
    receipt(D2, "2", "20")
    doc = count(D3, [(product, "1")])
    assert stock_on_hand(product, warehouse) == Decimal("1")
    assert doc.total == Decimal("-40.00")


def test_surplus_uses_last_purchase_cost(receipt, count, product, warehouse):
    receipt(D1, "1", "10")
    receipt(D2, "1", "30")
    doc = count(D3, [(product, "3")])
    assert stock_on_hand(product, warehouse) == Decimal("3")
    assert doc.total == Decimal("30.00")


def test_surplus_can_have_explicit_cost(receipt, count, product):
    receipt(D1, "1", "10")
    assert count(D2, [(product, "2", "15")]).total == Decimal("15.00")


def test_surplus_without_cost_history_is_refused(count, product):
    with pytest.raises(BusinessError, match="costul"):
        count(D1, [(product, "1")])


def test_matching_count_creates_no_moves(receipt, count, product):
    receipt(D1, "2", "10")
    doc = count(D2, [(product, "2")])
    assert not StockMove.objects.filter(document=doc).exists()
    assert doc.total == Decimal("0.00")


def test_zero_count_writes_off_all_stock(receipt, count, product, warehouse):
    receipt(D1, "2", "10")
    count(D2, [(product, "0")])
    assert stock_on_hand(product, warehouse) == Decimal("0")


def test_book_quantity_is_saved_on_line(receipt, count, product):
    receipt(D1, "5", "10")
    doc = count(D2, [(product, "3")])
    assert doc.lines.first().book_qty == Decimal("5")


def test_inventory_needs_expense_category(receipt, count, product):
    receipt(D1, "1", "10")
    with pytest.raises(BusinessError, match="articol"):
        count(D2, [(product, "1")], category=None)


def test_same_product_twice_is_refused(receipt, count, product):
    receipt(D1, "2", "10")
    with pytest.raises(BusinessError, match="de două ori"):
        count(D2, [(product, "1"), (product, "1")])


def test_unpost_restores_stock(receipt, count, product, warehouse):
    receipt(D1, "2", "10")
    doc = count(D2, [(product, "1")])
    unpost_document(doc)
    assert stock_on_hand(product, warehouse) == Decimal("2")


def test_surplus_can_be_sold_at_its_cost(receipt, count, invoice, product):
    receipt(D1, "1", "10")
    count(D2, [(product, "2")])
    sale = invoice(D3, "2")
    assert -sum(m.cost for m in StockMove.objects.filter(document=sale)) == Decimal("20.00")


def test_unpost_with_sold_surplus_is_refused(receipt, count, invoice, product):
    receipt(D1, "1", "10")
    doc = count(D2, [(product, "2")])
    invoice(D3, "2")
    with pytest.raises(BusinessError):
        unpost_document(doc)


def test_backdated_receipt_recalculates_difference(receipt, count, product, warehouse):
    receipt(D1, "2", "10")
    doc = count(D3, [(product, "3")])
    assert doc.total == Decimal("10.00")
    receipt(D2, "1", "20")
    doc.refresh_from_db()
    assert doc.total == Decimal("0.00")
    assert doc.lines.first().book_qty == Decimal("3")
    assert stock_on_hand(product, warehouse) == Decimal("3")


def test_fill_prefills_counted_quantity_from_stock(receipt, count, product):
    receipt(D1, "4", "10")
    doc = count(D2, [], post=False)
    fill_from_stock(doc)
    line = doc.lines.get()
    assert (line.product, line.qty, line.book_qty) == (product, Decimal("4"), Decimal("4"))


def test_blind_fill_leaves_counted_quantity_empty(receipt, count):
    receipt(D1, "4", "10")
    doc = count(D2, [], post=False)
    fill_from_stock(doc, blind=True)
    assert doc.lines.get().qty == Decimal("0")


def test_fill_uses_stock_at_document_date(receipt, count, product):
    receipt(D3, "4", "10")
    doc = count(D2, [], post=False)
    fill_from_stock(doc)
    assert not doc.lines.exists()


def test_posted_inventory_cannot_be_filled(receipt, count, product):
    receipt(D1, "1", "10")
    with pytest.raises(BusinessError):
        fill_from_stock(count(D2, [(product, "1")]))


def test_fill_lists_serials(make_doc, vendor, laptop, count):
    receive_serials(make_doc, vendor, laptop, D1, "A1", "A2")
    doc = count(D2, [], post=False)
    fill_from_stock(doc)
    assert doc.lines.get().serial_numbers == ["A1", "A2"]


# Serii


def test_missing_serial_is_written_off(make_doc, vendor, laptop, count, warehouse):
    receive_serials(make_doc, vendor, laptop, D1, "A1", "A2")
    doc = count(D2, [(laptop, "1")], post=False)
    serials_on(doc, "A1")
    post_document(doc)
    assert SerialNumber.objects.get(number="A2").sold_line is not None
    assert SerialNumber.objects.get(number="A1").sold_line is None
    assert stock_on_hand(laptop, warehouse) == Decimal("1")


def test_new_serial_is_added_as_surplus(make_doc, vendor, laptop, count, warehouse):
    receive_serials(make_doc, vendor, laptop, D1, "A1")
    doc = count(D2, [(laptop, "2")], post=False)
    serials_on(doc, "A1", "B9")
    post_document(doc)
    serial = SerialNumber.objects.get(number="B9")
    assert serial.lot.warehouse == warehouse
    assert stock_on_hand(laptop, warehouse) == Decimal("2")


def test_sold_serial_counted_as_surplus_is_refused(make_doc, vendor, client, laptop, count):
    receive_serials(make_doc, vendor, laptop, D1, "A1", "A2")
    sale = make_doc("invoice", client, D2, [(laptop, "1", "500")])
    serials_on(sale, "A1")
    post_document(sale)
    doc = count(D3, [(laptop, "2")], post=False)
    serials_on(doc, "A1", "A2")
    with pytest.raises(BusinessError, match="A1"):
        post_document(doc)


def test_serial_count_must_match_quantity(make_doc, vendor, laptop, count):
    receive_serials(make_doc, vendor, laptop, D1, "A1")
    doc = count(D2, [(laptop, "2")], post=False)
    serials_on(doc, "A1")
    with pytest.raises(BusinessError):
        post_document(doc)


def test_unpost_restores_written_off_serial(make_doc, vendor, laptop, count):
    receive_serials(make_doc, vendor, laptop, D1, "A1")
    doc = count(D2, [(laptop, "0")])
    unpost_document(doc)
    assert SerialNumber.objects.get(number="A1").sold_line is None


# Print si API


def test_print_shows_book_counted_and_difference(receipt, count, product):
    receipt(D1, "5", "10")
    html = render_document(count(D2, [(product, "3")]), "ro")
    for text in ["Inventariere", "Scriptic", "Faptic", "Diferență", "-20,00", "Comisia", "Lipsuri"]:
        assert text in html


@pytest.fixture
def api(db):
    user = user_with_role("operator", "accountant")
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {session_key(user)}")
    return client


def test_fill_through_api(api, receipt, count, product):
    receipt(D1, "4", "10")
    doc = count(D2, [], post=False)
    response = api.post(f"/api/documents/{doc.id}/fill-inventory/", {"blind": True}, format="json")
    assert response.status_code == 200
    assert response.data["lines"][0]["book_qty"] == "4.000"
    assert response.data["lines"][0]["qty"] == "0.000"


def test_written_off_serial_has_clear_status(api, make_doc, vendor, laptop, count):
    receive_serials(make_doc, vendor, laptop, D1, "A1")
    count(D2, [(laptop, "0")])
    assert api.get("/api/serials/?q=A1").data[0]["status"] == "Casat"
