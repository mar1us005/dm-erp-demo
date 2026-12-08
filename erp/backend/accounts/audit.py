"""Jurnalul de schimbari: fiecare modificare facuta de un utilizator, camp cu camp."""
from datetime import date, datetime
from decimal import Decimal

from django.apps import apps
from django.db.models.signals import post_delete, post_save, pre_save

from . import context
from .models import ChangeEntry

TRACKED = {
    "catalog.Product": "Produs",
    "catalog.ProductGroup": "Grupă de produse",
    "catalog.Warehouse": "Depozit",
    "partners.Partner": "Partener",
    "partners.PartnerGroup": "Grupă de parteneri",
    "cash.MoneyAccount": "Cont de bani",
    "cash.Category": "Articol de bani",
    "core.Company": "Firmă",
    "documents.Document": "Document",
    "catalog.PriceList": "Listă de prețuri",
    "catalog.VatRate": "Cotă TVA",
    "catalog.Unit": "Unitate de măsură",
    "catalog.Currency": "Valută",
    "partners.Contract": "Contract",
    "partners.BankAccount": "Cont bancar",
    "bank.BankRule": "Regulă contabilă bancă",
}
SKIPPED = {"id", "created_at", "updated_at", "posted_at", "last_seen"}
# Numele campurilor asa cum le citeste administratorul in jurnal.
FIELD_LABELS = {
    "name": "denumire", "name ru": "denumire în rusă", "code": "cod", "barcode": "cod de bare", "group": "grupă", "kind": "fel",
    "unit": "unitate", "vat": "cotă TVA", "vat rate": "TVA, %", "currency": "valută", "sale price": "preț de vânzare",
    "tracks serials": "evidență pe serii", "warranty months": "garanție, luni", "min stock": "stoc minim",
    "sync 1c": "se trimite în 1C", "disabled": "scos din uz", "number": "număr", "date": "data", "due date": "scadență",
    "partner": "partener", "contract": "contract", "warehouse": "depozit", "to warehouse": "depozit de destinație",
    "money account": "cont de bani", "to money account": "cont de destinație", "category": "articol", "status": "stare",
    "total": "total", "vat total": "TVA", "amount currency": "sumă în valută", "rate": "curs", "rate manual": "curs scris de mână",
    "flow": "la depozit", "note": "notă", "paid": "plătit", "is auto": "generat automat", "source": "document sursă",
    "seller": "vânzător", "details": "date suplimentare", "doc type": "tip de document", "company": "firmă",
    "fiscal code": "cod fiscal", "vat code": "cod TVA", "address": "adresă", "phone": "telefon", "email": "e-mail",
    "discount": "reducere, %", "is default": "implicit", "order": "ordine", "closed": "închis", "iban": "IBAN", "bank": "bancă",
}


def shown(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "da" if value else "nu"
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)[:200]


def record(action, model, object_id="", title="", changes=None, user=None, ip=None):
    actor, actor_ip = context.actor()
    ChangeEntry.objects.create(
        user=user or actor, ip=ip or actor_ip, device=context.device()[:60], action=action, model=model,
        object_id=str(object_id or ""), title=str(title)[:200], changes=changes or {},
    )


def _fields(model):
    return [f for f in model._meta.concrete_fields if f.name not in SKIPPED]


def _related_title(field, pk):
    if pk is None:
        return ""
    target = field.related_model.objects.filter(pk=pk).first()
    return str(target) if target is not None else str(pk)


def _before(sender, instance, **kwargs):
    if context.actor()[0] is None or instance.pk is None:
        return
    instance._dm_old = sender.objects.filter(pk=instance.pk).values(*[f.attname for f in _fields(sender)]).first()


def _after(sender, instance, created, **kwargs):
    if context.actor()[0] is None:
        return
    label = TRACKED[sender._meta.label]
    if created:
        record("create", label, instance.pk, instance)
        return
    old = getattr(instance, "_dm_old", None) or {}
    changes = {}
    for field in _fields(sender):
        before, after = old.get(field.attname), getattr(instance, field.attname)
        if field.attname in old and before != after:
            name = FIELD_LABELS.get(field.verbose_name, field.verbose_name)
            if field.is_relation:
                changes[name] = [_related_title(field, before), _related_title(field, after)]
            else:
                changes[name] = [shown(before), shown(after)]
    if changes:
        record("update", label, instance.pk, instance, changes)


def _deleted(sender, instance, **kwargs):
    if context.actor()[0] is not None:
        record("delete", TRACKED[sender._meta.label], instance.pk, instance)


def connect():
    for label in TRACKED:
        model = apps.get_model(label)
        pre_save.connect(_before, sender=model, dispatch_uid=f"dm-audit-before-{label}")
        post_save.connect(_after, sender=model, dispatch_uid=f"dm-audit-after-{label}")
        post_delete.connect(_deleted, sender=model, dispatch_uid=f"dm-audit-delete-{label}")
