"""In jurul unui document: istoricul lui, documentele legate si sabloanele din care se porneste unul nou."""
from accounts.models import SecuritySetting
from core.exceptions import BusinessError

from .models import Document
from .registry import get_handler

TEMPLATES = "doc_templates"
MAX_TEMPLATES = 60
ACTIONS = {
    "post": "Înregistrat", "unpost": "Înregistrare anulată", "protect": "Protejat", "copy": "Copiat", "derive": "Creat din alt document",
    "paid": "Marcat ca plătit", "unpaid": "Plată anulată", "to_warehouse": "Trimis la depozit",
    "from_warehouse": "Adus înapoi de la depozit", "scanned": "Scanare încheiată la depozit",
}


def _title(doc):
    try:
        return get_handler(doc.doc_type).title
    except KeyError:
        return doc.doc_type


def _row(doc, relation):
    return {
        "id": doc.pk, "doc_type": doc.doc_type, "title": _title(doc), "number": doc.number, "date": doc.date, "total": doc.total,
        "status": doc.status, "relation": relation,
    }


def _plain(value):
    """Numarul fara zerouri de coada si fara scriere cu exponent: 20, nu 2E+1."""
    return format(value.normalize(), "f")


def history(doc):
    """Ce s-a intamplat cu documentul si cine a facut: inregistrari, anulari, plati, drumul la depozit."""
    from core.models import AuditEntry

    rows = AuditEntry.objects.filter(document=doc).select_related("user").order_by("id")
    return [
        {"time": r.created_at, "user": r.user.username if r.user else "", "action": ACTIONS.get(r.action, r.label or r.action)}
        for r in rows
    ]


def chain(doc, allowed=None):
    """Lantul documentului: din ce a fost facut (pana la primul) si ce s-a facut din el (pe doua trepte).
    `allowed`: tipurile pe care le poate vedea cel care intreaba; None = toate."""
    rows = _chain(doc)
    return rows if allowed is None else [row for row in rows if row["doc_type"] in allowed]


def _chain(doc):
    rows, seen, parent = [], {doc.pk}, doc.source
    while parent is not None and parent.pk not in seen:
        seen.add(parent.pk)
        rows.insert(0, _row(parent, "source"))
        parent = parent.source
    for child in doc.derived.order_by("date", "id"):
        rows.append(_row(child, "derived"))
        rows.extend(_row(grand, "derived") for grand in child.derived.order_by("date", "id"))
    return rows


def related(doc, allowed=None):
    return {"history": history(doc), "chain": chain(doc, allowed)}


def templates(doc_types=None):
    rows = SecuritySetting.get(TEMPLATES) or []
    return [row for row in rows if doc_types is None or row["doc_type"] in doc_types]


def add_template(doc, name):
    """Sablonul tine tipul, partenerul si randurile; din el porneste o ciorna noua, cu data si numarul ei."""
    name = str(name or "").strip()[:60]
    if not name:
        raise BusinessError("Scrie numele șablonului.")
    rows = SecuritySetting.get(TEMPLATES) or []
    if any(row["name"].lower() == name.lower() and row["doc_type"] == doc.doc_type for row in rows):
        raise BusinessError("Există deja un șablon cu acest nume.")
    if len(rows) >= MAX_TEMPLATES:
        raise BusinessError("Sunt prea multe șabloane; șterge unul vechi.")
    lines = [
        {"product": line.product_id, "qty": _plain(line.qty), "price": _plain(line.price),
         "vat_rate": _plain(line.vat_rate), "discount": _plain(line.discount) if line.discount else "", "note": line.note,
         **({"role": line.role} if line.role else {})}
        for line in doc.lines.all()
    ]
    row = {
        "id": max([item["id"] for item in rows], default=0) + 1, "name": name, "doc_type": doc.doc_type, "partner": doc.partner_id,
        "contract": doc.contract_id, "warehouse": doc.warehouse_id, "note": doc.note, "lines": lines,
    }
    SecuritySetting.put(TEMPLATES, [*rows, row])
    return row


def remove_template(pk):
    rows = SecuritySetting.get(TEMPLATES) or []
    kept = [row for row in rows if row["id"] != pk]
    if len(kept) == len(rows):
        raise BusinessError("Șablonul nu mai există.")
    SecuritySetting.put(TEMPLATES, kept)


def sources(doc_type, q="", limit=40):
    """Documentele inregistrate din care se poate face un document de tipul cerut (returul dintr-o factura)."""
    from .registry import all_handlers

    bases = [handler.code for handler in all_handlers() if doc_type in handler.derives]
    docs = Document.objects.filter(doc_type__in=bases, status=Document.POSTED).select_related("partner").order_by("-date", "-id")
    q = (q or "").strip()
    if q:
        from django.db.models import Q

        docs = docs.filter(Q(number__icontains=q) | Q(partner__name__icontains=q))
    return [{**_row(doc, "source"), "partner_name": doc.partner.name if doc.partner else ""} for doc in docs[:limit]]

