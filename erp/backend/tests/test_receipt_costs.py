"""Cheltuielile pe intrare (transport, vama), ca „Дополнительные расходы на приобретение” din 1C: suma fara TVA se
imparte pe randurile intrarii dupa valoare, ultimul rand ia restul, si intra in costul loturilor. Fiecare cheltuiala
e o datorie catre transportator sau declarant; in 1C pleaca un document legat de intrare, pe contul 539.3."""
from decimal import Decimal

import pytest

from catalog.models import Product
from core.exceptions import BusinessError
from documents.models import Document, LineSerial
from documents.services import post_document, unpost_document
from efactura.models import IncomingInvoice
from partners.models import Partner
from settlements.services import partner_balance
from stock.models import Lot, SerialNumber, StockMove
from sync1c import direct

from .conftest import D1, D2
from .helpers import api_for, user_with_role
from .test_sync1c_direct import BASE, FakeOneC, linked, run


@pytest.fixture
def carrier(db):
    return Partner.objects.create(name="Transportator SRL")


@pytest.fixture
def broker(db):
    return Partner.objects.create(name="Declarant vamal SRL")


@pytest.fixture
def cpu(db):
    return Product.objects.create(code="C1", name="Procesor")


def receipt_with_costs(make_doc, vendor, lines, costs, day=D1, post=True):
    doc = make_doc("receipt", vendor, day, lines)
    doc.details = {"costs": costs}
    doc.save()
    if post:
        post_document(doc)
    return doc


def lot_value(doc, product):
    """Costul cu TVA al loturilor intrarii pentru un produs."""
    return sum((lot.cost * lot.vat_factor for lot in Lot.objects.filter(document=doc, product=product)), Decimal("0")).quantize(
        Decimal("0.01")
    )


def net_value(doc, product):
    return sum((lot.cost for lot in Lot.objects.filter(document=doc, product=product)), Decimal("0"))


# Impartirea pe randuri si pe loturi


def test_costs_are_spread_by_line_value(make_doc, vendor, carrier, product, cpu):
    doc = receipt_with_costs(
        make_doc, vendor, [(product, 1, "300"), (cpu, 1, "100")],
        [{"kind": "transport", "partner": carrier.id, "amount": "40"}],
    )
    assert net_value(doc, product) == Decimal("330.00")
    assert net_value(doc, cpu) == Decimal("110.00")


def test_last_line_takes_the_rest(make_doc, vendor, carrier, product, cpu):
    third = Product.objects.create(code="C3", name="Placa")
    doc = receipt_with_costs(
        make_doc, vendor, [(product, 1, "100"), (cpu, 1, "100"), (third, 1, "100")],
        [{"kind": "transport", "partner": carrier.id, "amount": "10"}],
    )
    shares = [net_value(doc, item) - Decimal("100") for item in (product, cpu, third)]
    assert shares == [Decimal("3.33"), Decimal("3.33"), Decimal("3.34")]


def test_cost_without_vat_is_added_to_the_cost_with_vat_as_it_is(make_doc, vendor, carrier, product):
    doc = receipt_with_costs(
        make_doc, vendor, [(product, 2, "120", 20)], [{"kind": "customs", "partner": carrier.id, "amount": "30"}],
    )
    assert net_value(doc, product) == Decimal("230.00")
    assert lot_value(doc, product) == Decimal("270.00")


def test_sale_takes_the_cost_with_the_expenses(make_doc, vendor, carrier, client, product, invoice):
    receipt_with_costs(make_doc, vendor, [(product, 2, "100")], [{"kind": "transport", "partner": carrier.id, "amount": "20"}])
    sold = invoice(D2, 1)
    assert -sum(move.cost for move in StockMove.objects.filter(document=sold)) == Decimal("110.00")


def test_each_serial_gets_its_part_of_the_expenses(make_doc, vendor, carrier):
    phone = Product.objects.create(code="T1", name="Telefon", tracks_serials=True)
    doc = make_doc("receipt", vendor, D1, [(phone, 2, "150")])
    line = doc.lines.get()
    LineSerial.objects.create(line=line, number="A1", cost=Decimal("100"))
    LineSerial.objects.create(line=line, number="A2", cost=Decimal("200"))
    doc.details = {"costs": [{"kind": "transport", "partner": carrier.id, "amount": "30"}]}
    doc.save()
    post_document(doc)
    one, two = (SerialNumber.objects.get(number=n).lot for n in ("A1", "A2"))
    assert (one.cost, two.cost) == (Decimal("110.00"), Decimal("220.00"))


def test_several_costs_add_up(make_doc, vendor, carrier, broker, product):
    doc = receipt_with_costs(
        make_doc, vendor, [(product, 1, "1000")],
        [{"kind": "transport", "partner": carrier.id, "amount": "50"}, {"kind": "customs", "partner": broker.id, "amount": "25.50"}],
    )
    assert net_value(doc, product) == Decimal("1075.50")


def test_receipt_total_and_supplier_debt_do_not_change(make_doc, vendor, carrier, product):
    doc = receipt_with_costs(make_doc, vendor, [(product, 1, "100")], [{"kind": "transport", "partner": carrier.id, "amount": "40"}])
    doc.refresh_from_db()
    assert doc.total == Decimal("100.00")
    assert partner_balance(vendor) == Decimal("-100.00")


# Datoria catre transportator


def test_each_cost_is_a_debt_to_its_partner(make_doc, vendor, carrier, broker, product):
    doc = receipt_with_costs(
        make_doc, vendor, [(product, 1, "1000")],
        [{"kind": "transport", "partner": carrier.id, "amount": "50"}, {"kind": "customs", "partner": broker.id, "amount": "25"}],
    )
    assert partner_balance(carrier) == Decimal("-50.00")
    assert partner_balance(broker) == Decimal("-25.00")
    children = Document.objects.filter(source=doc, doc_type="receipt_cost", is_auto=True, status=Document.POSTED)
    assert children.count() == 2


def test_unposting_the_receipt_removes_the_costs(make_doc, vendor, carrier, product):
    doc = receipt_with_costs(make_doc, vendor, [(product, 1, "100")], [{"kind": "transport", "partner": carrier.id, "amount": "40"}])
    unpost_document(doc)
    assert partner_balance(carrier) == Decimal("0")
    assert not Document.objects.filter(source=doc, doc_type="receipt_cost").exists()
    post_document(doc)
    assert net_value(doc, product) == Decimal("140.00")
    assert partner_balance(carrier) == Decimal("-40.00")


def test_cost_needs_a_partner_and_an_amount(make_doc, vendor, product):
    with pytest.raises(BusinessError):
        receipt_with_costs(make_doc, vendor, [(product, 1, "100")], [{"kind": "transport", "amount": "40"}])


def test_negative_cost_is_refused(make_doc, vendor, carrier, product):
    with pytest.raises(BusinessError):
        receipt_with_costs(make_doc, vendor, [(product, 1, "100")], [{"kind": "transport", "partner": carrier.id, "amount": "-1"}])


def test_unknown_kind_is_refused(make_doc, vendor, carrier, product):
    with pytest.raises(BusinessError):
        receipt_with_costs(make_doc, vendor, [(product, 1, "100")], [{"kind": "x", "partner": carrier.id, "amount": "1"}])


def test_costs_come_through_the_api(company, warehouse, vendor, carrier, product):
    api = api_for(user_with_role("sef", "admin"))
    body = {
        "company": company.id, "doc_type": "receipt", "date": "2026-01-10", "partner": vendor.id, "warehouse": warehouse.id,
        "details": {"costs": [{"kind": "transport", "partner": carrier.id, "amount": "12.5", "note": "DHL"}]},
        "lines": [{"product": product.id, "qty": "1", "price": "100", "vat_rate": "0"}],
    }
    response = api.post("/api/documents/", body, format="json")
    assert response.status_code == 201, response.content
    assert response.json()["details"]["costs"] == [{"kind": "transport", "partner": carrier.id, "amount": "12.50", "note": "DHL"}]


def test_operator_cannot_unpost_the_cost_document_alone(make_doc, vendor, carrier, product):
    doc = receipt_with_costs(make_doc, vendor, [(product, 1, "100")], [{"kind": "transport", "partner": carrier.id, "amount": "40"}])
    child = Document.objects.get(source=doc, doc_type="receipt_cost")
    with pytest.raises(BusinessError):
        unpost_document(child)


# 1C


class CostsOneC(FakeOneC):
    def __init__(self):
        super().__init__()
        self.costs = []

    def post_receipt_costs(self, data):
        self.costs.append(data)
        return f"DR{len(self.costs)}"


@pytest.fixture
def onec_ready(settings, company, warehouse, product, vendor, carrier, broker):
    settings.ONEC_BASE_PATH = BASE
    settings.ONEC_REVENUE_ACCOUNT = "611.2"
    settings.ONEC_COST_ACCOUNT = "711.2"
    settings.ONEC_GOODS_ACCOUNT = "217.1"
    linked(company, "product", product, "PRO.9")
    linked(company, "warehouse", warehouse, "S9")
    for partner, code in ((vendor, "V9"), (carrier, "T9"), (broker, "B9")):
        partner.fiscal_code = f"10036000000{partner.id:02d}"
        partner.save()
        linked(company, "partner", partner, code)
    return company


def from_efactura(doc, company):
    IncomingInvoice.objects.create(
        company=company, seria="EBB", number="7", supplier_idno=doc.partner.fiscal_code,
        total=doc.total, vat_total=Decimal("0"), xml="<x/>", receipt=doc,
    )


def test_costs_go_to_1c_after_the_receipt(onec_ready, make_doc, vendor, carrier, broker, product):
    doc = receipt_with_costs(
        make_doc, vendor, [(product, 1, "1000", 20)],
        [{"kind": "transport", "partner": carrier.id, "amount": "50"}, {"kind": "customs", "partner": broker.id, "amount": "25"}],
        day=D2,
    )
    from_efactura(doc, onec_ready)
    onec = CostsOneC()
    run(onec_ready, onec, "push")
    assert len(onec.documents) == 1
    sent = onec.costs[0]
    assert (sent["date"], sent["seria"], sent["number"], sent["account"]) == (D2, "EBB", "7", "539.3")
    assert sent["lines"] == [
        {"name": "Transport", "partner_code": "T9", "amount": Decimal("50.00")},
        {"name": "Vamă", "partner_code": "B9", "amount": Decimal("25.00")},
    ]


def test_receipt_without_costs_sends_no_cost_document(onec_ready, make_doc, vendor, product):
    doc = make_doc("receipt", vendor, D2, [(product, 1, "1000", 20)])
    post_document(doc)
    from_efactura(doc, onec_ready)
    onec = CostsOneC()
    run(onec_ready, onec, "push")
    assert onec.costs == []


def test_cost_partner_missing_in_1c_stops_the_cost_document(onec_ready, make_doc, vendor, product):
    stranger = Partner.objects.create(name="Necunoscut")
    doc = receipt_with_costs(make_doc, vendor, [(product, 1, "1000", 20)], [{"kind": "transport", "partner": stranger.id, "amount": "5"}], day=D2)
    from_efactura(doc, onec_ready)
    onec = CostsOneC()
    onec.save_partner = lambda code, data: (_ for _ in ()).throw(RuntimeError("Refuzat"))
    run(onec_ready, onec, "push")
    assert onec.costs == []
    item = direct.ExchangeItem.objects.get(kind="document", object_id=doc.id)
    assert "1C" in item.message or "Necunoscut" in item.message


def test_cost_account_comes_from_the_server_setting(onec_ready, settings, make_doc, vendor, carrier, product):
    settings.ONEC_RECEIPT_COST_ACCOUNT = "539.9"
    doc = receipt_with_costs(make_doc, vendor, [(product, 1, "1000", 20)], [{"kind": "other", "partner": carrier.id, "amount": "5", "note": "Comision"}], day=D2)
    from_efactura(doc, onec_ready)
    onec = CostsOneC()
    run(onec_ready, onec, "push")
    assert onec.costs[0]["account"] == "539.9"
    assert onec.costs[0]["lines"][0]["name"] == "Comision"
