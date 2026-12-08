"""Reguli pentru nomenclatorul de produse."""
import re

from .models import Currency, Product, ProductGroup, Unit, VatRate

NUMBERED = re.compile(r"^(.*?)(\d+)$")


def next_code():
    """Continua seria de coduri din 1C: acelasi prefix si aceeasi lungime, numarul cel mai mare + 1."""
    from .models import ProductGroup

    best = None
    # Dosarele din 1C au coduri din aceeasi serie cu produsele: si ele sunt ocupate.
    codes = list(Product.objects.values_list("code", flat=True))
    codes += list(ProductGroup.objects.exclude(code_1c="").values_list("code_1c", flat=True))
    for code in codes:
        found = NUMBERED.match(code.strip())
        if found and (best is None or int(found.group(2)) > int(best.group(2))):
            best = found
    if best is None:
        return "000001"
    digits = best.group(2)
    return f"{best.group(1)}{int(digits) + 1:0{len(digits)}d}"


def _first(model, names):
    """Valoarea implicita: prima potrivire dupa nume, altfel prima din lista."""
    for name in names:
        found = model.objects.filter(name__iexact=name).first()
        if found:
            return found
    return model.objects.first()


def default_unit():
    unit = _first(Unit, ("buc", "шт", "шт."))
    return unit.name if unit else "buc"


def default_vat():
    return VatRate.objects.filter(code="1").first() or VatRate.objects.first()


def default_currency():
    return _first(Currency, ("Lei", "MDL", "лей"))


def excluded_group_ids():
    """Grupele scoase din sincronizare, cu toate subgrupele lor."""
    children = {}
    for pk, parent in ProductGroup.objects.values_list("id", "parent_id"):
        children.setdefault(parent, []).append(pk)
    found, pending = set(), list(ProductGroup.objects.filter(sync_1c=False).values_list("id", flat=True))
    while pending:
        current = pending.pop()
        if current not in found:
            found.add(current)
            pending.extend(children.get(current, []))
    return found


def excluded_product_ids():
    from django.db.models import Q

    return set(Product.objects.filter(Q(sync_1c=False) | Q(group_id__in=excluded_group_ids())).values_list("id", flat=True))


def synced_products():
    return Product.objects.exclude(pk__in=excluded_product_ids())
