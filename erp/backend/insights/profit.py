"""Rentabilitatea bruta: vanzari cu TVA minus costul real, tot cu TVA, al marfii vandute (al lotului sau al seriei).

Returul de la client scade si venitul, si costul. Serviciile nu au cost de marfa.
"""
from decimal import Decimal

from django.db.models import DecimalField, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce

from documents.models import Document, DocumentLine
from stock.models import StockMove, gross_cost

SALES = {"invoice": 1, "client_return": -1}
GROUPS = ("document", "product", "pgroup", "partner", "month", "seller")
ZERO = Decimal("0.00")


def _lines(date_from, date_to):
    moved = (
        StockMove.objects.filter(line=OuterRef("pk")).values("line")
        .annotate(total=gross_cost()).values("total")
    )
    money = DecimalField(max_digits=18, decimal_places=2)
    return (
        DocumentLine.objects.filter(
            document__doc_type__in=SALES,
            document__status__in=(Document.POSTED, Document.PROTECTED),
            document__date__range=(date_from, date_to),
        )
        .select_related("document__partner", "product__group")
        .annotate(moved=Coalesce(Subquery(moved, output_field=money), Value(ZERO, output_field=money)))
    )


def _key(line, group):
    doc = line.document
    if group == "product":
        return line.product_id, f"{line.product.code} {line.product.name}"
    if group == "pgroup":
        return line.product.group_id, line.product.group.name if line.product.group else "Fără grupă"
    if group == "partner":
        return doc.partner_id, doc.partner.name if doc.partner else "—"
    if group == "month":
        return f"{doc.date:%Y-%m}", f"{doc.date:%m.%Y}"
    if group == "seller":
        seller = getattr(doc, "seller", None)
        return getattr(doc, "seller_id", None), (seller.get_full_name() or seller.username) if seller else "Fără vânzător"
    return doc.pk, f"{doc.number} · {doc.date:%d.%m.%Y}"


def report(date_from, date_to, group="document"):
    group = group if group in GROUPS else "document"
    rows = {}
    totals = {"revenue": ZERO, "cost": ZERO, "margin": ZERO}
    for line in _lines(date_from, date_to):
        sign = SALES[line.document.doc_type]
        revenue = line.gross * sign
        cost = -line.moved
        key, label = _key(line, group)
        row = rows.setdefault(key, {"key": key, "label": label, "revenue": ZERO, "cost": ZERO, "margin": ZERO})
        for target in (row, totals):
            target["revenue"] += revenue
            target["cost"] += cost
            target["margin"] += revenue - cost
    for row in rows.values():
        row["percent"] = (row["margin"] / row["revenue"] * 100).quantize(Decimal("0.1")) if row["revenue"] else None
    ordered = sorted(rows.values(), key=lambda row: -row["margin"])
    return {"group": group, "rows": ordered, "totals": totals}


def line_margins(doc):
    """Costul si marja pe fiecare linie a unei facturi inregistrate."""
    moved = dict(StockMove.objects.filter(document=doc).values("line").annotate(total=gross_cost()).values_list("line", "total"))
    sign = SALES.get(doc.doc_type, 1)
    # Din ce intrari a venit marfa fiecarui rand („По какому документу поступил” in TN).
    lots = {}
    receipts = StockMove.objects.filter(document=doc).values_list("line", "lot__receipt_id", "lot__receipt__number", "lot__receipt__date")
    for line_id, receipt_id, number, day in receipts.distinct():
        lots.setdefault(line_id, []).append({"id": receipt_id, "number": number, "date": day})
    result = {}
    for line in doc.lines.all():
        cost = -(moved.get(line.pk) or ZERO)
        result[line.pk] = {"cost": cost, "margin": line.gross * sign - cost, "lots": lots.get(line.pk, []), "serials": []}
    if sign == 1:
        _serial_margins(doc, result)
    return result


def _serial_margins(doc, result):
    """Pe factura, costul si marja fiecarei serii vandute: fiecare bucata isi are costul ei."""
    from stock.models import SerialNumber

    sold = SerialNumber.objects.filter(sold_line__document=doc).select_related("lot", "sold_line").order_by("number")
    moves = {}
    for line_id, lot_id, qty, cost in StockMove.objects.filter(document=doc).values_list("line", "lot", "qty", "cost"):
        total = moves.setdefault((line_id, lot_id), [ZERO, ZERO])
        total[0] += -qty
        total[1] += -cost
    for serial in sold:
        line = serial.sold_line
        qty, cost = moves.get((line.pk, serial.lot_id), (ZERO, ZERO))
        unit = (cost / qty * serial.lot.vat_factor).quantize(Decimal("0.01")) if qty else ZERO
        price = (line.gross / line.qty).quantize(Decimal("0.01")) if line.qty else ZERO
        result[line.pk]["serials"].append({"number": serial.number, "cost": unit, "margin": price - unit})
