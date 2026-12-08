from datetime import timedelta
from decimal import Decimal

import pytest

from catalog.models import Product
from core.exceptions import BusinessError
from documents.models import Document, DocumentLine, LineSerial
from documents.services import post_document, unpost_document
from printing.services import render_document
from stock.models import Lot, SerialNumber, StockMove
from stock.services import stock_on_hand

from .conftest import D1, D2, D3

pytestmark = pytest.mark.django_db


@pytest.fixture
def parts(db):
    return {
        "cpu": Product.objects.create(code="CPU", name="Procesor i7", tracks_serials=True),
        "ram": Product.objects.create(code="RAM", name="DDR5 16GB"),
        "pc": Product.objects.create(code="PC", name="Workstation Pro", tracks_serials=True, warranty_months=36),
        "work": Product.objects.create(code="ASM", name="Asamblarea computerului", kind="service", warranty_months=None),
    }


@pytest.fixture
def stocked(make_doc, vendor, parts):
    doc = make_doc("receipt", vendor, D1, [(parts["cpu"], "2", "4000"), (parts["ram"], "4", "1000")])
    line = doc.lines.get(product=parts["cpu"])
    LineSerial.objects.create(line=line, number="CPU-1")
    LineSerial.objects.create(line=line, number="CPU-2")
    post_document(doc)
    return doc


def line(doc, product, qty, price="0", role="", serials=()):
    item = DocumentLine.objects.create(document=doc, product=product, qty=Decimal(qty), price=Decimal(price), role=role)
    for number in serials:
        LineSerial.objects.create(line=item, number=number)
    return item


@pytest.fixture
def assemble(company, warehouse, parts):
    def _make(day=D2, labour="300", pc_serial="PC-1", cpu_serial="CPU-1", post=True):
        doc = Document.objects.create(company=company, doc_type="assembly", date=day, warehouse=warehouse)
        line(doc, parts["cpu"], "1", role="consume", serials=[cpu_serial])
        line(doc, parts["ram"], "2", role="consume")
        if labour:
            line(doc, parts["work"], "1", labour, role="consume")
        line(doc, parts["pc"], "1", role="produce", serials=[pc_serial])
        if post:
            post_document(doc)
        return doc

    return _make


def test_assembly_consumes_components_and_creates_the_pc(stocked, assemble, parts, warehouse):
    doc = assemble()
    assert stock_on_hand(parts["cpu"], warehouse) == Decimal("1")
    assert stock_on_hand(parts["ram"], warehouse) == Decimal("2")
    assert stock_on_hand(parts["pc"], warehouse) == Decimal("1")
    lot = Lot.objects.get(product=parts["pc"])
    assert lot.cost == Decimal("6300.00")          # 4000 + 2 x 1000 + 300 manopera
    assert SerialNumber.objects.get(product=parts["pc"]).number == "PC-1"
    assert SerialNumber.objects.get(number="CPU-1").sold_line.document == doc
    doc.refresh_from_db()
    assert doc.total == Decimal("6300.00")


def test_unposting_assembly_restores_components(stocked, assemble, parts, warehouse):
    doc = assemble()
    unpost_document(doc)
    assert stock_on_hand(parts["cpu"], warehouse) == Decimal("2")
    assert stock_on_hand(parts["pc"], warehouse) == Decimal("0")
    assert not SerialNumber.objects.filter(product=parts["pc"]).exists()
    assert SerialNumber.objects.get(number="CPU-1").sold_line is None


def test_selling_the_pc_uses_assembled_cost(stocked, assemble, parts, make_doc, client):
    assemble()
    sale = make_doc("invoice", client, D3, [(parts["pc"], "1", "9000")])
    LineSerial.objects.create(line=sale.lines.get(), number="PC-1")
    post_document(sale)
    assert -sum(m.cost for m in StockMove.objects.filter(document=sale)) == Decimal("6300.00")


def test_older_component_receipt_updates_pc_cost(stocked, assemble, parts, make_doc, vendor):
    assemble()
    earlier = make_doc("receipt", vendor, D1 - timedelta(days=5), [(parts["ram"], "2", "500")])
    post_document(earlier)   # FIFO: asamblarea ia acum RAM-ul mai vechi, la 500
    assert Lot.objects.get(product=parts["pc"]).cost == Decimal("5300.00")


def test_assembly_needs_components_and_a_result(company, warehouse, parts):
    doc = Document.objects.create(company=company, doc_type="assembly", date=D2, warehouse=warehouse)
    line(doc, parts["pc"], "1", role="produce", serials=["PC-9"])
    with pytest.raises(BusinessError, match="component"):
        post_document(doc)


def test_component_shortage_is_refused(stocked, assemble):
    with pytest.raises(BusinessError):
        assemble(cpu_serial="CPU-404")


def test_pc_serial_must_be_new(stocked, assemble):
    assemble()
    with pytest.raises(BusinessError, match="există"):
        assemble(pc_serial="PC-1", cpu_serial="CPU-2")


def test_disassembly_returns_parts_at_split_cost(stocked, assemble, parts, company, warehouse):
    assemble()
    doc = Document.objects.create(company=company, doc_type="disassembly", date=D3, warehouse=warehouse)
    line(doc, parts["pc"], "1", role="consume", serials=["PC-1"])
    line(doc, parts["cpu"], "1", "3", role="produce", serials=["CPU-1B"])
    line(doc, parts["ram"], "2", "1", role="produce")
    post_document(doc)
    assert stock_on_hand(parts["pc"], warehouse) == Decimal("0")
    cpu_lot = Lot.objects.get(document=doc, product=parts["cpu"])
    ram_lot = Lot.objects.get(document=doc, product=parts["ram"])
    assert cpu_lot.cost + ram_lot.cost == Decimal("6300.00")
    assert cpu_lot.cost == Decimal("3780.00")       # pondere 3 x 1 din 3 + 1 x 2 = 5
    assert SerialNumber.objects.filter(product=parts["cpu"], number="CPU-1B").exists()


def test_warranty_certificate_lists_pc_components(stocked, assemble, parts, make_doc, client):
    assemble()
    sale = make_doc("invoice", client, D3, [(parts["pc"], "1", "9000")])
    LineSerial.objects.create(line=sale.lines.get(), number="PC-1")
    post_document(sale)
    html = render_document(sale, form="warranty")
    assert "Workstation Pro" in html and "PC-1" in html
    assert "Procesor i7" in html and "CPU-1" in html and "DDR5 16GB" in html
    assert "Asamblarea computerului" not in html


def test_disassembly_can_give_back_the_original_component_serial(stocked, assemble, parts, company, warehouse):
    assemble()
    doc = Document.objects.create(company=company, doc_type="disassembly", date=D3, warehouse=warehouse)
    line(doc, parts["pc"], "1", role="consume", serials=["PC-1"])
    line(doc, parts["cpu"], "1", "1", role="produce", serials=["CPU-1"])
    line(doc, parts["ram"], "2", "1", role="produce")
    post_document(doc)
    serial = SerialNumber.objects.get(number="CPU-1")
    assert serial.sold_line is None and serial.lot.document == doc


def test_component_serial_cannot_be_reused_in_another_assembly(stocked, assemble, parts, company, warehouse):
    assemble()
    doc = Document.objects.create(company=company, doc_type="assembly", date=D3, warehouse=warehouse)
    line(doc, parts["ram"], "1", role="consume")
    line(doc, parts["cpu"], "1", role="produce", serials=["CPU-1"])
    pc2 = Product.objects.create(code="PC2", name="Alt PC")
    doc.lines.filter(product=parts["cpu"]).update(product=pc2)
    LineSerial.objects.filter(line__document=doc).update(number="CPU-1")
    with pytest.raises(BusinessError):
        post_document(doc)


def test_disassembly_cannot_take_serial_from_another_pc(stocked, assemble, parts, company, warehouse):
    assemble()
    assemble(pc_serial="PC-2", cpu_serial="CPU-2")
    doc = Document.objects.create(company=company, doc_type="disassembly", date=D3, warehouse=warehouse)
    line(doc, parts["pc"], "1", role="consume", serials=["PC-2"])
    line(doc, parts["cpu"], "1", "1", role="produce", serials=["CPU-1"])   # CPU-1 e in PC-1, nu in PC-2
    with pytest.raises(BusinessError, match="există"):
        post_document(doc)
