"""Rapoarte de zi cu zi: miscarea stocului pe perioada, marfa fara miscare, ce datoram furnizorilor si registrul de casa."""
from datetime import date as Date
from decimal import Decimal

from django.db.models import Count, Max, Q, Sum

from stock.models import StockMove, gross_cost

ZERO = Decimal("0")
CENT = Decimal("0.00")


def _moves(warehouse=None, group=None):
    moves = StockMove.objects.all()
    if warehouse:
        moves = moves.filter(lot__warehouse_id=warehouse)
    if group:
        moves = moves.filter(lot__product__group_id__in=group)
    return moves


def stock_movement(date_from, date_to, warehouse=None, group=None):
    """Pe produs: cat era la inceputul perioadei, cat a intrat, cat a iesit si cat a ramas. Sold initial + intrari - iesiri
    = sold final, pe fiecare rand."""
    rows = (
        _moves(warehouse, group).filter(date__lte=date_to)
        .values("lot__product_id", "lot__product__code", "lot__product__name")
        .annotate(
            opening=Sum("qty", filter=Q(date__lt=date_from)),
            incoming=Sum("qty", filter=Q(date__gte=date_from, qty__gt=0)),
            outgoing=Sum("qty", filter=Q(date__gte=date_from, qty__lt=0)),
        )
        .order_by("lot__product__name")
    )
    result = []
    for row in rows:
        opening, incoming, outgoing = row["opening"] or ZERO, row["incoming"] or ZERO, -(row["outgoing"] or ZERO)
        if not (opening or incoming or outgoing):
            continue
        result.append({
            "product": row["lot__product_id"], "product_code": row["lot__product__code"], "product_name": row["lot__product__name"],
            "opening": opening, "incoming": incoming, "outgoing": outgoing, "closing": opening + incoming - outgoing,
        })
    return {"rows": result}


def dead_stock(days=90, today=None, warehouse=None, group=None):
    """Marfa care sta: produsele cu stoc la care ultima vanzare e mai veche de `days` zile sau nu s-au vandut deloc."""
    today = today or Date.today()
    stock = (
        _moves(warehouse, group).values("lot__product_id", "lot__product__code", "lot__product__name")
        .annotate(qty=Sum("qty"), value=gross_cost()).filter(qty__gt=0)
    )
    sold = dict(
        StockMove.objects.filter(document__doc_type="invoice", qty__lt=0)
        .values("lot__product_id").annotate(last=Max("date")).values_list("lot__product_id", "last")
    )
    rows = []
    for row in stock:
        last = sold.get(row["lot__product_id"])
        idle = (today - last).days if last else None
        if idle is not None and idle <= days:
            continue
        rows.append({
            "product": row["lot__product_id"], "product_code": row["lot__product__code"], "product_name": row["lot__product__name"],
            "qty": row["qty"], "value": (row["value"] or CENT).quantize(CENT), "last_sale": last, "idle_days": idle,
        })
    # Intai ce nu s-a vandut niciodata, apoi ce sta de cel mai mult timp.
    rows.sort(key=lambda row: (row["idle_days"] is not None, -(row["idle_days"] or 0), row["product_name"]))
    return {"days": days, "rows": rows, "value": sum((row["value"] for row in rows), CENT)}


def payables():
    """De platit: partenerii carora le datoram (sold negativ), cu ultima intrare de la ei si cate intrari au."""
    from documents.models import Document
    from settlements.models import PartnerMove

    owed = (
        PartnerMove.objects.values("partner_id", "partner__name", "partner__phone")
        .annotate(balance=Sum("amount")).filter(balance__lt=0)
    )
    posted = Document.objects.filter(doc_type="receipt", status__in=(Document.POSTED, Document.PROTECTED), partner__isnull=False)
    receipts = {row["partner_id"]: row for row in posted.values("partner_id").annotate(last=Max("date"), count=Count("id"))}
    rows = []
    for row in owed:
        known = receipts.get(row["partner_id"], {})
        rows.append({
            "partner": row["partner_id"], "name": row["partner__name"], "phone": row["partner__phone"], "total": -row["balance"],
            "last_receipt": known.get("last"), "documents": known.get("count", 0),
        })
    rows.sort(key=lambda row: (-row["total"], row["name"]))
    return {"rows": rows, "total": sum((row["total"] for row in rows), CENT)}


def cash_register(account, date_from, date_to):
    """Registrul unei case sau al unui cont, pe zile: sold la inceputul zilei, incasari, plati, sold la sfarsit."""
    from cash.models import MoneyMove

    moves = MoneyMove.objects.filter(account=account)
    opening = moves.filter(date__lt=date_from).aggregate(total=Sum("amount"))["total"] or CENT
    days = (
        moves.filter(date__range=(date_from, date_to)).values("date")
        .annotate(
            incoming=Sum("amount", filter=Q(amount__gt=0)), outgoing=Sum("amount", filter=Q(amount__lt=0)),
            documents=Count("document_id", distinct=True),
        )
        .order_by("date")
    )
    rows, balance = [], opening
    for day in days:
        incoming, outgoing = day["incoming"] or CENT, -(day["outgoing"] or CENT)
        rows.append({
            "date": day["date"], "opening": balance, "incoming": incoming, "outgoing": outgoing,
            "closing": balance + incoming - outgoing, "documents": day["documents"],
        })
        balance = rows[-1]["closing"]
    return {"account": account.pk, "name": account.name, "opening": opening, "closing": balance, "rows": rows}
