"""Fluxul de lucru: operatorul trimite la depozit, depozitarul scaneaza, documentul se inregistreaza si se finalizeaza
cand are numarul facturii si a ajuns in 1C. Plus cele trei roluri si cheltuiala aditionala a facturii."""
from decimal import Decimal

import pytest
from django.utils import timezone

from core.exceptions import BusinessError
from documents import flow
from documents.models import Document, DocumentLine, LineSerial
from documents.services import post_document, unpost_document
from settlements.services import partner_balance

from .conftest import D1
from .helpers import api_for, user_with_role


@pytest.fixture
def tracked(product):
    product.tracks_serials = True
    product.save()
    return product


def receipt_body(company, warehouse, vendor, product, day=None, **extra):
    return {
        "company": company.id, "doc_type": "receipt", "date": str(day or timezone.localdate()), "partner": vendor.id,
        "warehouse": warehouse.id, "lines": [{"product": product.id, "qty": "2", "price": "120", "vat_rate": "20"}], **extra,
    }


def test_document_goes_to_the_warehouse_gets_scanned_and_is_posted(company, warehouse, vendor, tracked):
    operator = api_for(user_with_role("oana", "operator"))
    keeper = api_for(user_with_role("dan", "storekeeper"))
    created = operator.post("/api/documents/", receipt_body(company, warehouse, vendor, tracked), format="json")
    assert created.status_code == 201, created.data
    doc_id = created.data["id"]
    assert created.data["stage"]["label"] == "Ciornă"
    # Fara depozit nu se inregistreaza.
    assert operator.post(f"/api/documents/{doc_id}/post/").status_code == 400
    sent = operator.post(f"/api/documents/{doc_id}/to-warehouse/")
    assert sent.data["stage"]["code"] == "warehouse"
    # La depozit operatorul nu mai modifica documentul.
    assert operator.put(f"/api/documents/{doc_id}/", receipt_body(company, warehouse, vendor, tracked), format="json").status_code == 400

    queue = keeper.get("/api/warehouse/queue/").data
    assert [row["id"] for row in queue] == [doc_id]
    assert "price" not in queue[0]["lines"][0] and "total" not in queue[0]
    line_id = queue[0]["lines"][0]["id"]
    # Depozitarul nu poate termina fara toate seriile.
    assert keeper.post(f"/api/warehouse/queue/{doc_id}/confirm/", {"lines": [{"id": line_id, "serials": ["SN1"]}]}, format="json").status_code == 400
    done = keeper.post(f"/api/warehouse/queue/{doc_id}/confirm/", {"lines": [{"id": line_id, "serials": ["SN1", "SN2"]}]}, format="json")
    assert done.status_code == 200, done.data
    assert keeper.get("/api/warehouse/queue/").data == []

    posted = operator.post(f"/api/documents/{doc_id}/post/")
    assert posted.status_code == 200, posted.data
    assert posted.data["stage"] == {"code": "posted", "label": "Înregistrat", "waiting": "Așteaptă introducerea în 1C."}
    marked = operator.post(f"/api/documents/{doc_id}/in-1c/", {"value": True}, format="json")
    assert marked.data["stage"]["label"] == "Finalizat"


def test_storekeeper_sees_only_the_scan_queue(company, warehouse, vendor, tracked):
    keeper = api_for(user_with_role("dan", "storekeeper"))
    assert keeper.get("/api/documents/").data == []
    assert keeper.post("/api/documents/", receipt_body(company, warehouse, vendor, tracked), format="json").status_code == 403
    assert keeper.get("/api/accounting-schemes/").status_code == 200  # doar citire; schimbarea ramane a adminului
    assert keeper.put("/api/accounting-schemes/", [], format="json").status_code == 400


def test_operator_works_only_with_today_and_cannot_reach_settings(company, warehouse, vendor, product):
    operator = api_for(user_with_role("oana", "operator"))
    assert operator.post("/api/documents/", receipt_body(company, warehouse, vendor, product, day=D1), format="json").status_code == 400
    assert operator.get("/api/users/").status_code == 403
    assert operator.put("/api/accounting-schemes/", [{"name": "X", "supplier": "521.1", "debit": "217.1", "vat": "534.2"}], format="json").status_code == 400


def test_operator_unposts_only_own_documents_of_the_day(company, warehouse, vendor, product):
    oana = user_with_role("oana", "operator")
    operator = api_for(oana)
    doc_id = operator.post("/api/documents/", receipt_body(company, warehouse, vendor, product), format="json").data["id"]
    assert operator.post(f"/api/documents/{doc_id}/post/").status_code == 200
    other = api_for(user_with_role("ion", "operator"))
    assert other.post(f"/api/documents/{doc_id}/unpost/").status_code == 400
    assert operator.post(f"/api/documents/{doc_id}/unpost/").status_code == 200


def test_only_three_roles_can_be_assigned(db):
    admin = api_for(user_with_role("ana", "admin"))
    assert [row["code"] for row in admin.get("/api/roles/").data] == ["admin", "operator", "storekeeper"]


def test_stage_of_an_invoice_needs_the_number_and_1c(make_doc, vendor, client, product):
    post_document(make_doc("receipt", vendor, D1, [(product, "2", "10")]))
    sale = make_doc("invoice", client, D1, [(product, "1", "20")])
    post_document(sale)
    assert flow.stage(sale)["waiting"] == "Așteaptă numărul facturii (e-Factura) și introducerea în 1C."
    assert flow.stage(sale, numbered=True)["waiting"] == "Așteaptă introducerea în 1C."
    assert flow.stage(sale, numbered=True, in_1c=True)["label"] == "Finalizat"


def test_cash_contract_document_is_done_when_posted(make_doc, vendor, client, product):
    from partners.models import Contract

    post_document(make_doc("receipt", vendor, D1, [(product, "2", "10")]))
    sale = make_doc("invoice", client, D1, [(product, "1", "20")])
    sale.contract = Contract.objects.create(partner=client, name="Cash", kind="cash")
    sale.save()
    post_document(sale)
    assert flow.stage(sale)["label"] == "Finalizat"


def test_unposting_returns_the_document_to_the_operator(company, warehouse, make_doc, vendor, tracked):
    doc = make_doc("receipt", vendor, D1, [(tracked, "1", "10")])
    flow.send(doc)
    flow.scan(doc, [{"id": doc.lines.get().id, "serials": ["SN7"]}])
    flow.confirm(doc)
    post_document(doc)
    unpost_document(doc)
    doc.refresh_from_db()
    assert (doc.status, doc.flow) == ("draft", "")


def test_scan_changes_only_serials_and_refuses_too_many(make_doc, vendor, tracked):
    doc = make_doc("receipt", vendor, D1, [(tracked, "1", "10")])
    flow.send(doc)
    line = doc.lines.get()
    with pytest.raises(BusinessError):
        flow.scan(doc, [{"id": line.id, "serials": ["A1", "A2"]}])
    flow.scan(doc, [{"id": line.id, "serials": ["A1"]}])
    assert list(LineSerial.objects.filter(line=line).values_list("number", flat=True)) == ["A1"]
    assert DocumentLine.objects.get(pk=line.pk).price == Decimal("10")


# Cheltuiala aditionala a facturii devine datorie catre agentul ales.


def test_invoice_expense_becomes_a_debt_and_disappears_on_unpost(make_doc, vendor, client, product):
    from partners.models import Partner

    agent = Partner.objects.create(name="Curier SRL")
    post_document(make_doc("receipt", vendor, D1, [(product, "2", "10")]))
    sale = make_doc("invoice", client, D1, [(product, "1", "100")])
    sale.details = {"exp_partner": agent.id, "exp_amount": "30.00", "exp_currency": "MDL", "exp_note": "livrare"}
    sale.save()
    post_document(sale)
    expense = Document.objects.get(doc_type="sale_expense")
    assert (expense.partner, expense.total, expense.source, expense.is_auto) == (agent, Decimal("30.00"), sale, True)
    assert partner_balance(agent) == Decimal("-30.00")  # noi ii datoram
    unpost_document(sale)
    assert not Document.objects.filter(doc_type="sale_expense").exists()
    assert partner_balance(agent) == Decimal("0")


def test_invoice_expense_in_currency_uses_the_manual_rate(make_doc, vendor, client, product):
    from partners.models import Partner

    agent = Partner.objects.create(name="Curier SRL")
    post_document(make_doc("receipt", vendor, D1, [(product, "2", "10")]))
    sale = make_doc("invoice", client, D1, [(product, "1", "100")])
    sale.details = {"exp_partner": agent.id, "exp_amount": "10.00", "exp_currency": "USD", "exp_rate": "18.5000", "exp_rate_manual": True}
    sale.save()
    post_document(sale)
    expense = Document.objects.get(doc_type="sale_expense")
    assert (expense.total, expense.amount_currency, expense.rate) == (Decimal("185.00"), Decimal("10.00"), Decimal("18.5000"))


def test_unpaying_an_invoice_keeps_its_expense(make_doc, vendor, client, product, company):
    from cash.models import MoneyAccount
    from documents.services import mark_paid, unmark_paid
    from partners.models import Partner

    MoneyAccount.objects.get_or_create(company=company, name="Casa", defaults={"kind": "cash", "is_default": True})
    agent = Partner.objects.create(name="Curier SRL")
    post_document(make_doc("receipt", vendor, D1, [(product, "2", "10")]))
    sale = make_doc("invoice", client, D1, [(product, "1", "100")])
    sale.details = {"exp_partner": agent.id, "exp_amount": "30.00"}
    sale.save()
    post_document(sale)
    mark_paid(sale)
    unmark_paid(sale)
    assert Document.objects.filter(doc_type="sale_expense", status="posted").count() == 1


def test_invoice_in_currency_keeps_sums_in_lei(make_doc, vendor, client, product):
    from insights.models import CurrencyRate

    CurrencyRate.objects.create(code="USD", date=D1, rate=Decimal("18.0000"))
    post_document(make_doc("receipt", vendor, D1, [(product, "2", "10")]))
    sale = make_doc("invoice", client, D1, [(product, "1", "120", "20")])
    sale.currency = "USD"
    sale.save()
    post_document(sale)
    sale.refresh_from_db()
    assert (sale.total, sale.amount_currency, sale.vat_total) == (Decimal("2160.00"), Decimal("120.00"), Decimal("360.00"))
    assert partner_balance(client) == Decimal("2160.00")
