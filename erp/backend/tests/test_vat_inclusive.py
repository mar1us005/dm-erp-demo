"""Preturi si cost cu TVA inclus, ca in TN. Lotul tine valoarea fara TVA (pentru 1C) si coeficientul de TVA."""
from decimal import Decimal

import pytest

from catalog.models import Product
from core.exceptions import BusinessError
from documents.details import clean
from documents.models import Document, DocumentLine
from documents.services import copy_document, post_document
from insights import profit, serials
from stock.models import Lot, StockMove, gross_cost

from .conftest import D1, D2, D3
from .helpers import api_for, user_with_role


def test_receipt_keeps_net_cost_and_shows_cost_with_vat(make_doc, vendor, product):
    post_document(make_doc("receipt", vendor, D1, [(product, "2", "120", "20")]))
    lot = Lot.objects.get()
    assert (lot.cost, lot.vat_factor) == (Decimal("200.00"), Decimal("1.200000"))
    assert StockMove.objects.aggregate(s=gross_cost())["s"] == Decimal("240.00")


def test_receipt_without_vat_has_the_same_cost_both_ways(make_doc, vendor, product):
    post_document(make_doc("receipt", vendor, D1, [(product, "2", "50")]))
    lot = Lot.objects.get()
    assert (lot.cost, lot.vat_factor) == (Decimal("100.00"), Decimal("1"))


def test_margin_compares_sale_and_cost_both_with_vat(make_doc, vendor, client, product):
    post_document(make_doc("receipt", vendor, D1, [(product, "2", "120", "20")]))
    sale = make_doc("invoice", client, D2, [(product, "1", "180", "20")])
    post_document(sale)
    line = sale.lines.get()
    margin = profit.line_margins(sale)[line.pk]
    assert (margin["cost"], margin["margin"]) == (Decimal("120.00"), Decimal("60.00"))
    assert [lot["number"] for lot in margin["lots"]] == ["REC-000001"]
    totals = profit.report(D1, D3)["totals"]
    assert (totals["revenue"], totals["cost"], totals["margin"]) == (Decimal("180.00"), Decimal("120.00"), Decimal("60.00"))


def test_1c_still_gets_the_cost_without_vat(company, make_doc, vendor, client, product):
    post_document(make_doc("receipt", vendor, D1, [(product, "2", "120", "20")]))
    sale = make_doc("invoice", client, D2, [(product, "1", "180", "20")])
    post_document(sale)
    assert -StockMove.objects.filter(document=sale).get().cost == Decimal("100.00")
    line = sale.lines.get()
    assert (line.amount, line.vat_amount, line.net_price) == (Decimal("150.00"), Decimal("30.00"), Decimal("150.0000"))


def test_transfer_and_return_inherit_the_vat_of_the_receipt(company, warehouse, make_doc, vendor, client, product):
    from catalog.models import Warehouse

    other = Warehouse.objects.create(company=company, name="Magazin")
    post_document(make_doc("receipt", vendor, D1, [(product, "2", "120", "20")]))
    move = Document.objects.create(company=company, doc_type="transfer", date=D2, warehouse=warehouse, to_warehouse=other)
    DocumentLine.objects.create(document=move, product=product, qty=Decimal("1"), price=Decimal("0"))
    post_document(move)
    moved = Lot.objects.get(warehouse=other)
    assert (moved.cost, moved.vat_factor) == (Decimal("100.00"), Decimal("1.200000"))


def test_inventory_surplus_cost_is_written_with_vat(company, warehouse, product):
    from cash.models import Category

    product.vat_rate = Decimal("20")
    product.save()
    doc = Document.objects.create(
        company=company, doc_type="inventory", date=D1, warehouse=warehouse, category=Category.objects.create(name="Inventariere", kind="expense"),
    )
    DocumentLine.objects.create(document=doc, product=product, qty=Decimal("2"), price=Decimal("120"))
    post_document(doc)
    doc.refresh_from_db()
    lot = Lot.objects.get()
    assert (lot.cost, lot.vat_factor) == (Decimal("200.00"), Decimal("1.200000"))
    assert doc.total == Decimal("240.00")


def test_serial_register_shows_cost_with_vat(make_doc, vendor, product):
    product.tracks_serials = True
    product.save()
    doc = make_doc("receipt", vendor, D1, [(product, "1", "120", "20")])
    from documents.models import LineSerial

    LineSerial.objects.create(line=doc.lines.get(), number="SN-1")
    post_document(doc)
    assert serials.rows(today=D2)[0]["cost"] == Decimal("120.00")


def test_new_sale_price_on_receipt_becomes_the_product_price(make_doc, vendor, product):
    doc = make_doc("receipt", vendor, D1, [(product, "1", "120", "20")])
    doc.lines.update(new_sale_price=Decimal("199.00"))
    post_document(doc)
    product.refresh_from_db()
    assert product.sale_price == Decimal("199.00")


def test_copy_keeps_discount_and_note_but_not_the_vendor_document(make_doc, vendor, product):
    doc = make_doc("receipt", vendor, D1, [(product, "1", "120", "20")])
    doc.details = {"original_number": "77", "carrier": "Nova"}
    doc.save()
    doc.lines.update(discount=Decimal("5"), note="urgent")
    copy = copy_document(doc)
    line = copy.lines.get()
    assert (line.discount, line.note) == (Decimal("5"), "urgent")
    assert copy.details == {"carrier": "Nova"}


def test_details_keep_only_known_keys_with_valid_values():
    assert clean({"original_number": " 15 ", "in_hand": True, "boxes": "3", "delivery": "pickup", "hack": "x", "driver": ""}) == {
        "original_number": "15", "in_hand": True, "boxes": 3, "delivery": "pickup",
    }
    with pytest.raises(BusinessError):
        clean({"original_date": "ieri"})
    with pytest.raises(BusinessError):
        clean({"delivery": "drone"})


def test_document_api_saves_line_fields_and_details(company, warehouse, vendor, product):
    api = api_for(user_with_role("ana", "admin"))
    body = {
        "company": company.id, "doc_type": "receipt", "date": str(D1), "partner": vendor.id, "warehouse": warehouse.id,
        "details": {"original_series": "AAA", "original_number": "123", "original_date": str(D1), "in_hand": True},
        "lines": [{"product": product.id, "qty": "2", "price": "120", "vat_rate": "20", "places": 3, "warranty_months": 12,
                   "expiry_date": str(D3), "new_sale_price": "250.00", "note": "cutie deteriorată", "discount": "0"}],
    }
    created = api.post("/api/documents/", body, format="json")
    assert created.status_code == 201, created.data
    line = created.data["lines"][0]
    assert (line["places"], line["warranty_months"], line["expiry_date"], line["note"]) == (3, 12, str(D3), "cutie deteriorată")
    assert created.data["details"]["original_number"] == "123"
    posted = api.post(f"/api/documents/{created.data['id']}/post/")
    assert (posted.data["total"], posted.data["vat_total"]) == ("240.00", "40.00")
    assert Product.objects.get(pk=product.pk).sale_price == Decimal("250")



# Intrarea in valuta: preturile in valuta, sumele si costul in lei, la cursul oficial sau la cel scris de mana.


def usd_receipt(make_doc, vendor, product, manual=None):
    from insights.models import CurrencyRate

    CurrencyRate.objects.create(code="USD", date=D1, rate=Decimal("18.0000"))
    doc = make_doc("receipt", vendor, D1, [(product, "2", "120", "20")])
    doc.currency = "USD"
    if manual:
        doc.rate, doc.rate_manual = Decimal(manual), True
    doc.save()
    return doc


def test_receipt_in_currency_uses_the_official_rate_of_the_day(make_doc, vendor, product):
    doc = usd_receipt(make_doc, vendor, product)
    post_document(doc)
    doc.refresh_from_db()
    line = doc.lines.get()
    assert (doc.rate, doc.amount_currency, doc.total, doc.vat_total) == (Decimal("18.0000"), Decimal("240.00"), Decimal("4320.00"), Decimal("720.00"))
    assert (line.price, line.amount, line.vat_amount) == (Decimal("120.0000"), Decimal("3600.00"), Decimal("720.00"))
    assert Lot.objects.get().cost == Decimal("3600.00")  # costul ramane in lei


def test_manual_rate_wins_over_the_official_one(make_doc, vendor, product):
    doc = usd_receipt(make_doc, vendor, product, manual="19.50")
    post_document(doc)
    doc.refresh_from_db()
    assert (doc.rate, doc.total) == (Decimal("19.5000"), Decimal("4680.00"))


def test_currency_without_rate_asks_for_a_manual_one(make_doc, vendor, product, monkeypatch):
    from insights import bnm

    monkeypatch.setattr(bnm, "fetch", lambda day: (_ for _ in ()).throw(OSError("fara internet in teste")))
    doc = make_doc("receipt", vendor, D1, [(product, "1", "10")])
    doc.currency = "EUR"
    doc.save()
    with pytest.raises(BusinessError, match="scrie cursul de mână"):
        post_document(doc)


def test_transfer_cannot_be_in_currency(company, warehouse, make_doc, vendor, product):
    from catalog.models import Warehouse

    post_document(make_doc("receipt", vendor, D1, [(product, "1", "10")]))
    other = Warehouse.objects.create(company=company, name="Magazin")
    move = Document.objects.create(company=company, doc_type="transfer", date=D2, warehouse=warehouse, to_warehouse=other, currency="USD")
    DocumentLine.objects.create(document=move, product=product, qty=Decimal("1"), price=Decimal("0"))
    with pytest.raises(BusinessError, match="doar în lei"):
        post_document(move)


def test_vendor_return_keeps_the_currency_and_rate_of_the_receipt(make_doc, vendor, product):
    from documents.services import derive_document

    doc = usd_receipt(make_doc, vendor, product)
    post_document(doc)
    back = derive_document(doc, "vendor_return")
    assert (back.currency, back.rate, back.rate_manual) == ("USD", Decimal("18.0000"), True)


def test_api_saves_currency_and_shows_the_rate_before_posting(company, warehouse, vendor, product):
    from insights.models import CurrencyRate

    CurrencyRate.objects.create(code="USD", date=D1, rate=Decimal("18.0000"))
    api = api_for(user_with_role("ana", "admin"))
    body = {
        "company": company.id, "doc_type": "receipt", "date": str(D1), "partner": vendor.id, "warehouse": warehouse.id, "currency": "USD",
        "lines": [{"product": product.id, "qty": "1", "price": "100", "vat_rate": "20"}],
    }
    created = api.post("/api/documents/", body, format="json")
    assert created.status_code == 201, created.data
    assert (created.data["rate"], created.data["rate_manual"]) == ("18.0000", False)
    changed = api.put(f"/api/documents/{created.data['id']}/", {**body, "rate_manual": True, "rate": "19"}, format="json")
    assert changed.status_code == 200, changed.data
    posted = api.post(f"/api/documents/{created.data['id']}/post/")
    assert (posted.data["rate"], posted.data["total"], posted.data["amount_currency"]) == ("19.0000", "1900.00", "100.00")


def test_details_keep_invoice_sums_as_money():
    assert clean({"original_total": "1200.5", "original_vat": 200}) == {"original_total": "1200.50", "original_vat": "200.00"}
    with pytest.raises(BusinessError):
        clean({"original_total": "mult"})


def test_line_account_is_saved_validated_and_offered_again(company, warehouse, vendor, product):
    api = api_for(user_with_role("ana", "admin"))
    body = {
        "company": company.id, "doc_type": "receipt", "date": str(D1), "partner": vendor.id, "warehouse": warehouse.id,
        "lines": [{"product": product.id, "qty": "1", "price": "120", "vat_rate": "20", "account": "713.9"}],
    }
    created = api.post("/api/documents/", body, format="json")
    assert created.status_code == 201, created.data
    assert created.data["lines"][0]["account"] == "713.9"
    assert api.get("/api/line-accounts/").data == {"default": "217.1", "used": ["713.9"]}
    api.post(f"/api/documents/{created.data['id']}/post/")
    row = next(r for r in api.get("/api/products/?stock=1").data if r["id"] == product.id)
    assert row["last_in_account"] == "713.9"
    body["lines"][0]["account"] = "cont marfa"
    assert api.post("/api/documents/", body, format="json").status_code == 400


def test_accounting_schemes_have_defaults_and_are_validated(db):
    from documents import accounting

    assert [row["name"] for row in accounting.schemes()] == ["Marfă", "Servicii"]
    saved = accounting.save_schemes([{"name": "Materiale", "supplier": "521.1", "debit": "211.1", "vat": "534.2"}])
    assert accounting.schemes() == saved
    with pytest.raises(BusinessError):
        accounting.save_schemes([{"name": "Greșit", "supplier": "furnizor", "debit": "211.1", "vat": "534.2"}])
    with pytest.raises(BusinessError):
        accounting.save_schemes([])


def test_details_validate_accounting_settings():
    assert clean({"acc_supplier": "521.1", "acc_debit": " 713.9 ", "acc_scheme": "Servicii"}) == {"acc_supplier": "521.1", "acc_debit": "713.9", "acc_scheme": "Servicii"}
    with pytest.raises(BusinessError):
        clean({"acc_vat": "tva"})
