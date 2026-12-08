from decimal import Decimal

import pytest

from catalog.models import Product
from core.exceptions import BusinessError
from documents.models import LineSerial
from documents.services import post_document, unpost_document
from stock.models import SerialNumber, StockMove

from .conftest import D1, D2, D3


@pytest.fixture
def laptop(db):
    return Product.objects.create(code="L1", name="Laptop", tracks_serials=True)


@pytest.fixture
def serial_receipt(make_doc, vendor, laptop):
    def _make(day, price, *numbers, qty=None, post=True):
        doc = make_doc("receipt", vendor, day, [(laptop, qty or len(numbers), price)])
        add_serials(doc, *numbers)
        if post:
            post_document(doc)
        return doc

    return _make


@pytest.fixture
def serial_invoice(make_doc, client, laptop):
    def _make(day, *numbers, qty=None, post=True):
        doc = make_doc("invoice", client, day, [(laptop, qty or len(numbers), "500")])
        add_serials(doc, *numbers)
        if post:
            post_document(doc)
        return doc

    return _make


def add_serials(doc, *numbers):
    line = doc.lines.first()
    for number in numbers:
        LineSerial.objects.create(line=line, number=number)


def cost_of(doc):
    return -sum(m.cost for m in StockMove.objects.filter(document=doc))


def test_receipt_creates_serial_numbers(serial_receipt):
    serial_receipt(D1, "100", "A1", "A2")
    assert SerialNumber.objects.count() == 2


def test_serial_count_must_match_quantity(serial_receipt):
    with pytest.raises(BusinessError):
        serial_receipt(D1, "100", "A1", qty=2)


def test_duplicate_serial_in_document_is_refused(serial_receipt):
    with pytest.raises(BusinessError):
        serial_receipt(D1, "100", "A1", "A1")


def test_serial_already_received_is_refused(serial_receipt):
    serial_receipt(D1, "100", "A1")
    with pytest.raises(BusinessError):
        serial_receipt(D2, "100", "A1")


def test_sale_uses_cost_of_the_serial_lot_not_oldest_lot(serial_receipt, serial_invoice):
    serial_receipt(D1, "100", "A1")
    serial_receipt(D2, "300", "B1")
    assert cost_of(serial_invoice(D3, "B1")) == Decimal("300.00")


def test_sold_serial_cannot_be_sold_again(serial_receipt, serial_invoice):
    serial_receipt(D1, "100", "A1", "A2")
    serial_invoice(D2, "A1")
    with pytest.raises(BusinessError):
        serial_invoice(D3, "A1")


def test_unknown_serial_is_refused(serial_receipt, serial_invoice):
    serial_receipt(D1, "100", "A1")
    with pytest.raises(BusinessError):
        serial_invoice(D2, "NU-EXISTA")


def test_serial_from_later_lot_is_refused(serial_receipt, serial_invoice):
    serial_receipt(D2, "100", "A1")
    with pytest.raises(BusinessError):
        serial_invoice(D1, "A1")


def test_unposted_invoice_frees_serial(serial_receipt, serial_invoice):
    serial_receipt(D1, "100", "A1")
    sale = serial_invoice(D2, "A1")
    unpost_document(sale)
    assert SerialNumber.objects.get(number="A1").sold_line is None
    assert cost_of(serial_invoice(D3, "A1")) == Decimal("100.00")


def test_receipt_with_sold_serial_cannot_be_unposted(serial_receipt, serial_invoice):
    doc = serial_receipt(D1, "100", "A1")
    serial_invoice(D2, "A1")
    with pytest.raises(BusinessError):
        unpost_document(doc)
    assert SerialNumber.objects.filter(number="A1").exists()


def test_backdated_receipt_keeps_serial_sale_on_its_lot(serial_receipt, serial_invoice):
    serial_receipt(D2, "300", "B1")
    sale = serial_invoice(D3, "B1")
    serial_receipt(D1, "100", "A1")
    assert cost_of(sale) == Decimal("300.00")
    assert SerialNumber.objects.get(number="B1").sold_line is not None


def test_serial_check_finds_serials_already_known_and_the_usual_shape(company, warehouse, make_doc, vendor, product):
    from documents.models import LineSerial
    from documents.services import post_document

    from .helpers import api_for, user_with_role

    product.tracks_serials = True
    product.save()
    posted = make_doc("receipt", vendor, D1, [(product, "2", "10")])
    LineSerial.objects.bulk_create(LineSerial(line=posted.lines.get(), number=n) for n in ("SN1001", "SN1002"))
    post_document(posted)
    draft = make_doc("receipt", vendor, D2, [(product, "1", "10")])
    LineSerial.objects.create(line=draft.lines.get(), number="SN2001")

    api = api_for(user_with_role("ana", "admin"))
    result = api.post("/api/serials/check/", {"product": product.id, "numbers": ["sn1001", "SN2001", "SN9999"]}, format="json").data
    assert [(row["number"], row["same_product"], row["receipt"]) for row in result["existing"]] == [("SN1001", True, posted.number)]
    assert [(row["number"], row["document"]) for row in result["pending"]] == [("SN2001", draft.id)]
    assert result["shapes"] == [{"shape": "AA9999", "count": 2}]
    # Ciorna insasi nu se raporteaza pe ea.
    own = api.post("/api/serials/check/", {"product": product.id, "numbers": ["SN2001"], "document": draft.id}, format="json").data
    assert own["pending"] == []
