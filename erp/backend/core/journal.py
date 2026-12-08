"""Jurnalul unic: schimbarile, conectarile, documentele, inventarierea, 1C si e-Factura, intr-o singura lista."""
from django.db.models import Q

from accounts.models import ChangeEntry, LoginEvent

SOURCES = {
    "change": "Modificări",
    "login": "Conectări",
    "document": "Documente",
    "count": "Inventariere",
    "onec": "1C",
    "efactura": "e-Factura",
}
ACTIONS = {
    "create": "A creat", "update": "A modificat", "delete": "A șters", "password": "Parolă", "2fa": "Doi pași", "logout": "Deconectare",
    "check": "A verificat",
}
DOCUMENT_ACTIONS = {
    "post": "Document înregistrat", "unpost": "Înregistrare anulată", "protect": "Document protejat", "copy": "Document copiat",
    "derive": "Document creat din altul", "paid": "Marcat ca plătit", "unpaid": "Plată anulată", "to_warehouse": "Trimis la depozit",
    "from_warehouse": "Adus înapoi de la depozit", "scanned": "Scanare încheiată la depozit", "reset": "Resetare",
    "merge": "Parteneri uniți",
}
ONEC_ACTIONS = {
    "import": "Preluare din 1C", "push": "Trimitere în 1C", "sync": "Sincronizare nomenclator", "send": "Trimitere schimbări în 1C",
    "check": "Verificare noutăți", "bank_read": "Citire bancă din 1C", "bank_push": "Trimitere bancă în 1C",
    "bank_rules": "Preluare reguli bancă",
}
AGENT = "agentul 1C"


def _row(kind, pk, time, user="", obj="", text="", **extra):
    return {"id": f"{kind}-{pk}", "time": time, "kind": kind, "user": user, "object": obj, "text": text,
            "device": "", "ip": None, "changes": {}, "ok": True, **extra}


def _period(rows, field, date_from, date_to):
    if date_from:
        rows = rows.filter(**{f"{field}__date__gte": date_from})
    if date_to:
        rows = rows.filter(**{f"{field}__date__lte": date_to})
    return rows


def _changes(user, date_from, date_to, q, limit):
    rows = _period(ChangeEntry.objects.select_related("user"), "created_at", date_from, date_to)
    if user:
        rows = rows.filter(user__username=user)
    if q:
        rows = rows.filter(Q(title__icontains=q) | Q(model__icontains=q) | Q(object_id=q))
    return [
        _row("change", r.pk, r.created_at, r.user.username if r.user else "", f"{r.model}: {r.title}".rstrip(": "),
             ACTIONS.get(r.action, r.action), device=r.device, ip=r.ip, changes=r.changes,
             _doc=int(r.object_id) if r.model == "Document" and r.object_id.isdigit() else None)
        for r in rows[:limit]
    ]


def _logins(user, date_from, date_to, q, limit):
    rows = _period(LoginEvent.objects.all(), "created_at", date_from, date_to)
    if user:
        rows = rows.filter(username=user)
    if q:
        rows = rows.filter(Q(username__icontains=q) | Q(reason__icontains=q))
    return [
        _row("login", r.pk, r.created_at, r.username, "Cont",
             (f"Intrare în cont{f', {r.reason}' if r.reason else ''}" if r.ok else f"Intrare eșuată: {r.reason}"),
             device=r.device, ip=r.ip, ok=r.ok, user_agent=r.user_agent)
        for r in rows[:limit]
    ]


def _documents(user, date_from, date_to, q, limit):
    from core.models import AuditEntry

    rows = _period(AuditEntry.objects.select_related("user"), "created_at", date_from, date_to)
    if user:
        rows = rows.filter(user__username=user)
    if q:
        rows = rows.filter(label__icontains=q)
    return [
        _row("document", r.pk, r.created_at, r.user.username if r.user else "", r.label, DOCUMENT_ACTIONS.get(r.action, r.action),
             _doc=r.document_id)
        for r in rows[:limit]
    ]


def _counts(user, date_from, date_to, q, limit):
    from inventory.models import CountEvent

    rows = _period(CountEvent.objects.select_related("user", "session"), "created_at", date_from, date_to)
    if user:
        rows = rows.filter(user__username=user)
    if q:
        rows = rows.filter(Q(product__icontains=q) | Q(text__icontains=q) | Q(session__title__icontains=q))
    return [
        _row("count", r.pk, r.created_at, r.user.username if r.user else "",
             " · ".join(filter(None, [r.session.title, r.product])), r.text, device=r.device)
        for r in rows[:limit]
    ]


def _onec(user, date_from, date_to, q, limit):
    from sync1c.models import SyncJob

    if user and user != AGENT:
        return []
    # Verificarea automata din ora in ora nu aduce nimic nou in jurnal; ramane doar cand a esuat.
    rows = SyncJob.objects.exclude(action="check", state=SyncJob.DONE).exclude(state__in=(SyncJob.QUEUED, SyncJob.RUNNING))
    rows = _period(rows, "created_at", date_from, date_to)
    if q:
        rows = rows.filter(Q(message__icontains=q) | Q(action__icontains=q))
    return [
        _row("onec", r.pk, r.finished_at or r.created_at, AGENT, "1C",
             ONEC_ACTIONS.get(r.action, r.action) + (f": {r.message}" if r.message else ""), ok=r.state == SyncJob.DONE)
        for r in rows[:limit]
    ]


def _efactura(user, date_from, date_to, q, limit):
    from efactura.models import EInvoice

    if user:
        return []
    rows = _period(EInvoice.objects.select_related("document"), "updated_at", date_from, date_to).order_by("-updated_at")
    if q:
        rows = rows.filter(Q(document__number__icontains=q) | Q(number__icontains=q) | Q(message__icontains=q))
    return [
        _row("efactura", r.pk, r.updated_at, "", str(r.document), r.status_label + (f": {r.message}" if r.message else ""),
             ok=r.state != "error", _doc=r.document_id)
        for r in rows[:limit]
    ]


READERS = {"change": _changes, "login": _logins, "document": _documents, "count": _counts, "onec": _onec, "efactura": _efactura}


def entries(kind="", user="", date_from="", date_to="", q="", limit=300):
    """Cele mai noi randuri din sursele alese, amestecate dupa timp."""
    kinds = [kind] if kind in READERS else list(READERS)
    rows = []
    for name in kinds:
        rows += READERS[name](user.strip(), date_from, date_to, q.strip(), limit)
    rows.sort(key=lambda row: row["time"], reverse=True)
    return _with_documents(rows[:limit])


def _with_documents(rows):
    """Pune pe rand documentul la care se refera ({doc, doc_type}), daca mai exista."""
    from documents.models import Document

    wanted = {row["_doc"] for row in rows if row.get("_doc")}
    types = dict(Document.objects.filter(pk__in=wanted).values_list("pk", "doc_type")) if wanted else {}
    for row in rows:
        doc = row.pop("_doc", None)
        row["open"] = {"doc": doc, "doc_type": types[doc]} if doc in types else None
    return rows
