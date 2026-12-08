"""Resetarea: DM o ia de la capat de la o zi aleasa.

Se sterge tot ce s-a lucrat (documente, stoc, bani, decontari, rezervari, randurile de banca, verificarile cu agentii).
Raman nomenclatoarele: produse, parteneri, contracte, conturi, articole, preturi, regulile contabile, utilizatorii si
setarile, plus numerotarea documentelor, ca un numar deja dat unui client sa nu se repete.

Inainte de stergere, tot ce se sterge se scrie intr-un fisier pe disc. Apoi se pregatesc, in ciorna, soldurile initiale
din 1C: stocul (inventariere), conturile bancare si datoriile partenerilor.
"""
import gzip
from datetime import date as Date
from datetime import timedelta
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core import serializers
from django.db import transaction
from django.utils import timezone

from .exceptions import BusinessError
from .models import AuditEntry, Company

# Ce se sterge, in ordinea in care legaturile dintre tabele o permit.
WIPED = [
    "reconcile.DocumentRate", "reconcile.Line", "reconcile.Section", "reconcile.Reconciliation",
    "reservations.ReservationUse", "reservations.Reservation",
    "stock.StockMove", "stock.SerialNumber", "stock.Lot",
    "cash.MoneyMove", "settlements.PartnerMove",
    "bank.BankLineChange", "bank.OneCBankRow", "bank.BankLine", "bank.BankImport",
    "efactura.EInvoice", "sync1c.SyncJob", "sync1c.ExchangePackage",
    "documents.LineSerial", "documents.DocumentLine", "documents.Document",
]
COUNTED = {"documents": "documents.Document", "stock_moves": "stock.StockMove", "money_moves": "cash.MoneyMove",
           "partner_moves": "settlements.PartnerMove", "bank_lines": "bank.BankLine"}


def _model(label):
    return apps.get_model(label)


def counts():
    """Cat s-a lucrat pana acum: ce ar sterge resetarea."""
    return {name: _model(label).objects.count() for name, label in COUNTED.items()}


def snapshot_folder():
    """Unde se scrie copia dinaintea resetarii: langa copiile de siguranta ale serverului."""
    if getattr(settings, "ERP_RESET_FOLDER", ""):
        return Path(settings.ERP_RESET_FOLDER)
    if settings.ERP_BACKUP_STATUS:
        return Path(settings.ERP_BACKUP_STATUS).parent
    return settings.BASE_DIR / "reset-snapshots"


def snapshot(target):
    """Scrie pe disc tot ce urmeaza sa fie sters. Fisierul se poate incarca inapoi cu `manage.py loaddata`."""
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"inainte-de-resetare-{timezone.localtime():%Y%m%d-%H%M%S}.json.gz"
    labels = [*reversed(WIPED), "bank.BankDay", "bank.Cutover", "sync1c.ExchangeItem"]
    rows = [item for label in labels for item in _model(label).objects.order_by("pk")]
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        serializers.serialize("json", rows, stream=handle)
    return path


def _wipe():
    from bank.models import BankDay
    from documents.models import Document
    from sync1c.models import ExchangeItem

    # Documentul de baza e legat cu PROTECT; legatura se desface intai.
    Document.objects.exclude(source=None).update(source=None)
    for label in WIPED:
        _model(label).objects.all().delete()
    ExchangeItem.objects.filter(kind="document").delete()
    # Soldurile zilnice citite din banca si din 1C raman: din ele se calculeaza soldul initial. Zilele se redeschid.
    BankDay.objects.update(locked=False, locked_at=None)


def _stock_opening(company, day, user):
    from catalog.models import Warehouse
    from sync1c.models import OneCBalance
    from sync1c.opening import opening_draft

    warehouses = Warehouse.objects.filter(company=company, kind="real")
    warehouse = warehouses.filter(is_default=True).first() or warehouses.first()
    if warehouse is None or not OneCBalance.objects.filter(qty__gt=0).exists():
        return 0
    opening_draft(warehouse, user, day - timedelta(days=1))
    return 1


def restart(day, user=None, source="onec", folder=None):
    """Sterge lucrul din DM si pregateste soldurile initiale la ziua aleasa. Intoarce ce a sters si ce a pregatit."""
    from bank import cutover

    if day > Date.today():
        raise BusinessError("Ziua de pornire nu poate fi în viitor.")
    before = counts()
    saved = snapshot(folder or snapshot_folder())
    openings = {"accounts": 0, "partners": 0, "stock": 0}
    with transaction.atomic():
        _wipe()
        for company in Company.objects.all():
            made = cutover.apply(company, day, user, source)
            openings["accounts"] += made["accounts"]
            openings["partners"] += made["partners"]
            openings["stock"] += _stock_opening(company, day, user)
        AuditEntry.objects.create(action="reset", label=f"Resetare: pornire de la {day:%d.%m.%Y}"[:100], user=user)
    return {"day": day, "deleted": before, "openings": openings, "snapshot": saved.name}
