"""Recunoasterea produselor din factura primita: ce stie DM singur, ce doar propune si ce lasa omului."""
from decimal import Decimal

import pytest

from catalog.models import Product
from efactura import matching
from efactura.models import IncomingInvoice, IncomingLine, SupplierProduct

from .conftest import D1
from .helpers import api_for, user_with_role


@pytest.fixture
def bill(company, vendor):
    vendor.fiscal_code = "1003600000003"
    vendor.save()
    return IncomingInvoice.objects.create(
        company=company, seria="EBB", number="7", issued_on=D1, supplier_idno="1003600000003", supplier_name="Furnizor SRL",
        total=Decimal("120"), vat_total=Decimal("20"), xml="<x/>",
    )


def line(bill, code, name):
    return IncomingLine.objects.create(invoice=bill, code=code, name=name, unit="buc", qty=Decimal("1"), price=Decimal("100"), vat_rate=Decimal("20"))


def item(code, name, barcode=""):
    return Product.objects.create(code=code, name=name, barcode=barcode)


def states(bill):
    return {row["line"]: (row["state"], row["product"]) for row in matching.for_invoice(bill)["lines"]}


def test_article_seen_before_from_the_same_supplier_is_recognised(bill, vendor):
    laptop = item("PRO0001", "Notebook Lenovo IdeaPad Slim 3")
    SupplierProduct.objects.create(partner=vendor, code="LEN-83K1", name="Lenovo IP Slim 3 16IRH10", product=laptop)
    same = line(bill, "LEN-83K1", "Lenovo IP Slim 3 16IRH10")
    renamed = line(bill, "LEN-83K1", "Lenovo IdeaPad Slim 3 (2026)")
    assert states(bill) == {same.id: ("known", laptop.id), renamed.id: ("known", laptop.id)}


def test_supplier_code_that_is_our_code_or_barcode_is_recognised(bill):
    mouse, cable = item("PRO0002", "Mouse Logitech M185"), item("PRO0003", "Cablu HDMI 2m", barcode="5099206027282")
    by_code, by_barcode = line(bill, "PRO0002", "Logitech wireless mouse"), line(bill, "5099206027282", "HDMI cable")
    assert states(bill) == {by_code.id: ("known", mouse.id), by_barcode.id: ("known", cable.id)}


def test_same_model_is_recognised_and_a_similar_name_is_only_proposed(bill):
    monitor = item("PRO0004", "Monitor Dell P2425H 24 inch IPS")
    item("PRO0005", "Monitor Dell P2725H 27 inch IPS")
    chair = item("PRO0007", "Scaun de birou Confort")
    same, alike, far = (line(bill, "1", "Dell P2425H monitor 24 inch"), line(bill, "2", "Scaun de birou ergonomic Confort Plus"),
                        line(bill, "3", "Frigider Hansa"))
    found = states(bill)
    assert found[same.id] == ("known", monitor.id)
    assert found[alike.id] == ("proposed", chair.id)
    assert found[far.id] == ("none", None)


def test_line_already_linked_keeps_its_product(bill):
    chosen = item("PRO0006", "Tastatura A4Tech KR-85")
    row = line(bill, "", "A4Tech KR-85 keyboard")
    row.product = chosen
    row.save()
    assert states(bill)[row.id] == ("known", chosen.id)


def test_match_is_served_with_the_supplier(bill, vendor):
    row = line(bill, "X-1", "Scaun de birou ergonomic")
    api = api_for(user_with_role("admin_match", "admin"))
    data = api.get(f"/api/efactura/incoming/{bill.pk}/match/").json()
    assert data["partner"] == vendor.id and data["supplier"] is None
    assert {key: data["lines"][0][key] for key in ("line", "product", "state", "reason")} == {"line": row.id, "product": None, "state": "none", "reason": ""}
    assert data["lines"][0]["draft"]["name"] == "Scaun de birou ergonomic"
    listed = next(entry for entry in api.get("/api/efactura/incoming/").json() if entry["id"] == bill.pk)
    assert (listed["known_lines"], listed["partner"]) == (0, vendor.id)


@pytest.mark.django_db
def test_supplier_codes_list_marks_the_links_that_do_not_fit(vendor):
    Link = SupplierProduct
    keyboard = Product.objects.create(code="PRO.009001", name="Keyboard Acer OAK930, Wireless, Black")
    monitor = Product.objects.create(code="PRO.009002", name='Monitor 27" BenQ GW2790P, IPS, Black')
    wrong = Link.objects.create(partner=vendor, code="3", name="Dell Pro 24 AIO QC24250 Black", product=keyboard)
    right = Link.objects.create(partner=vendor, code="7", name='27" BenQ GW2790P, Black, IPS', product=monitor)
    rows = {row["id"]: row for row in api_for(user_with_role("contabil", "accountant")).get("/api/supplier-products/").data}
    assert rows[wrong.id]["doubtful"] is True and rows[right.id]["doubtful"] is False


def test_refused_proposal_is_not_proposed_again(bill, vendor):
    wrong = item("PRO.009101", "Mouse Logitech M185 Wireless, Grey")
    row = line(bill, "1", "Logitech Wireless Mouse M190 Grey")
    assert states(bill)[row.id] == ("proposed", wrong.id) or wrong.id in [c["product"] for c in matching.for_invoice(bill)["lines"][0]["candidates"]]
    api = api_for(user_with_role("contabil", "accountant"))
    assert api.post(f"/api/efactura/incoming/{bill.id}/refuse/", {"line": row.id, "product": wrong.id}, format="json").status_code == 200
    found = matching.for_invoice(bill)["lines"][0]
    assert found["product"] != wrong.id and wrong.id not in [c["product"] for c in found["candidates"]]
    # Acelasi articol pe alta factura a aceluiasi furnizor: refuzul ramane.
    other = IncomingInvoice.objects.create(
        company=bill.company, seria="EBB", number="8", issued_on=D1, supplier_idno=bill.supplier_idno, supplier_name="Furnizor SRL",
        total=Decimal("120"), vat_total=Decimal("20"), xml="<x/>",
    )
    line(other, "4", "Logitech Wireless Mouse M190 Grey")
    assert matching.for_invoice(other)["lines"][0]["product"] != wrong.id
