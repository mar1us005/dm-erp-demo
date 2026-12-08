"""Fluxul de lucru al intrarii si al facturii: operatorul le trimite la depozit, depozitarul scaneaza seriile,
operatorul le inregistreaza, iar documentul e finalizat cand are numarul facturii si a ajuns in 1C.

Starile ciornei se tin in Document.flow; „Înregistrat” si „Finalizat” se deduc din document, e-Factura si 1C.
"""
from core.exceptions import BusinessError
from core.models import AuditEntry
from core.serials import clean

from .models import Document, LineSerial

FLOW_TYPES = ("receipt", "invoice")
WAREHOUSE, SCANNED = "warehouse", "scanned"
LABELS = {
    "draft": "Ciornă", WAREHOUSE: "La depozit", SCANNED: "Scanat", "posted": "Înregistrat", "done": "Finalizat",
}


def needs_scan(doc):
    """Documentul are produse cu evidenta pe serii, deci trece pe la depozit inainte de inregistrare."""
    return doc.doc_type in FLOW_TYPES and doc.lines.filter(product__tracks_serials=True).exists()


def _draft_in(doc, *flows):
    if doc.doc_type not in FLOW_TYPES:
        raise BusinessError("Doar intrarea și factura trec pe la depozit.")
    if doc.status != Document.DRAFT or doc.is_auto:
        raise BusinessError("Documentul este deja înregistrat.")
    if doc.flow not in flows:
        raise BusinessError(f"Documentul este în starea „{LABELS.get(doc.flow or 'draft')}”.")


def _move(doc, flow, action, user):
    doc.flow = flow
    doc.save(update_fields=["flow"])
    AuditEntry.objects.create(document=doc, action=action, label=str(doc), user=user)
    return doc


def send(doc, user=None):
    """Operatorul trimite ciorna la depozit, pentru scanarea seriilor."""
    _draft_in(doc, "")
    if not doc.lines.exists():
        raise BusinessError("Documentul nu are produse.")
    if not doc.warehouse_id:
        raise BusinessError("Alege depozitul înainte să trimiți documentul.")
    return _move(doc, WAREHOUSE, "to_warehouse", user)


def back(doc, user=None):
    """Documentul revine la operator, ca sa poata fi modificat."""
    _draft_in(doc, WAREHOUSE, SCANNED)
    return _move(doc, "", "from_warehouse", user)


def scan(doc, rows):
    """Depozitarul scrie seriile randurilor. Se schimba doar seriile, nimic altceva din document."""
    _draft_in(doc, WAREHOUSE)
    lines = {line.id: line for line in doc.lines.select_related("product")}
    for row in rows or []:
        line = lines.get(row.get("id"))
        if line is None:
            raise BusinessError("Rândul nu este al acestui document.")
        if not line.product.tracks_serials:
            raise BusinessError(f"{line.product.name} nu are evidență pe serii.")
        numbers = [number for number in (clean(n) for n in row.get("serials") or []) if number]
        if len(numbers) > line.qty:
            raise BusinessError(f"Sunt mai multe serii decât bucăți la {line.product.name}.")
        if len(set(numbers)) != len(numbers):
            raise BusinessError(f"Există serii repetate la {line.product.name}.")
        # Costul scris de operator pe o serie ramane cu seria, oricum o scaneaza depozitarul.
        costs = dict(line.line_serials.values_list("number", "cost"))
        line.line_serials.all().delete()
        LineSerial.objects.bulk_create(LineSerial(line=line, number=number[:100], cost=costs.get(number)) for number in numbers)
    return doc


def confirm(doc, user=None):
    """Depozitarul a terminat: toate seriile sunt scrise si corecte."""
    from stock import services as stock

    _draft_in(doc, WAREHOUSE)
    if doc.doc_type == "receipt":
        stock.validate_new_serials(doc)
    else:
        stock.validate_serials(doc)
    return _move(doc, SCANNED, "scanned", user)


def queue():
    """Documentele care asteapta la depozit, cele mai vechi primele."""
    return (
        Document.objects.filter(status=Document.DRAFT, flow=WAREHOUSE, doc_type__in=FLOW_TYPES)
        .select_related("partner", "warehouse").prefetch_related("lines__product", "lines__line_serials").order_by("date", "id")
    )


def stage(doc, in_1c=False, numbered=False):
    """Starea aratata pe document: cod, eticheta si, la cele inregistrate dar nefinalizate, ce se mai asteapta."""
    if doc.status == Document.DRAFT:
        code = doc.flow or "draft"
        return {"code": code, "label": LABELS[code], "waiting": ""}
    if doc.doc_type not in FLOW_TYPES:
        return {"code": "posted", "label": LABELS["posted"], "waiting": ""}
    # Pe contractul de numerar documentul ramane doar in DM: nu are e-Factura si nu pleaca in 1C.
    cash = bool(doc.contract_id and doc.contract.kind == "cash")
    manual = bool((doc.details or {}).get("onec_manual"))
    waiting = []
    if doc.doc_type == "invoice" and not (cash or numbered):
        waiting.append("numărul facturii (e-Factura)")
    if not (cash or in_1c or manual):
        waiting.append("introducerea în 1C")
    if waiting:
        return {"code": "posted", "label": LABELS["posted"], "waiting": "Așteaptă " + " și ".join(waiting) + "."}
    return {"code": "done", "label": LABELS["done"], "waiting": ""}
