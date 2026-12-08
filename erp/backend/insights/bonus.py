"""Remunerarea vanzatorilor dupa vechimea marfii vandute.

Pentru fiecare bucata vanduta se ia lotul ei (FIFO sau seria aleasa) si zilele cat a stat in depozit.
Bonusul = procent din marja bruta a bucatii, mai mare pentru marfa proaspata si mic pentru cea veche.
Penalizarea anuala a echipei = procent din valoarea stocului mort (peste 2 ani) de la sfarsitul perioadei.
"""
from datetime import date as Date
from decimal import Decimal

from accounts.models import SecuritySetting
from documents.models import Document, DocumentLine
from stock.models import StockMove

from . import aging

KEY = "bonus_grid"
DEFAULT = {"fresh": 10, "standard": 6, "slow": 3, "stale": 1, "dead_penalty": 5}
TIERS = (("fresh", 30), ("standard", 90), ("slow", 365), ("stale", None))
LABELS = {
    "fresh": "Proaspătă (sub 30 de zile)",
    "standard": "Curentă (30–90 de zile)",
    "slow": "Lentă (90 de zile – 1 an)",
    "stale": "Stagnantă (peste 1 an)",
}
SALES = {"invoice": 1, "client_return": -1}
CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def grid():
    return {**DEFAULT, **(SecuritySetting.get(KEY, {}) or {})}


def save_grid(values):
    clean = {}
    for key in DEFAULT:
        try:
            number = Decimal(str(values.get(key, DEFAULT[key])))
        except Exception:
            number = Decimal(DEFAULT[key])
        clean[key] = float(max(Decimal("0"), min(number, Decimal("100"))))
    SecuritySetting.put(KEY, clean)
    return clean


def tier(days):
    for name, limit in TIERS:
        if limit is None or days <= limit:
            return name
    return "stale"


def _seller_label(user):
    return (user.get_full_name() or user.username) if user else "Fără vânzător"


def _empty(user):
    return {
        "seller_id": user.id if user else None, "seller": _seller_label(user),
        "revenue": ZERO, "margin": ZERO, "bonus": ZERO,
        "tiers": {name: {"revenue": ZERO, "margin": ZERO, "bonus": ZERO} for name, _ in TIERS},
    }


def report(date_from, date_to, today=None, only=None):
    rates = grid()
    lines = DocumentLine.objects.filter(
        document__doc_type__in=SALES,
        document__status__in=(Document.POSTED, Document.PROTECTED),
        document__date__range=(date_from, date_to),
    ).select_related("document__seller")
    if only is not None:
        lines = lines.filter(document__seller=only)
    moves = {}
    for move in StockMove.objects.filter(line__in=lines).select_related("lot"):
        moves.setdefault(move.line_id, []).append(move)
    rows = {}
    for line in lines:
        doc = line.document
        sign = SALES[doc.doc_type]
        row = rows.setdefault(doc.seller_id, _empty(doc.seller))
        pieces = moves.get(line.id) or []
        if not pieces or not line.qty:
            # Serviciile nu au lot: marja este toata vanzarea, la tariful standard.
            pieces_data = [("standard", line.gross, ZERO)]
        else:
            pieces_data = []
            for move in pieces:
                share = (line.gross * abs(move.qty) / line.qty).quantize(CENT)
                pieces_data.append((tier((doc.date - move.lot.age_date).days), share, abs(move.cost * move.lot.vat_factor).quantize(CENT)))
        for name, revenue, cost in pieces_data:
            revenue, margin = revenue * sign, (revenue - cost) * sign
            bonus_value = (margin * Decimal(str(rates[name])) / 100).quantize(CENT)
            for target in (row, row["tiers"][name]):
                target["revenue"] += revenue
                target["margin"] += margin
                target["bonus"] += bonus_value
    dead = aging.report(today=today or Date.today())["totals"]["dead"]
    penalty = (dead["value"] * Decimal(str(rates["dead_penalty"])) / 100).quantize(CENT)
    ordered = sorted(rows.values(), key=lambda row: -row["revenue"])
    return {
        "rows": ordered,
        "grid": rates,
        "labels": LABELS,
        "dead_stock": {"qty": dead["qty"], "value": dead["value"], "penalty": penalty},
    }
