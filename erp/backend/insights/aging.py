"""Vechimea stocului: cat sta marfa in depozit, pe loturi, de la data intrarii (vechimea FIFO)."""
from datetime import date as Date
from decimal import Decimal

from django.db.models import Sum

from stock.models import StockMove, gross_cost

BUCKETS = (("0-30", 30), ("31-90", 90), ("91-365", 365), ("1-2 ani", 730), ("2-3 ani", 1095), ("peste 3 ani", None))
SLOW = 365     # stoc greu: peste un an
DEAD = 730     # stoc mort: peste doi ani


def bucket(days):
    for name, limit in BUCKETS:
        if limit is None or days <= limit:
            return name
    return BUCKETS[-1][0]


def _zero():
    return {"qty": Decimal("0"), "value": Decimal("0.00")}


def report(today=None, warehouse=None, group=None):
    """Pe produs: cantitatea si valoarea ramase, pe intervale de vechime, plus totaluri si alerte."""
    today = today or Date.today()
    moves = StockMove.objects.all()
    if warehouse:
        moves = moves.filter(lot__warehouse_id=warehouse)
    if group:
        moves = moves.filter(lot__product__group_id__in=group)
    lots = (
        moves.values("lot_id", "lot__age_date", "lot__product_id", "lot__product__code", "lot__product__name")
        .annotate(qty=Sum("qty"), value=gross_cost())
        .filter(qty__gt=0)
    )
    products = {}
    totals = {name: _zero() for name, _ in BUCKETS}
    totals.update(over_30=_zero(), slow=_zero(), dead=_zero(), all=_zero())
    for lot in lots:
        days = (today - lot["lot__age_date"]).days
        name = bucket(days)
        row = products.setdefault(lot["lot__product_id"], {
            "product": lot["lot__product_id"],
            "product_code": lot["lot__product__code"],
            "product_name": lot["lot__product__name"],
            "qty": Decimal("0"), "value": Decimal("0.00"), "oldest_days": 0,
            "buckets": {key: Decimal("0") for key, _ in BUCKETS},
        })
        row["qty"] += lot["qty"]
        row["value"] += lot["value"]
        row["oldest_days"] = max(row["oldest_days"], days)
        row["buckets"][name] += lot["qty"]
        for key, applies in ((name, True), ("over_30", days > 30), ("slow", days > SLOW), ("dead", days > DEAD), ("all", True)):
            if applies:
                totals[key]["qty"] += lot["qty"]
                totals[key]["value"] += lot["value"]
    ordered = sorted(products.values(), key=lambda row: (-row["oldest_days"], row["product_name"]))
    return {"buckets": [name for name, _ in BUCKETS], "products": ordered, "totals": totals}
