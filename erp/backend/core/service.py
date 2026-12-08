"""Meniul Service: ce asteapta sa fie facut in legaturile cu banca, 1C si e-Factura, pentru cine are dreptul sa le vada."""
from api.access import can_view


def waiting(user):
    """Numerele din meniu si din ecranul „Stare și sarcini”. Fiecare rol vede doar domeniile lui; restul lipsesc din raspuns."""
    from bank.models import BankLine
    from efactura.models import EInvoice, IncomingInvoice
    from sync1c.models import ExchangeItem

    result = {}
    if can_view(user, "incoming"):
        from efactura.costs import linked_receipts

        # Fara intrare de marfa si nelegate ca cheltuiala pe o intrare.
        costs = linked_receipts()
        result["incoming"] = IncomingInvoice.objects.filter(receipt__isnull=True).exclude(id__in=list(costs)).count()
    if can_view(user, "efactura"):
        result["efactura"] = EInvoice.objects.filter(state="error").count()
    if can_view(user, "treasury"):
        result["bank"] = BankLine.objects.filter(state=BankLine.NEW).count()
    if can_view(user, "sync1c"):
        items = ExchangeItem.objects.all()
        result["onec_pending"] = items.filter(state=ExchangeItem.PENDING).count()
        result["onec_refused"] = items.filter(state=ExchangeItem.ERROR).count()
    return result


def status(user):
    """Ce asteapta, sarcinile automate cu ultima lor rulare si istoricul rularilor."""
    from core import tasks

    sees_tasks = any(can_view(user, area) for area in ("treasury", "sync1c", "efactura", "incoming"))
    rows = tasks.listing() if sees_tasks else []
    data = waiting(user)
    if sees_tasks:
        data["tasks_failed"] = sum(1 for row in rows if row.get("enabled", True) and (row.get("ok") is False or row.get("late")))
    result = {"waiting": data, "tasks": rows, "history": tasks.history() if sees_tasks else []}
    if can_view(user, "admin"):
        # Starea sistemului (agentul 1C, discurile, legaturile, certificatul) sta tot aici: o singura pagina de stare.
        from core import health

        result["system"] = health.checks()
    return result
