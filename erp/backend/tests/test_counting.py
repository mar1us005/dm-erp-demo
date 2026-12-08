"""Numaratoarea de inventar pe scaner si soldul initial facut din ea."""
import base64
from decimal import Decimal

import pytest

from catalog.models import Product
from core.exceptions import BusinessError
from documents.services import post_document
from inventory import counting
from inventory.models import CountProduct, CountSerial
from stock.models import Lot, SerialNumber

from .conftest import D1
from .helpers import api_for, user_with_role


@pytest.fixture
def laptop(db):
    return Product.objects.create(code="L1", name="Laptop", tracks_serials=True, vat_rate=20, barcode="5940000000017")


@pytest.fixture
def cable(db):
    return Product.objects.create(code="C1", name="Cablu", tracks_serials=False)


@pytest.fixture
def session(company, warehouse):
    return counting.start(company, warehouse, "Inventar noiembrie")


def test_scan_finish_and_continue_later(session, laptop):
    counting.scan(session, laptop, "SN-1")
    counting.scan(session, laptop, "SN-2")
    counting.finish(session, laptop)
    # Numaratoarea se reia oricand: tot ce s-a scanat este deja salvat.
    detail = counting.product_detail(session, laptop)
    assert (detail["status"], detail["qty"], [s["number"] for s in detail["serials"]]) == ("done", "2", ["SN-1", "SN-2"])
    assert counting.summary(session)["serials"] == 2


def test_same_serial_is_refused_even_at_another_product(session, laptop, db):
    other = Product.objects.create(code="L2", name="Alt laptop", tracks_serials=True)
    counting.scan(session, laptop, "SN-1")
    with pytest.raises(BusinessError, match="deja scanată la acest produs"):
        counting.scan(session, laptop, "sn-1")
    with pytest.raises(BusinessError, match="deja scanată la Laptop"):
        counting.scan(session, other, "SN-1")


def test_product_code_scanned_as_serial_is_refused(session, laptop):
    with pytest.raises(BusinessError, match="codul produsului"):
        counting.scan(session, laptop, "5940000000017")


def test_serials_can_be_deleted_and_rescanned(session, laptop):
    counting.scan(session, laptop, "SN-1")
    counting.scan(session, laptop, "SN-2")
    counting.remove_serial(session, laptop, "sn-1")
    assert CountSerial.objects.count() == 1
    counting.clear(session, laptop)
    assert counting.product_detail(session, laptop)["qty"] == "0"
    counting.scan(session, laptop, "SN-1")
    assert counting.product_detail(session, laptop)["qty"] == "1"


def test_finished_product_must_be_reopened_before_changes(session, laptop):
    counting.scan(session, laptop, "SN-1")
    counting.finish(session, laptop)
    with pytest.raises(BusinessError, match="finalizat"):
        counting.scan(session, laptop, "SN-2")
    counting.reopen_product(session, laptop)
    counting.scan(session, laptop, "SN-2")
    assert CountProduct.objects.get().qty == 2


def test_quantity_is_typed_only_for_products_without_serials(session, laptop, cable):
    counting.set_quantity(session, cable, "12.5")
    assert counting.product_detail(session, cable)["qty"] == "12.5"
    with pytest.raises(BusinessError):
        counting.set_quantity(session, laptop, "3")
    with pytest.raises(BusinessError):
        counting.scan(session, cable, "SN-1")


def test_notes_and_photos_belong_to_a_product_or_a_serial(session, laptop):
    photo = base64.b64encode(b"\xff\xd8\xff poza").decode()
    counting.add_note(session, laptop, "cutie ruptă", serial="SN-1")
    counting.add_note(session, laptop, photo=photo, photo_type="image/jpeg")
    notes = counting.product_detail(session, laptop)["notes"]
    assert [(n["serial"], n["text"], n["photo"]) for n in notes] == [("SN-1", "cutie ruptă", False), ("", "", True)]
    with pytest.raises(BusinessError):
        counting.add_note(session, laptop)
    with pytest.raises(BusinessError):
        counting.add_note(session, laptop, photo=photo, photo_type="application/pdf")


def test_search_finds_by_barcode_code_or_words_and_shows_progress(session, laptop, cable):
    counting.scan(session, laptop, "SN-1")
    assert [row["code"] for row in counting.search_products(session, "5940000000017")] == ["L1"]
    assert [row["code"] for row in counting.search_products(session, "cab")] == ["C1"]
    row = counting.search_products(session, "lap")[0]
    assert (row["status"], row["qty"]) == ("counting", "1")


def test_opening_document_has_products_quantities_and_serials(session, laptop, cable):
    counting.scan(session, laptop, "SN-1")
    counting.scan(session, laptop, "SN-2")
    counting.finish(session, laptop)
    counting.set_quantity(session, cable, "5")
    with pytest.raises(BusinessError, match="Închide"):
        counting.make_document(session)
    counting.close(session)
    with pytest.raises(BusinessError, match="nefinalizate"):
        counting.make_document(session)
    counting.reopen(session)
    counting.finish(session, cable)
    counting.close(session)
    doc = counting.make_document(session, day=D1)
    lines = {line.product.code: line for line in doc.lines.select_related("product")}
    assert (doc.doc_type, doc.status, doc.warehouse) == ("inventory", "draft", session.warehouse)
    assert (lines["L1"].qty, sorted(lines["L1"].serial_numbers)) == (Decimal("2"), ["SN-1", "SN-2"])
    assert lines["C1"].qty == Decimal("5")
    with pytest.raises(BusinessError, match="deja creat"):
        counting.make_document(session)


def test_opening_document_creates_stock_with_serials_once_cost_is_set(session, laptop, db):
    from cash.models import Category

    Category.objects.create(name="Inventariere", kind="expense")
    counting.scan(session, laptop, "SN-1")
    counting.finish(session, laptop)
    counting.close(session)
    doc = counting.make_document(session, day=D1)
    doc.lines.update(price=Decimal("120"))
    post_document(doc)
    lot = Lot.objects.get()
    assert (lot.qty, lot.cost, lot.vat_factor) == (Decimal("1"), Decimal("100.00"), Decimal("1.200000"))
    assert SerialNumber.objects.get().number == "SN-1"


def test_cost_is_proposed_from_the_last_receipt(session, laptop, make_doc, vendor):
    post_document(_receipt(make_doc, vendor, laptop))
    counting.scan(session, laptop, "SN-9")
    counting.finish(session, laptop)
    counting.close(session)
    assert counting.make_document(session, day=D1).lines.get().price == Decimal("360")


def _receipt(make_doc, vendor, product):
    from documents.models import LineSerial

    doc = make_doc("receipt", vendor, D1, [(product, "1", "360", "20")])
    LineSerial.objects.create(line=doc.lines.get(), number="SN-OLD")
    return doc


# Drepturi si API.


def test_storekeeper_counts_but_only_admin_closes_and_makes_the_document(company, warehouse, laptop):
    admin = api_for(user_with_role("ana", "admin"))
    keeper = api_for(user_with_role("dan", "storekeeper"))
    assert keeper.post("/api/counts/", {"warehouse": warehouse.id, "title": "X"}, format="json").status_code == 400
    created = admin.post("/api/counts/", {"warehouse": warehouse.id, "title": "Inventar"}, format="json")
    assert created.status_code == 201, created.data
    pk = created.data["id"]
    assert [row["id"] for row in keeper.get("/api/counts/").data] == [pk]
    assert keeper.get(f"/api/counts/{pk}/products/?q=lap").data[0]["code"] == "L1"
    url = f"/api/counts/{pk}/products/{laptop.id}/"
    scanned = keeper.post(url, {"action": "scan", "number": "SN-1"}, format="json")
    assert scanned.status_code == 200 and scanned.data["qty"] == "1"
    assert keeper.post(url, {"action": "scan", "number": "SN-1"}, format="json").status_code == 400
    assert keeper.post(url, {"action": "finish"}, format="json").data["status"] == "done"
    assert keeper.post(f"/api/counts/{pk}/close/").status_code == 400
    assert admin.post(f"/api/counts/{pk}/close/").data["status"] == "closed"
    assert keeper.post(f"/api/counts/{pk}/make-document/").status_code == 400
    made = admin.post(f"/api/counts/{pk}/make-document/")
    assert made.status_code == 201 and made.data["doc_type"] == "inventory"


def test_photo_is_saved_and_served(company, warehouse, laptop):
    admin = api_for(user_with_role("ana", "admin"))
    pk = admin.post("/api/counts/", {"warehouse": warehouse.id}, format="json").data["id"]
    photo = base64.b64encode(b"\xff\xd8\xff poza").decode()
    detail = admin.post(f"/api/counts/{pk}/products/{laptop.id}/", {"action": "note", "photo": photo, "photo_type": "image/jpeg", "text": "zgâriat"}, format="json").data
    note = detail["notes"][0]
    served = admin.get(f"/api/counts/{pk}/photos/{note['id']}/?inline=1")
    assert served.data == {"type": "image/jpeg", "data": photo}


def test_scanner_adds_products_and_only_fixes_barcodes(company, warehouse):
    keeper = api_for(user_with_role("dan", "storekeeper"))
    created = keeper.post("/api/counts/product/", {"code": "N1", "name": "Produs nou", "tracks_serials": True, "barcode": "123"}, format="json")
    assert created.status_code == 201, created.data
    changed = keeper.post(f"/api/counts/product/{created.data['id']}/", {"name": "Produs redenumit", "barcode": "456"}, format="json")
    assert changed.status_code == 200, changed.data
    product = Product.objects.get(pk=created.data["id"])
    assert (product.name, product.barcode) == ("Produs nou", "456")
    shown = keeper.get(f"/api/counts/product/{product.id}/data/").data
    assert shown["name"] == "Produs nou" and shown["barcode_only"] is True
    # Operatorul il redenumeste de pe acelasi ecran.
    operator = api_for(user_with_role("ana", "operator"))
    assert operator.post(f"/api/counts/product/{product.id}/", {"name": "Produs redenumit"}, format="json").data["name"] == "Produs redenumit"
    # Nomenclatorul obisnuit ramane inchis pentru depozitar.
    assert keeper.post("/api/products/", {"code": "N2", "name": "Altul"}, format="json").status_code == 403


# Nomenclatorul pe grupe, starea vie si scanarile care duc la alt produs.


def test_browse_shows_groups_path_products_and_progress(session, laptop, cable):
    from catalog.models import ProductGroup

    parts = ProductGroup.objects.create(name="Componente")
    cards = ProductGroup.objects.create(name="Plăci video", parent=parts)
    card = Product.objects.create(code="V1", name="Videocard", tracks_serials=True, group=cards)
    Product.objects.create(code="V2", name="Videocard vechi", group=cards, disabled=True)
    Product.objects.filter(pk=laptop.pk).update(group=parts)
    counting.scan(session, card, "SN-1")
    root = counting.browse(session, None)
    assert root["path"] == [] and [(g["name"], g["products"], g["counted"]) for g in root["groups"]] == [("Componente", 2, 1)]
    # Produsele fara grupa stau la radacina.
    assert [row["code"] for row in root["products"]] == ["C1"]
    inner = counting.browse(session, cards.id)
    assert [step["name"] for step in inner["path"]] == ["Componente", "Plăci video"] and inner["groups"] == []
    assert [(row["code"], row["status"], row["qty"]) for row in inner["products"]] == [("V1", "counting", "1")]
    assert [row["code"] for row in counting.browse(session, parts.id)["products"]] == ["L1"]


def test_stamp_changes_whenever_the_count_changes(session, laptop):
    seen = [counting.stamp(session)]

    def changed():
        seen.append(counting.stamp(session))
        return seen[-1] != seen[-2]

    counting.scan(session, laptop, "SN-1")
    assert changed()
    note = counting.add_note(session, laptop, "zgâriat")
    assert changed()
    counting.remove_note(session, note.id)
    assert changed()
    counting.finish(session, laptop)
    assert changed()
    counting.close(session)
    session.refresh_from_db()
    assert changed()
    assert not changed()


def test_counted_rows_say_who_scanned_and_how_many_notes(session, laptop, cable):
    dan = user_with_role("dan", "storekeeper")
    counting.scan(session, laptop, "SN-1", dan)
    counting.add_note(session, laptop, "cutie ruptă")
    counting.set_quantity(session, cable, "2")
    rows = {row["code"]: row for row in counting.counted_rows(session)}
    assert (rows["L1"]["by"], rows["L1"]["notes"], rows["C1"]["notes"]) == ("dan", 1, 0)


def test_scanned_code_is_located_at_another_product(session, laptop):
    other = Product.objects.create(code="L2", name="Alt laptop", tracks_serials=True)
    counting.scan(session, laptop, "SN-1")
    assert counting.locate(session, other, "5940000000017") == {"switch": laptop.id}
    assert counting.locate(session, other, "sn-1") == {"found": {"product": laptop.id, "name": "Laptop", "number": "SN-1"}}
    assert counting.locate(session, laptop, "SN-1") is None
    assert counting.locate(session, laptop, "SN-NOU") is None


def test_api_browse_stamp_and_scans_that_point_elsewhere(company, warehouse, laptop):
    keeper = api_for(user_with_role("dan", "storekeeper"))
    admin = api_for(user_with_role("ana", "admin"))
    other = Product.objects.create(code="L2", name="Alt laptop", tracks_serials=True)
    pk = admin.post("/api/counts/", {"warehouse": warehouse.id}, format="json").data["id"]
    assert [row["code"] for row in keeper.get(f"/api/counts/{pk}/browse/").data["products"]] == ["L2", "L1"]
    before = keeper.get(f"/api/counts/{pk}/stamp/").data["stamp"]
    keeper.post(f"/api/counts/{pk}/products/{laptop.id}/", {"action": "scan", "number": "SN-1"}, format="json")
    assert keeper.get(f"/api/counts/{pk}/stamp/").data["stamp"] != before
    url = f"/api/counts/{pk}/products/{other.id}/"
    assert keeper.post(url, {"action": "scan", "number": "L1"}, format="json").data["switch"] == laptop.id
    found = keeper.post(url, {"action": "scan", "number": "SN-1"}, format="json")
    assert found.status_code == 200 and found.data["found"]["product"] == laptop.id and found.data["qty"] == "0"
    assert keeper.post(url, {"action": "barcode", "number": "777"}, format="json").status_code == 400
    assert keeper.get(f"/api/counts/{pk}/").data["counted"][0]["by"] == "dan"


# Jurnalul operatiunilor, modificarea si stergerea unei inventarieri: doar administratorul.


def _started(warehouse):
    admin = api_for(user_with_role("ana", "admin"))
    keeper = api_for(user_with_role("dan", "storekeeper"))
    pk = admin.post("/api/counts/", {"warehouse": warehouse.id, "title": "Inventar"}, format="json").data["id"]
    return admin, keeper, pk


def test_journal_keeps_every_operation_with_who_did_it(company, warehouse, laptop):
    admin, keeper, pk = _started(warehouse)
    url = f"/api/counts/{pk}/products/{laptop.id}/"
    keeper.post(url, {"action": "scan", "number": "SN-1"}, format="json")
    keeper.post(url, {"action": "scan", "number": "SN-2"}, format="json")
    keeper.post(url, {"action": "remove", "number": "SN-2"}, format="json")
    keeper.post(url, {"action": "note", "text": "cutie ruptă"}, format="json")
    keeper.post(url, {"action": "finish"}, format="json")
    # O scanare refuzata nu a schimbat nimic, deci nu intra in jurnal.
    assert keeper.post(url, {"action": "scan", "number": "SN-3"}, format="json").status_code == 400
    admin.post(f"/api/counts/{pk}/close/")
    rows = admin.get(f"/api/counts/{pk}/log/").data
    assert [(row["by"], row["text"]) for row in reversed(rows)] == [
        ("ana", "Inventariere pornită"), ("dan", "Serie scanată: SN-1"), ("dan", "Serie scanată: SN-2"),
        ("dan", "Serie ștearsă: SN-2"), ("dan", "Comentariu: cutie ruptă"), ("dan", "Produs finalizat"),
        ("ana", "Numărătoare închisă"),
    ]
    assert rows[1]["product"] == "L1 · Laptop" and rows[0]["product"] == ""
    assert keeper.get(f"/api/counts/{pk}/log/").status_code == 400


def test_cancelled_product_leaves_the_count_but_stays_in_the_journal(company, warehouse, laptop):
    admin, keeper, pk = _started(warehouse)
    url = f"/api/counts/{pk}/products/{laptop.id}/"
    keeper.post(url, {"action": "scan", "number": "SN-1"}, format="json")
    keeper.post(url, {"action": "drop"}, format="json")
    assert admin.get(f"/api/counts/{pk}/").data["counted"] == []
    first = admin.get(f"/api/counts/{pk}/log/").data[0]
    assert (first["text"], first["product"]) == ("Scanare anulată (1 serie)", "L1 · Laptop")


def test_only_admin_edits_the_count(company, warehouse, laptop):
    from catalog.models import Warehouse

    admin, keeper, pk = _started(warehouse)
    other = Warehouse.objects.create(company=company, name="Depozit 2")
    assert keeper.patch(f"/api/counts/{pk}/", {"title": "X"}, format="json").status_code == 400
    changed = admin.patch(f"/api/counts/{pk}/", {"title": " Inventar decembrie ", "warehouse": other.id}, format="json")
    assert (changed.data["title"], changed.data["warehouse_name"]) == ("Inventar decembrie", "Depozit 2")
    assert admin.get(f"/api/counts/{pk}/log/").data[0]["text"] == "Inventariere modificată: Inventar decembrie, Depozit 2"
    assert admin.patch(f"/api/counts/{pk}/", {"title": "  "}, format="json").status_code == 400


def test_only_admin_deletes_the_count_and_not_after_the_opening_is_posted(company, warehouse, laptop):
    from documents.models import Document
    from inventory.models import CountSession

    admin, keeper, pk = _started(warehouse)
    url = f"/api/counts/{pk}/products/{laptop.id}/"
    keeper.post(url, {"action": "scan", "number": "SN-1"}, format="json")
    keeper.post(url, {"action": "finish"}, format="json")
    assert keeper.delete(f"/api/counts/{pk}/").status_code == 400
    admin.post(f"/api/counts/{pk}/close/")
    doc_id = admin.post(f"/api/counts/{pk}/make-document/").data["document"]
    Document.objects.filter(pk=doc_id).update(status=Document.POSTED)
    assert admin.delete(f"/api/counts/{pk}/").status_code == 400
    Document.objects.filter(pk=doc_id).update(status=Document.DRAFT)
    assert admin.delete(f"/api/counts/{pk}/").status_code == 204
    assert not CountSession.objects.exists() and Document.objects.filter(pk=doc_id).exists()
