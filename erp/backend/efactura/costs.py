"""Factura transportatorului sau a declarantului vamal, primita in e-Factura, devine cheltuiala pe intrarea marfii:
un rand in cheltuielile intrarii („Дополнительные расходы” in 1C), suma fara TVA, pe agentul cu codul fiscal din
factura. Legatura sta doar in randul intrarii (cheia „incoming”), deci un rand sters in intrare elibereaza factura."""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Sum

from core.exceptions import BusinessError
from documents.details import clean_costs
from documents.models import Document
from partners.models import Partner

from .models import IncomingInvoice

# Cuvintele din randurile facturii dupa care se ghiceste felul cheltuielii.
KEYWORDS = (
    ("customs", ("vam", "тамож", "declar", "декл", "broker", "брокер", "customs")),
    ("transport", ("transp", "достав", "livrar", "перев", "curier", "курьер", "expedi", "freight", "cargo", "delivery")),
)
# Intrarile cautate in jurul datei facturii: marfa vine de obicei inaintea facturii de transport.
DAYS_BEFORE, DAYS_AFTER = 45, 10


def guess_kind(incoming):
    text = " ".join(line.name for line in incoming.lines.all()).lower()
    for kind, words in KEYWORDS:
        if any(word in text for word in words):
            return kind
    return "other"


def amount_of(incoming):
    """Cheltuiala intra in cost fara TVA; TVA-ul facturii se deduce separat, ca la contabil."""
    return (incoming.total - incoming.vat_total).quantize(Decimal("0.01"))


def note_of(incoming):
    return f"e-Factura {incoming.seria} {incoming.number}"[:50]


def _cost_rows():
    """(factura primita, intrarea, felul) pentru fiecare rand de cheltuiala venit din e-Factura."""
    rows = Document.objects.filter(doc_type="receipt", details__icontains='"incoming"').values_list("id", "details")
    for doc_id, details in rows:
        for row in (details or {}).get("costs", []):
            if row.get("incoming"):
                yield int(row["incoming"]), doc_id, row.get("kind", "other")


def previous_kinds():
    """{cod fiscal: felul} pentru furnizorii ale caror facturi au fost deja legate ca cheltuieli (ultimul fel)."""
    found = {}
    rows = list(_cost_rows())
    idnos = dict(IncomingInvoice.objects.filter(id__in=[row[0] for row in rows]).values_list("id", "supplier_idno"))
    for incoming_id, _doc, kind in rows:
        if incoming_id in idnos:
            found[idnos[incoming_id]] = kind
    return found


def hint(incoming, previous=None):
    """Felul cheltuielii, daca factura pare de transport sau de vama; None daca pare marfa sau e deja rezolvata.
    Semnele: furnizorul a mai avut facturi legate ca cheltuieli sau randurile vorbesc de transport, vama."""
    if incoming.receipt_id:
        return None
    lines = list(incoming.lines.all())
    if any(line.product_id for line in lines):
        return None  # randurile au produse din nomenclator: e marfa
    known = (previous if previous is not None else previous_kinds()).get(incoming.supplier_idno)
    if known:
        return known
    kind = guess_kind(incoming)
    return kind if kind != "other" else None


def linked_receipts():
    """{factura primita: intrarea} pentru facturile legate ca cheltuieli, citite din randurile intrarilor."""
    return {incoming_id: doc_id for incoming_id, doc_id, _kind in _cost_rows()}


def partner_of(incoming):
    partner = Partner.objects.filter(fiscal_code=incoming.supplier_idno).first()
    if partner is None:
        raise BusinessError(f"Adaugă în agenți firma cu codul fiscal {incoming.supplier_idno}: cheltuiala devine datorie către ea.")
    return partner


def targets(incoming, limit=30):
    """Intrarile care pot primi cheltuiala: din jurul datei facturii, cele mai apropiate primele, ciornele inainte."""
    day = incoming.issued_on
    docs = Document.objects.filter(company=incoming.company, doc_type="receipt").select_related("partner")
    if day:
        docs = docs.filter(date__gte=day - timedelta(days=DAYS_BEFORE), date__lte=day + timedelta(days=DAYS_AFTER))
    # Ciorna nu are inca totalul socotit: valoarea marfii se ia din randuri, ca omul sa recunoasca intrarea.
    docs = list(docs.annotate(goods=Sum(F("lines__qty") * F("lines__price"))).order_by("-date", "-id")[:200])
    if day:
        docs.sort(key=lambda doc: (doc.status != Document.DRAFT, abs((doc.date - day).days), -doc.id))
    return [
        {
            "id": doc.id, "number": doc.number, "date": doc.date, "partner": doc.partner.name if doc.partner else "",
            "total": doc.total or (doc.goods or Decimal("0")).quantize(Decimal("0.01")),
            "status": doc.status, "editable": doc.status == Document.DRAFT,
            "costs": len((doc.details or {}).get("costs", [])),
        }
        for doc in docs[:limit]
    ]


@transaction.atomic
def link(incoming, receipt, kind):
    # Doua legari deodata ale aceleiasi facturi se asteapta una pe alta: verificarea de mai jos vede rezultatul primei.
    incoming = IncomingInvoice.objects.select_for_update().get(pk=incoming.pk)
    if incoming.receipt_id:
        raise BusinessError("Din această factură s-a creat o intrare de marfă; nu poate fi și cheltuială.")
    if receipt.doc_type != "receipt" or receipt.company_id != incoming.company_id:
        raise BusinessError("Cheltuiala se leagă doar de o intrare a aceleiași firme.")
    existing = linked_receipts().get(incoming.id)
    if existing:
        raise BusinessError("Factura este deja cheltuială pe altă intrare. Dezleag-o întâi.")
    receipt = Document.objects.select_for_update().get(pk=receipt.pk)
    if receipt.status != Document.DRAFT:
        raise BusinessError("Intrarea este înregistrată: anulează înregistrarea, leagă factura, apoi înregistreaz-o din nou.")
    partner = partner_of(incoming)
    row = {"kind": kind, "partner": partner.id, "amount": str(amount_of(incoming)), "note": note_of(incoming), "incoming": incoming.id}
    details = dict(receipt.details or {})
    details["costs"] = clean_costs([*details.get("costs", []), row])
    receipt.details = details
    receipt.save(update_fields=["details"])
    return receipt


@transaction.atomic
def unlink(incoming):
    incoming = IncomingInvoice.objects.select_for_update().get(pk=incoming.pk)
    receipt_id = linked_receipts().get(incoming.id)
    if receipt_id is None:
        return None
    receipt = Document.objects.select_for_update().get(pk=receipt_id)
    if receipt.status != Document.DRAFT:
        raise BusinessError("Intrarea este înregistrată: anulează înregistrarea, apoi dezleagă factura.")
    details = dict(receipt.details or {})
    details["costs"] = [row for row in details.get("costs", []) if row.get("incoming") != incoming.id]
    if not details["costs"]:
        details.pop("costs")
    receipt.details = details
    receipt.save(update_fields=["details"])
    return receipt
