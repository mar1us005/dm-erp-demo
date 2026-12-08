"""Cautarea rapida (Ctrl+K): produse, serii, parteneri si documente, dupa ce vede rolul."""
from api.access import can_view, role_of, writable_documents
from catalog.models import Product
from core.fuzzy import rank
from documents.models import Document
from partners.models import Partner
from stock.models import SerialNumber

LIMIT = 6


def search(user, text):
    text = (text or "").strip()
    result = {"products": [], "serials": [], "partners": [], "documents": []}
    role = role_of(user)
    if len(text) < 2 or role is None:
        return result
    # Produsele si partenerii, cu greseli iertate (core.fuzzy): lista e mica, se ordoneaza aici.
    products = Product.objects.order_by("code").values("id", "code", "name", "barcode")
    ranked = rank(products, text, ("code", "name", "barcode"))[:LIMIT]
    result["products"] = [{"id": p["id"], "code": p["code"], "name": p["name"]} for p in ranked]
    serials = SerialNumber.objects.filter(number__icontains=text).select_related("product")[:LIMIT]
    result["serials"] = [{"id": s.id, "number": s.number, "product": s.product.name} for s in serials]
    if can_view(user, "partners"):
        partners = Partner.objects.order_by("name").values("id", "name", "fiscal_code")
        result["partners"] = [dict(p) for p in rank(partners, text, ("name", "fiscal_code"))[:LIMIT]]
    # Acelasi filtru ca in jurnal: rolul vede doar tipurile de documente cu care lucreaza.
    documents = Document.objects.filter(number__icontains=text).select_related("partner").order_by("-date")
    if not role.sees_all:
        documents = documents.filter(doc_type__in=writable_documents(user))
    result["documents"] = [
        {"id": d.id, "doc_type": d.doc_type, "number": d.number, "date": d.date, "partner": d.partner.name if d.partner else ""}
        for d in documents[:LIMIT]
    ]
    return result
