"""Stergere sigura din nomenclatoare: doar ce nu are istoric si nu e in 1C.

Restul se marcheaza inactiv (ca marcajul de stergere din 1C): dispare din alegere, istoria ramane.
"""
from django.db import transaction
from django.db.models import Exists, OuterRef, ProtectedError

from core.exceptions import BusinessError
from sync1c.models import ExchangeItem


def with_1c_flag(queryset, kind):
    sent = ExchangeItem.objects.filter(kind=kind, object_id=OuterRef("pk")).exclude(code_1c="")
    return queryset.annotate(in_1c=Exists(sent))


def remove(obj, kind, label):
    links = ExchangeItem.objects.filter(kind=kind, object_id=obj.pk)
    if links.exclude(code_1c="").exists():
        raise BusinessError(f"{label} este deja în 1C și nu se poate șterge. Marchează-l ca inactiv.")
    try:
        with transaction.atomic():
            links.delete()
            obj.delete()
    except ProtectedError:
        raise BusinessError(f"{label} are documente și nu se poate șterge. Marchează-l ca inactiv: istoria rămâne.") from None


def remove_group(group, items):
    if group.children.exists() or items.filter(group=group).exists():
        raise BusinessError("Grupa nu este goală. Mută întâi produsele și subgrupele.")
    group.delete()
