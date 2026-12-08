"""Ce il asteapta pe omul care lucreaza: documente venite de la depozit, sincronizari esuate, facturi respinse."""
from documents import flow
from documents.models import Document


def _plural(count, one, many):
    return f"{count} {one if count == 1 else many}"


def _title(doc):
    from documents.registry import get_handler

    return f"{get_handler(doc.doc_type).title} {doc.number or 'fără număr'}"


def for_user(user):
    from api.access import can, can_scan, can_view, role_code, writable_documents

    notices = []
    types = [code for code in writable_documents(user) if code in flow.FLOW_TYPES]
    if types and role_code(user) != "storekeeper":
        scanned = Document.objects.filter(status=Document.DRAFT, flow=flow.SCANNED, doc_type__in=types).select_related("partner")
        for doc in scanned[:10]:
            who = f", {doc.partner.name}" if doc.partner else ""
            notices.append({
                "kind": "scanned", "text": f"Scanat la depozit, de înregistrat: {_title(doc)}{who}",
                "action": "document", "doc": doc.pk, "doc_type": doc.doc_type,
            })
    if can_scan(user):
        waiting = Document.objects.filter(status=Document.DRAFT, flow=flow.WAREHOUSE).count()
        if waiting:
            text = f"{_plural(waiting, 'document așteaptă', 'documente așteaptă')} scanarea la depozit"
            notices.append({"kind": "warehouse", "text": text, "action": "scanQueue"})
    if can_view(user, "sync1c"):
        from sync1c.models import SyncJob

        job = SyncJob.objects.exclude(state__in=(SyncJob.QUEUED, SyncJob.RUNNING)).first()
        if job and job.state == SyncJob.ERROR:
            notices.append({"kind": "onec", "text": f"Ultima sincronizare cu 1C a eșuat: {job.message}"[:200], "action": "sync1c"})
    if can(user, "partners"):
        from datetime import timedelta

        from django.utils import timezone

        from partners.models import Contract

        soon = Contract.objects.filter(closed=False, ends__isnull=False, ends__lte=timezone.localdate() + timedelta(days=30)).count()
        if soon:
            text = f"{_plural(soon, 'contract expiră', 'contracte expiră')} în 30 de zile sau a expirat deja"
            notices.append({"kind": "contracts", "text": text, "action": "contracts"})
    if can_view(user, "admin"):
        from core import tasks

        state = tasks.last("https")
        if state.get("ok") is False:
            notices.append({"kind": "https", "text": state["message"][:200], "action": "serviceStatus"})
    if can(user, "efactura"):
        from efactura.models import EInvoice

        failed = EInvoice.objects.filter(state="error").count()
        if failed:
            text = f"{_plural(failed, 'factură nu a putut fi trimisă', 'facturi nu au putut fi trimise')} la e-Factura"
            notices.append({"kind": "efactura", "text": text, "action": "efacturaOutgoing"})
    return notices
