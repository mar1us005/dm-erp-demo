"""Bilantul managerial lunar (P&L): marja bruta din vanzari, alte venituri, cheltuieli OPEX, profit net.

Vanzarile si costul marfii vin din facturi (la data facturii). Cheltuielile si veniturile
din afara vanzarilor vin din platile si incasarile cu articol (la data platii).
"""
from collections import defaultdict
from datetime import date as Date
from decimal import Decimal

from documents.models import Document

from . import profit

ZERO = Decimal("0.00")


def report(year):
    months = {
        month: {
            "month": f"{year}-{month:02d}", "revenue": ZERO, "cost": ZERO, "gross": ZERO,
            "other_income": ZERO, "opex": ZERO, "net": ZERO, "expenses": defaultdict(lambda: ZERO),
        }
        for month in range(1, 13)
    }
    sales = profit.report(Date(year, 1, 1), Date(year, 12, 31), group="month")
    for row in sales["rows"]:
        month = months[int(str(row["key"])[5:7])]
        month["revenue"], month["cost"], month["gross"] = row["revenue"], row["cost"], row["margin"]
    money = Document.objects.filter(
        doc_type__in=("cash_in", "cash_out"), category__isnull=False, date__year=year,
        status__in=(Document.POSTED, Document.PROTECTED),
    ).select_related("category")
    for doc in money:
        month = months[doc.date.month]
        if doc.doc_type == "cash_out" and doc.category.kind == "expense":
            month["opex"] += doc.total
            month["expenses"][doc.category.name] += doc.total
        elif doc.doc_type == "cash_in":
            month["other_income"] += doc.total
    categories = set()
    for month in months.values():
        month["net"] = month["gross"] + month["other_income"] - month["opex"]
        month["expenses"] = dict(month["expenses"])
        categories.update(month["expenses"])
    active = [m for m in months.values() if any(m[key] for key in ("revenue", "opex", "other_income"))]
    totals = {key: sum((m[key] for m in months.values()), ZERO) for key in ("revenue", "cost", "gross", "other_income", "opex", "net")}
    totals["expenses"] = {name: sum((m["expenses"].get(name, ZERO) for m in months.values()), ZERO) for name in categories}
    return {"year": year, "months": active, "categories": sorted(categories), "totals": totals}
