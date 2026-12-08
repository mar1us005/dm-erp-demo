"""Costul pe fiecare serie, ca in TN: la intrare fiecare serie poate avea costul ei (TN: un rand de intrare pe bucata),
iar „Reevaluarea costului” muta seriile alese intr-un lot nou, cu alt cost (TN: „Переоценка себестоимости товара”)."""
from decimal import Decimal

import pytest

from catalog.models import Product
from core.exceptions import BusinessError
from documents.models import Document, DocumentLine, LineSerial
from documents.services import post_document, unpost_document
from insights import serials as register
from insights.profit import line_margins
from stock.models import Lot, SerialNumber, StockMove
from sync1c.models import ExchangeItem

from .conftest import D1, D2, D3
from .helpers import api_for, user_with_role


@pytest.fixture
def phone(db):
    return Product.objects.create(code="T1", name="Telefon second-hand", tracks_serials=True)


def costed_receipt(make_doc, vendor, product, day, pieces, price="0", post=True):
    """pieces = [(serie, cost cu TVA sau None)]."""
    doc = make_doc("receipt", vendor, day, [(product, len(pieces), price)])
    line = doc.lines.get()
    for number, cost in pieces:
        LineSerial.objects.create(line=line, number=number, cost=None if cost is None else Decimal(cost))
    if post:
        post_document(doc)
    return doc


def sale(make_doc, client, product, day, *numbers, price="5000"):
    doc = make_doc("invoice", client, day, [(product, len(numbers), price)])
    line = doc.lines.get()
    for number in numbers:
        LineSerial.objects.create(line=line, number=number)
    post_document(doc)
    return doc


def revaluation(make_doc, product, day, pieces, qty=None, price="0", post=True):
    doc = make_doc("revaluation", None, day, [(product, qty or len(pieces), price)])
    line = doc.lines.get()
    for number, cost in pieces:
        LineSerial.objects.create(line=line, number=number, cost=None if cost is None else Decimal(cost))
    if post:
        post_document(doc)
    return doc


def sold_cost(doc):
    return -sum(move.cost for move in StockMove.objects.filter(document=doc))


def unit_cost(number):
    serial = SerialNumber.objects.select_related("lot").get(number=number)
    return (serial.lot.cost * serial.lot.vat_factor / serial.lot.qty).quantize(Decimal("0.01"))


# Intrarea


def test_each_serial_keeps_its_own_cost(make_doc, vendor, client, phone):
    doc = costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "1500"), ("A3", "2500")], price="1666.6667")
    assert doc.total == Decimal("5000.00")
    assert unit_cost("A1") == Decimal("1000.00")
    assert unit_cost("A3") == Decimal("2500.00")
    assert sold_cost(sale(make_doc, client, phone, D2, "A3")) == Decimal("2500.00")
    assert sold_cost(sale(make_doc, client, phone, D3, "A1")) == Decimal("1000.00")


def test_receipt_lots_add_up_to_the_line_amount(make_doc, vendor, phone):
    """Ce pleaca in 1C si e-Factura e randul; loturile il impart fara diferente de rotunjire."""
    doc = costed_receipt(make_doc, vendor, phone, D1, [("A1", "100"), ("A2", "100"), ("A3", "101")], price="100.3333")
    line = doc.lines.get()
    assert sum(lot.cost for lot in Lot.objects.filter(document=doc)) == line.amount
    assert sum(lot.qty for lot in Lot.objects.filter(document=doc)) == 3


def test_serials_with_the_same_cost_share_a_lot(make_doc, vendor, phone):
    doc = costed_receipt(make_doc, vendor, phone, D1, [("A1", "900"), ("A2", "900"), ("A3", "1200")], price="1000")
    assert Lot.objects.filter(document=doc).count() == 2


def test_receipt_vat_comes_out_of_each_serial_cost(make_doc, vendor, phone):
    doc = make_doc("receipt", vendor, D1, [(phone, 2, "1500", 20)])
    line = doc.lines.get()
    LineSerial.objects.create(line=line, number="V1", cost=Decimal("1200"))
    LineSerial.objects.create(line=line, number="V2", cost=Decimal("1800"))
    post_document(doc)
    assert unit_cost("V1") == Decimal("1200.00")
    assert unit_cost("V2") == Decimal("1800.00")
    assert SerialNumber.objects.get(number="V1").lot.cost == Decimal("1000.00")


def test_without_serial_costs_the_receipt_is_one_lot(make_doc, vendor, phone):
    doc = costed_receipt(make_doc, vendor, phone, D1, [("A1", None), ("A2", None)], price="700")
    assert Lot.objects.filter(document=doc).count() == 1
    assert unit_cost("A2") == Decimal("700.00")


def test_unposting_the_receipt_removes_the_serial_lots(make_doc, vendor, phone):
    doc = costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "1500")], price="1250")
    unpost_document(doc)
    assert not Lot.objects.filter(document=doc).exists()
    assert not SerialNumber.objects.exists()


def test_api_fills_blank_costs_with_the_line_price_and_averages_the_price(company, warehouse, vendor, phone):
    api = api_for(user_with_role("sef", "admin"))
    body = {
        "company": company.id, "doc_type": "receipt", "date": "2026-01-10", "partner": vendor.id, "warehouse": warehouse.id,
        "lines": [{
            "product": phone.id, "qty": "3", "price": "1000", "vat_rate": "0",
            "serials": ["a1", "A2", "A3"], "serial_costs": ["1500", None, "2500"],
        }],
    }
    response = api.post("/api/documents/", body, format="json")
    assert response.status_code == 201, response.content
    line = response.json()["lines"][0]
    assert line["serial_costs"] == ["1500.0000", "1000.0000", "2500.0000"]
    assert Decimal(line["price"]) == Decimal("1666.6667")
    doc = Document.objects.get(pk=response.json()["id"])
    post_document(doc)
    assert doc.lines.get().amount == Decimal("5000.00")
    assert unit_cost("A2") == Decimal("1000.00")


def test_api_refuses_costs_that_do_not_match_the_serials(company, warehouse, vendor, phone):
    api = api_for(user_with_role("sef", "admin"))
    body = {
        "company": company.id, "doc_type": "receipt", "date": "2026-01-10", "partner": vendor.id, "warehouse": warehouse.id,
        "lines": [{"product": phone.id, "qty": "2", "price": "1000", "vat_rate": "0", "serials": ["A1", "A2"], "serial_costs": ["1"]}],
    }
    assert api.post("/api/documents/", body, format="json").status_code == 400


def test_api_refuses_negative_serial_cost(company, warehouse, vendor, phone):
    api = api_for(user_with_role("sef", "admin"))
    body = {
        "company": company.id, "doc_type": "receipt", "date": "2026-01-10", "partner": vendor.id, "warehouse": warehouse.id,
        "lines": [{"product": phone.id, "qty": "1", "price": "1000", "vat_rate": "0", "serials": ["A1"], "serial_costs": ["-5"]}],
    }
    assert api.post("/api/documents/", body, format="json").status_code == 400


def test_warehouse_scan_keeps_the_costs_already_written(make_doc, vendor, phone):
    from documents import flow

    doc = costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "1500")], price="1250", post=False)
    flow.send(doc)
    line = doc.lines.get()
    flow.scan(doc, [{"id": line.id, "serials": ["a2", "A1"]}])
    assert dict(line.line_serials.values_list("number", "cost")) == {"A1": Decimal("1000.0000"), "A2": Decimal("1500.0000")}


# Reevaluarea


def test_revaluation_moves_the_serial_to_the_new_cost(make_doc, vendor, client, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "1500")], price="1250")
    revaluation(make_doc, phone, D2, [("A1", "1300")])
    assert unit_cost("A1") == Decimal("1300.00")
    assert unit_cost("A2") == Decimal("1500.00")
    assert sold_cost(sale(make_doc, client, phone, D3, "A1")) == Decimal("1300.00")


def test_revaluation_keeps_the_age_and_the_supplier(make_doc, vendor, phone):
    receipt = costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    revaluation(make_doc, phone, D2, [("A1", "800")])
    lot = SerialNumber.objects.get(number="A1").lot
    assert lot.age_date == D1
    assert lot.receipt_id == receipt.id
    assert lot.date == D2


def test_unposting_revaluation_brings_back_the_old_cost(make_doc, vendor, client, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    doc = revaluation(make_doc, phone, D2, [("A1", "1300")])
    invoice = sale(make_doc, client, phone, D3, "A1")
    assert sold_cost(invoice) == Decimal("1300.00")
    unpost_document(doc)
    assert sold_cost(invoice) == Decimal("1000.00")


def test_revaluation_uses_the_line_cost_for_serials_without_one(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "1500")], price="1250")
    revaluation(make_doc, phone, D2, [("A1", None), ("A2", "1700")], price="900")
    assert unit_cost("A1") == Decimal("900.00")
    assert unit_cost("A2") == Decimal("1700.00")


def test_revaluation_keeps_the_vat_of_the_receipt(make_doc, vendor, phone):
    doc = make_doc("receipt", vendor, D1, [(phone, 1, "1200", 20)])
    LineSerial.objects.create(line=doc.lines.get(), number="V1")
    post_document(doc)
    revaluation(make_doc, phone, D2, [("V1", "600")])
    lot = SerialNumber.objects.get(number="V1").lot
    assert lot.vat_factor == Decimal("1.2")
    assert lot.cost == Decimal("500.00")
    assert unit_cost("V1") == Decimal("600.00")


def test_revaluation_total_is_the_new_value(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "1500")], price="1250")
    doc = revaluation(make_doc, phone, D2, [("A1", "1300"), ("A2", "1100")], price="1200")
    assert doc.total == Decimal("2400.00")


def test_revaluation_refuses_a_sold_serial(make_doc, vendor, client, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    sale(make_doc, client, phone, D2, "A1")
    with pytest.raises(BusinessError, match="vândută"):
        revaluation(make_doc, phone, D3, [("A1", "1300")])


def test_revaluation_refuses_a_serial_received_later(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D2, [("A1", "1000")], price="1000")
    with pytest.raises(BusinessError):
        revaluation(make_doc, phone, D1, [("A1", "1300")])


def test_revaluation_needs_a_warehouse(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    doc = revaluation(make_doc, phone, D2, [("A1", "1300")], post=False)
    doc.warehouse = None
    doc.save()
    with pytest.raises(BusinessError, match="depozitul"):
        post_document(doc)


def test_revaluation_refuses_negative_cost(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    with pytest.raises(BusinessError, match="negativ"):
        revaluation(make_doc, phone, D2, [("A1", "-1")])


def test_a_later_backdated_sale_before_revaluation_is_refused(make_doc, vendor, client, phone):
    """Seria reevaluata nu poate fi vanduta in urma, inainte de reevaluare: reevaluarea ar ramane fara ea."""
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    revaluation(make_doc, phone, D3, [("A1", "1300")])
    with pytest.raises(BusinessError):
        sale(make_doc, client, phone, D2, "A1")


def test_revaluation_of_goods_without_serials_goes_fifo(make_doc, vendor, client, product, receipt, invoice):
    receipt(D1, 10, "10")
    revaluation(make_doc, product, D2, [], qty=4, price="15")
    sold = invoice(D3, 8)
    # Lotul reevaluat pastreaza vechimea intrarii, deci vine dupa ce a ramas din lotul vechi: 6 x 10 + 2 x 15.
    assert sold_cost(sold) == Decimal("90.00")


def test_revaluation_does_not_go_to_1c(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    before = ExchangeItem.objects.filter(kind="document").count()
    doc = revaluation(make_doc, phone, D2, [("A1", "1300")])
    assert not ExchangeItem.objects.filter(kind="document", object_id=doc.id).exists()
    assert ExchangeItem.objects.filter(kind="document").count() == before


def test_operator_cannot_write_revaluation(company, warehouse, phone):
    api = api_for(user_with_role("ana", "operator"))
    body = {"company": company.id, "doc_type": "revaluation", "date": "2026-01-10", "warehouse": warehouse.id,
            "lines": [{"product": phone.id, "qty": "1", "price": "1", "vat_rate": "0", "serials": ["A1"]}]}
    assert api.post("/api/documents/", body, format="json").status_code == 403


# Costul la vedere


def test_register_shows_the_current_cost_and_its_history(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "1500")], price="1250")
    doc = revaluation(make_doc, phone, D2, [("A1", "1300")])
    row = next(item for item in register.rows() if item["number"] == "A1")
    assert row["cost"] == Decimal("1300.00")
    history = register.cost_history(SerialNumber.objects.get(number="A1"))
    assert [(step["date"], step["cost"]) for step in history] == [(D1, Decimal("1000.00")), (D2, Decimal("1300.00"))]
    assert history[1]["document"] == doc.id
    assert history[1]["doc_type"] == "revaluation"


def test_history_skips_transfers(make_doc, vendor, phone, company):
    from catalog.models import Warehouse

    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    other = Warehouse.objects.create(company=company, name="Magazin")
    transfer = make_doc("transfer", None, D2, [(phone, 1, "0")])
    transfer.to_warehouse = other
    transfer.save()
    LineSerial.objects.create(line=transfer.lines.get(), number="A1")
    post_document(transfer)
    history = register.cost_history(SerialNumber.objects.get(number="A1"))
    assert [step["cost"] for step in history] == [Decimal("1000.00")]


def test_invoice_margins_show_the_cost_of_each_serial(make_doc, vendor, client, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "1500")], price="1250")
    invoice = sale(make_doc, client, phone, D2, "A1", "A2", price="2000")
    line = invoice.lines.get()
    margins = line_margins(invoice)[line.pk]
    assert margins["serials"] == [
        {"number": "A1", "cost": Decimal("1000.00"), "margin": Decimal("1000.00")},
        {"number": "A2", "cost": Decimal("1500.00"), "margin": Decimal("500.00")},
    ]


def test_serial_costs_endpoint_gives_the_current_cost(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "1500")], price="1250")
    api = api_for(user_with_role("sef", "admin"))
    response = api.post("/api/serials/costs/", {"numbers": ["a2", "A1", "X9"]}, format="json")
    assert response.status_code == 200
    assert response.json() == {"A1": {"product": phone.id, "cost": "1000.00"}, "A2": {"product": phone.id, "cost": "1500.00"}}


def test_serial_costs_endpoint_is_hidden_from_the_storekeeper(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    api = api_for(user_with_role("dep", "storekeeper"))
    assert api.post("/api/serials/costs/", {"numbers": ["A1"]}, format="json").status_code == 403


def test_line_serial_cost_is_optional(make_doc, vendor, phone):
    doc = make_doc("receipt", vendor, D1, [(phone, 1, "10")])
    serial = LineSerial.objects.create(line=doc.lines.get(), number="Z1")
    assert serial.cost is None
    assert DocumentLine.objects.get(pk=serial.line_id).serial_costs == [None]


def test_product_list_shows_the_cost_range_of_serials_in_stock(make_doc, vendor, client, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "1500"), ("A3", "2500")], price="1666.6667")
    sale(make_doc, client, phone, D2, "A3")
    api = api_for(user_with_role("sef", "admin"))
    row = next(r for r in api.get("/api/products/?stock=1").data if r["id"] == phone.id)
    assert (row["cost_min"], row["cost_max"]) == ("1000.00", "1500.00")
    assert row["avg_cost"] == "1250.00"


def test_seller_does_not_see_the_cost_range(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "1500")], price="1250")
    api = api_for(user_with_role("vanzator", "seller"))
    row = next(r for r in api.get("/api/products/?stock=1").data if r["id"] == phone.id)
    assert row["cost_min"] is None and row["cost_max"] is None


def test_cost_history_is_hidden_from_who_does_not_see_costs(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    serial = SerialNumber.objects.get(number="A1")
    for name, role in (("dep", "storekeeper"), ("vanz", "seller")):
        assert api_for(user_with_role(name, role)).get(f"/api/serials/{serial.id}/cost-history/").status_code == 403
    assert api_for(user_with_role("sef", "admin")).get(f"/api/serials/{serial.id}/cost-history/").status_code == 200


# Reevaluarea impreuna cu celelalte documente


def test_transferred_serial_keeps_the_revalued_cost(make_doc, vendor, client, phone, company):
    from catalog.models import Warehouse

    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    revaluation(make_doc, phone, D2, [("A1", "1300")])
    shop = Warehouse.objects.create(company=company, name="Magazin")
    transfer = make_doc("transfer", None, D2, [(phone, 1, "0")])
    transfer.to_warehouse = shop
    transfer.save()
    LineSerial.objects.create(line=transfer.lines.get(), number="A1")
    post_document(transfer)
    invoice = make_doc("invoice", client, D3, [(phone, 1, "2000")])
    invoice.warehouse = shop
    invoice.save()
    LineSerial.objects.create(line=invoice.lines.get(), number="A1")
    post_document(invoice)
    assert sold_cost(invoice) == Decimal("1300.00")
    assert [step["cost"] for step in register.cost_history(SerialNumber.objects.get(number="A1"))] == [
        Decimal("1000.00"), Decimal("1300.00"),
    ]


def test_client_return_brings_back_the_revalued_cost(make_doc, vendor, client, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    revaluation(make_doc, phone, D2, [("A1", "1300")])
    invoice = sale(make_doc, client, phone, D2, "A1")
    back = make_doc("client_return", client, D3, [(phone, 1, "5000")])
    back.source = invoice
    back.save()
    LineSerial.objects.create(line=back.lines.get(), number="A1")
    post_document(back)
    assert unit_cost("A1") == Decimal("1300.00")


def test_inventory_writes_off_a_missing_serial_at_its_own_cost(make_doc, vendor, phone):
    costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "2500")], price="1750")
    from cash.models import Category

    count = make_doc("inventory", None, D2, [(phone, 1, "0")])
    count.category = Category.objects.create(name="Lipsuri", kind="expense")
    count.save()
    LineSerial.objects.create(line=count.lines.get(), number="A1")
    post_document(count)
    assert sold_cost(count) == Decimal("2500.00")


def test_vendor_return_takes_the_returned_serial_at_its_own_cost(make_doc, vendor, phone):
    receipt = costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "2500")], price="1750")
    back = make_doc("vendor_return", vendor, D2, [(phone, 1, "1750")])
    back.source = receipt
    back.save()
    LineSerial.objects.create(line=back.lines.get(), number="A2")
    post_document(back)
    assert sold_cost(back) == Decimal("2500.00")


def test_backdated_receipt_cancel_rebuilds_revaluation(make_doc, vendor, phone):
    receipt = costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000")], price="1000")
    revaluation(make_doc, phone, D2, [("A1", "1300")])
    with pytest.raises(BusinessError):
        unpost_document(receipt)
    assert unit_cost("A1") == Decimal("1300.00")


def test_vendor_return_is_priced_at_the_returned_serials(make_doc, vendor, phone):
    receipt = costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "2500")], price="1750")
    back = make_doc("vendor_return", vendor, D2, [(phone, 1, "1750")])
    back.source = receipt
    back.save()
    LineSerial.objects.create(line=back.lines.get(), number="A2")
    post_document(back)
    back.refresh_from_db()
    assert back.total == Decimal("2500.00")


def test_vendor_return_keeps_a_price_written_by_hand(make_doc, vendor, phone):
    receipt = costed_receipt(make_doc, vendor, phone, D1, [("A1", "1000"), ("A2", "2500")], price="1750")
    back = make_doc("vendor_return", vendor, D2, [(phone, 1, "2000")])
    back.source = receipt
    back.save()
    LineSerial.objects.create(line=back.lines.get(), number="A2")
    post_document(back)
    back.refresh_from_db()
    assert back.total == Decimal("2000.00")
