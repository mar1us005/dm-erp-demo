"""Meniul Documente: istoricul si lantul unui document, sabloanele si documentele din care se face un retur."""
from decimal import Decimal

import pytest
from django.utils import timezone

from catalog.models import Product
from core.models import AuditEntry
from documents.models import Document, DocumentLine
from partners.models import Partner

from .helpers import api_for, user_with_role


@pytest.fixture
def admin(db):
    return user_with_role("sef", "admin")


def _doc(company, doc_type, **more):
    return Document.objects.create(company=company, doc_type=doc_type, date=timezone.localdate(), **more)


def test_document_shows_its_history_and_chain(admin, company):
    offer = _doc(company, "offer", number="OF-1", status=Document.POSTED)
    invoice = _doc(company, "invoice", number="FAC-1", status=Document.POSTED, source=offer)
    back = _doc(company, "client_return", number="RET-1", source=invoice)
    AuditEntry.objects.create(document=invoice, action="post", label="FAC-1", user=admin)
    AuditEntry.objects.create(document=invoice, action="paid", label="FAC-1", user=admin)
    data = api_for(admin).get(f"/api/documents/{invoice.pk}/related/").data
    assert [(row["action"], row["user"]) for row in data["history"]] == [("Înregistrat", "sef"), ("Marcat ca plătit", "sef")]
    assert [(row["number"], row["relation"]) for row in data["chain"]] == [("OF-1", "source"), ("RET-1", "derived")]
    # De la oferta se vede tot lantul, pe doua trepte.
    below = api_for(admin).get(f"/api/documents/{offer.pk}/related/").data["chain"]
    assert [row["number"] for row in below] == ["FAC-1", "RET-1"] and back.pk == below[1]["id"]


def test_templates_are_saved_listed_and_removed(admin, company):
    client = Partner.objects.create(name="Client SRL")
    laptop = Product.objects.create(code="L1", name="Laptop")
    doc = _doc(company, "invoice", partner=client, note="lunar")
    DocumentLine.objects.create(document=doc, product=laptop, qty=Decimal("2"), price=Decimal("100.50"), vat_rate=Decimal("20"))
    api = api_for(admin)
    made = api.post(f"/api/documents/{doc.pk}/template/", {"name": " Abonament lunar "}, format="json")
    assert made.status_code == 201 and made.data["name"] == "Abonament lunar" and made.data["partner"] == client.pk
    assert made.data["lines"] == [{"product": laptop.pk, "qty": "2", "price": "100.5", "vat_rate": "20", "discount": "", "note": ""}]
    assert api.post(f"/api/documents/{doc.pk}/template/", {"name": "abonament LUNAR"}, format="json").status_code == 400
    assert api.post(f"/api/documents/{doc.pk}/template/", {"name": ""}, format="json").status_code == 400
    assert [row["name"] for row in api.get("/api/document-templates/").data] == ["Abonament lunar"]
    # Cine nu poate face facturi nu vede si nu sterge sablonul de factura.
    keeper = api_for(user_with_role("dan", "storekeeper"))
    assert keeper.get("/api/document-templates/").data == []
    assert keeper.delete(f"/api/document-templates/{made.data['id']}/").status_code == 403
    assert api.delete(f"/api/document-templates/{made.data['id']}/").status_code == 204
    assert api.delete(f"/api/document-templates/{made.data['id']}/").status_code == 400


def test_return_is_started_from_a_posted_invoice(admin, company):
    client = Partner.objects.create(name="Client SRL")
    _doc(company, "invoice", number="FAC-1", status=Document.POSTED, partner=client)
    _doc(company, "invoice", number="FAC-2", partner=client)
    _doc(company, "receipt", number="INT-1", status=Document.POSTED)
    api = api_for(admin)
    rows = api.get("/api/document-sources/?doc_type=client_return").data
    assert [(row["number"], row["partner_name"]) for row in rows] == [("FAC-1", "Client SRL")]
    assert api.get("/api/document-sources/?doc_type=client_return&q=altul").data == []
    assert [row["number"] for row in api.get("/api/document-sources/?doc_type=vendor_return").data] == ["INT-1"]
    keeper = api_for(user_with_role("dan", "storekeeper"))
    assert keeper.get("/api/document-sources/?doc_type=client_return").status_code == 403


def test_journal_finds_documents_by_product_or_serial(admin, company):
    from documents.models import LineSerial

    laptop = Product.objects.create(code="LAP-1", name="Laptop")
    mouse = Product.objects.create(code="M-2", name="Mouse")
    first = _doc(company, "invoice", number="FAC-1")
    line = DocumentLine.objects.create(document=first, product=laptop, qty=Decimal("1"), price=Decimal("10"))
    LineSerial.objects.create(line=line, number="SN-778899")
    DocumentLine.objects.create(document=first, product=laptop, qty=Decimal("1"), price=Decimal("10"))
    second = _doc(company, "invoice", number="FAC-2")
    DocumentLine.objects.create(document=second, product=mouse, qty=Decimal("1"), price=Decimal("5"))
    api = api_for(admin)
    numbers = lambda query: [row["number"] for row in api.get(f"/api/documents/?item={query}").data]  # noqa: E731
    assert numbers("lap") == ["FAC-1"]
    assert numbers("7788") == ["FAC-1"]
    assert numbers("mouse") == ["FAC-2"]
    assert numbers("nimic") == []


def test_related_chain_hides_types_outside_the_role(company):
    """Vanzatorul vede factura lui, dar nu si intrarea de marfa din care a fost facuta (cost, furnizor)."""
    receipt = _doc(company, "receipt", number="INT-1", status=Document.POSTED)
    invoice = _doc(company, "invoice", number="FAC-1", status=Document.POSTED, source=receipt)
    _doc(company, "client_return", number="RET-1", source=invoice)
    seller = api_for(user_with_role("vio", "seller"))
    chain = seller.get(f"/api/documents/{invoice.pk}/related/").data["chain"]
    assert [row["number"] for row in chain] == ["RET-1"]
    full = api_for(user_with_role("sef", "admin")).get(f"/api/documents/{invoice.pk}/related/").data["chain"]
    assert [row["number"] for row in full] == ["INT-1", "RET-1"]
