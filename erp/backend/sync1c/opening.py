"""Soldul initial din 1C: o inventariere in ciorna cu cantitatea si costul din contul 217.

Ciorna nu misca stocul. Operatorul o verifica, scaneaza seriile si abia apoi o inregistreaza,
ca DM si 1C sa porneasca de la aceleasi cantitati.
"""
from datetime import date as Date
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from cash.models import Category
from catalog.models import Product
from core.exceptions import BusinessError
from documents.models import Document, DocumentLine

from .models import OneCBalance

NOTE = "Sold inițial din 1C"


def _category():
    expenses = Category.objects.filter(kind="expense")
    return expenses.filter(name__icontains="inventar").first() or expenses.first()


@transaction.atomic
def opening_draft(warehouse, user=None, day=None):
    if Document.objects.filter(doc_type="inventory", note__startswith=NOTE).exists():
        raise BusinessError("Soldul inițial din 1C există deja. Deschide-l din jurnal sau șterge ciorna ca să-l refaci.")
    balances = list(OneCBalance.objects.filter(qty__gt=0).order_by("code"))
    if not balances:
        raise BusinessError("Nu există solduri din 1C. Sincronizează întâi cu 1C.")
    products = {p.code: p for p in Product.objects.filter(code__in=[b.code for b in balances])}
    doc = Document.objects.create(
        company=warehouse.company, doc_type="inventory", date=day or Date.today(), warehouse=warehouse,
        category=_category(), note=f"{NOTE}, citit la {balances[0].read_at:%d.%m.%Y %H:%M}", seller=user,
    )
    missing = []
    for balance in balances:
        product = products.get(balance.code)
        if product is None:
            missing.append(balance.code)
            continue
        # 1C tine costul fara TVA; in document costul plusului se scrie cu TVA, ca peste tot in DM.
        price = (balance.amount / balance.qty * (100 + product.vat_rate) / 100).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        DocumentLine.objects.create(document=doc, product=product, qty=balance.qty, price=price)
    return doc, missing
