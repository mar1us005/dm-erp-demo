"""Factura transportatorului sau a declarantului vamal din e-Factura devine cheltuiala pe intrarea marfii: un rand in
cheltuielile intrarii, suma fara TVA, pe agentul cu codul fiscal din factura. Legatura se citeste din randurile intrarii,
deci un rand sters in intrare elibereaza factura."""
from datetime import date
from decimal import Decimal

import pytest

from core.exceptions import BusinessError
from core.service import waiting
from documents.services import post_document
from efactura import costs
from efactura.models import IncomingInvoice, IncomingLine
from partners.models import Partner

from .conftest import D1
from .helpers import api_for, user_with_role


@pytest.fixture
def carrier(db):
    return Partner.objects.create(name="Transportator SRL", fiscal_code="1009600000001")


def carrier_invoice(company, number="1", name="Servicii de transport marfa", total="120", vat="20", issued=D1):
    incoming = IncomingInvoice.objects.create(
        company=company, seria="TRN", number=number, issued_on=issued, supplier_idno="1009600000001",
        supplier_name="TRANSPORTATOR SRL", total=Decimal(total), vat_total=Decimal(vat), xml="<x/>",
    )
    IncomingLine.objects.create(invoice=incoming, name=name, qty=1, price=Decimal(total) - Decimal(vat), vat_rate=20)
    return incoming


@pytest.fixture
def receipt(make_doc, vendor, product):
    return make_doc("receipt", vendor, D1, [(product, 2, "500")])


def test_kind_is_guessed_from_the_lines(company):
    assert costs.guess_kind(carrier_invoice(company)) == "transport"
    assert costs.guess_kind(carrier_invoice(company, "2", "Servicii de declarare vamala")) == "customs"
    assert costs.guess_kind(carrier_invoice(company, "3", "Comision")) == "other"


def test_link_adds_a_cost_row_without_vat(company, carrier, receipt):
    incoming = carrier_invoice(company)
    costs.link(incoming, receipt, "transport")
    receipt.refresh_from_db()
    assert receipt.details["costs"] == [
        {"kind": "transport", "partner": carrier.id, "amount": "100.00", "note": "e-Factura TRN 1", "incoming": incoming.id},
    ]
    assert costs.linked_receipts() == {incoming.id: receipt.id}


def test_the_cost_reaches_the_lots(company, carrier, receipt):
    costs.link(carrier_invoice(company), receipt, "transport")
    receipt.refresh_from_db()
    post_document(receipt)
    assert sum(lot.cost for lot in receipt.lot_set.all()) == Decimal("1100.00")


def test_other_rows_stay(company, carrier, receipt, vendor):
    receipt.details = {"costs": [{"kind": "customs", "partner": vendor.id, "amount": "5"}]}
    receipt.save()
    costs.link(carrier_invoice(company), receipt, "transport")
    receipt.refresh_from_db()
    assert [row["kind"] for row in receipt.details["costs"]] == ["customs", "transport"]


def test_posted_receipt_is_refused(company, carrier, receipt):
    post_document(receipt)
    with pytest.raises(BusinessError, match="anulează înregistrarea"):
        costs.link(carrier_invoice(company), receipt, "transport")


def test_unknown_carrier_is_refused(company, receipt):
    with pytest.raises(BusinessError, match="1009600000001"):
        costs.link(carrier_invoice(company), receipt, "transport")


def test_one_invoice_one_receipt(company, carrier, receipt, make_doc, vendor, product):
    incoming = carrier_invoice(company)
    costs.link(incoming, receipt, "transport")
    other = make_doc("receipt", vendor, D1, [(product, 1, "10")])
    with pytest.raises(BusinessError, match="deja"):
        costs.link(incoming, other, "transport")


def test_goods_invoice_cannot_be_a_cost(company, carrier, receipt, make_doc, vendor, product):
    incoming = carrier_invoice(company)
    incoming.receipt = make_doc("receipt", vendor, D1, [(product, 1, "10")])
    incoming.save()
    with pytest.raises(BusinessError, match="intrare"):
        costs.link(incoming, receipt, "transport")


def test_unlink_removes_only_its_row(company, carrier, receipt, vendor):
    receipt.details = {"costs": [{"kind": "customs", "partner": vendor.id, "amount": "5"}]}
    receipt.save()
    incoming = carrier_invoice(company)
    costs.link(incoming, receipt, "transport")
    costs.unlink(incoming)
    receipt.refresh_from_db()
    assert receipt.details["costs"] == [{"kind": "customs", "partner": vendor.id, "amount": "5.00"}]
    assert costs.linked_receipts() == {}


def test_row_deleted_in_the_receipt_frees_the_invoice(company, carrier, receipt):
    incoming = carrier_invoice(company)
    costs.link(incoming, receipt, "transport")
    receipt.details = {}
    receipt.save()
    assert costs.linked_receipts() == {}


def test_targets_are_receipts_near_the_invoice_date(company, carrier, receipt, make_doc, vendor, product):
    far = make_doc("receipt", vendor, date(2025, 1, 1), [(product, 1, "10")])
    make_doc("invoice", vendor, D1, [(product, 1, "10")])
    found = costs.targets(carrier_invoice(company))
    ids = [row["id"] for row in found]
    assert receipt.id in ids and far.id not in ids
    row = found[0]
    assert row["editable"] is True and row["partner"] == vendor.name
    assert row["total"] == Decimal("1000.00")  # ciorna: valoarea din randuri


def test_linked_invoice_no_longer_waits(company, carrier, receipt):
    user = user_with_role("sef", "admin")
    incoming = carrier_invoice(company)
    assert waiting(user)["incoming"] == 1
    costs.link(incoming, receipt, "transport")
    assert waiting(user)["incoming"] == 0


def test_api_link_and_unlink(company, carrier, receipt):
    api = api_for(user_with_role("sef", "admin"))
    incoming = carrier_invoice(company)
    listed = api.get(f"/api/efactura/incoming/{incoming.id}/cost-targets/").json()
    assert listed["kind"] == "transport" and listed["amount"] == "100.00" and listed["partner"] == carrier.id
    assert api.post(f"/api/efactura/incoming/{incoming.id}/cost/", {"receipt": receipt.id, "kind": "transport"}, format="json").status_code == 200
    rows = api.get("/api/efactura/incoming/").json()
    assert next(row for row in rows if row["id"] == incoming.id)["cost_of"] == receipt.id
    assert api.post(f"/api/efactura/incoming/{incoming.id}/uncost/", format="json").status_code == 200
    receipt.refresh_from_db()
    assert receipt.details.get("costs", []) == []


def test_operator_links_only_on_receipts_of_today(company, carrier, receipt):
    api = api_for(user_with_role("vanzator", "operator"))
    incoming = carrier_invoice(company)
    answer = api.post(f"/api/efactura/incoming/{incoming.id}/cost/", {"receipt": receipt.id, "kind": "transport"}, format="json")
    assert answer.status_code in (400, 403)
    receipt.refresh_from_db()
    assert not receipt.details.get("costs")


def test_saved_document_cannot_invent_the_link(company, carrier, receipt):
    """Legatura cu factura o pune doar „Este cheltuială pe o intrare”; salvarea intrarii pastreaza doar ce exista."""
    incoming = carrier_invoice(company)
    api = api_for(user_with_role("sef", "admin"))
    row = {"kind": "transport", "partner": carrier.id, "amount": "5", "incoming": incoming.id}
    api.patch(f"/api/documents/{receipt.id}/", {"details": {"costs": [row]}}, format="json")
    receipt.refresh_from_db()
    assert "incoming" not in receipt.details["costs"][0]
    assert costs.linked_receipts() == {}


def test_saved_document_keeps_an_existing_link(company, carrier, receipt):
    incoming = carrier_invoice(company)
    costs.link(incoming, receipt, "transport")
    receipt.refresh_from_db()
    rows = [{**receipt.details["costs"][0], "amount": "90"}]
    api = api_for(user_with_role("sef", "admin"))
    api.patch(f"/api/documents/{receipt.id}/", {"details": {"costs": rows}}, format="json")
    assert costs.linked_receipts() == {incoming.id: receipt.id}


def test_hint_for_a_transport_invoice(company):
    assert costs.hint(carrier_invoice(company)) == "transport"


def test_no_hint_for_goods(company):
    assert costs.hint(carrier_invoice(company, "5", "Notebook HP 250 G9")) is None


def test_no_hint_when_lines_are_known_products(company, product):
    incoming = carrier_invoice(company)
    incoming.lines.update(product=product)
    assert costs.hint(incoming) is None


def test_supplier_linked_before_is_recognised_by_its_previous_kind(company, carrier, receipt):
    first = carrier_invoice(company, "1", "Comision")
    costs.link(first, receipt, "customs")
    later = carrier_invoice(company, "2", "Comision")
    assert costs.hint(later, costs.previous_kinds()) == "customs"


def test_list_carries_the_hint(company, carrier):
    carrier_invoice(company)
    api = api_for(user_with_role("sef", "admin"))
    row = api.get("/api/efactura/incoming/").json()[0]
    assert row["cost_hint"] == "transport"


def test_targets_kind_follows_the_supplier_history(company, carrier, receipt):
    costs.link(carrier_invoice(company, "1", "Comision"), receipt, "customs")
    api = api_for(user_with_role("sef", "admin"))
    later = carrier_invoice(company, "2", "Comision")
    assert api.get(f"/api/efactura/incoming/{later.id}/cost-targets/").json()["kind"] == "customs"


def test_storekeeper_cannot_link(company, carrier, receipt):
    api = api_for(user_with_role("depozit", "storekeeper"))
    incoming = carrier_invoice(company)
    answer = api.post(f"/api/efactura/incoming/{incoming.id}/cost/", {"receipt": receipt.id, "kind": "transport"}, format="json")
    assert answer.status_code == 403
