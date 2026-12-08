"""Graficele paginii de start. Trei intrebari de dimineata: cum merge luna, cum stau banii in urmatoarele 14 zile si
unde stau banii blocati (datorii vechi, stoc vechi, preturi peste piata). Fiecare functie raspunde la una, din aceleasi
date ca rapoartele, ca cifrele sa se potriveasca."""
import calendar
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from documents.models import Document

from . import aging, profit

ZERO = Decimal("0.00")
ACTIVE = (Document.POSTED, Document.PROTECTED)
GROUPS_SHOWN = 6
HOURS = list(range(8, 21))  # programul obisnuit al magazinului; vanzarile din afara lui intra in ora cea mai apropiata


def _sales_lines(date_from, date_to, own=None):
    lines = profit._lines(date_from, date_to)
    return lines.filter(document__seller=own) if own is not None else lines


def _revenue(line):
    return line.gross * profit.SALES[line.document.doc_type]


def _cumulative(start, days, lines):
    per_day = [ZERO] * days
    for line in lines:
        index = (line.document.date - start).days
        if 0 <= index < days:
            per_day[index] += _revenue(line)
    total, out = ZERO, []
    for value in per_day:
        total += value
        out.append(total)
    return out


def pace(today, own=None):
    """Vanzarile cumulate zi de zi, luna aceasta (pana azi) si luna trecuta (intreaga), plus unde ajunge luna in ritmul de acum."""
    start = today.replace(day=1)
    days_now = calendar.monthrange(today.year, today.month)[1]
    previous_end = start - timedelta(days=1)
    previous_start = previous_end.replace(day=1)
    current = _cumulative(start, today.day, _sales_lines(start, today, own))
    previous = _cumulative(previous_start, previous_end.day, _sales_lines(previous_start, previous_end, own))
    done = current[-1] if current else ZERO
    forecast = (done / today.day * days_now).quantize(Decimal("0.01")) if today.day else ZERO
    return {"days": days_now, "current": current, "previous": previous, "forecast": forecast,
            "previous_total": previous[-1] if previous else ZERO}


def cashflow(today, money, days=14):
    """Soldul previzionat: banii de azi, plus facturile clientilor care ajung la scadenta, minus intrarile de platit
    furnizorilor. Ce e deja intarziat nu intra in linie (nu stii cand vine); se arata separat."""
    from partners.services import _open, _unpaid
    from settlements.models import PartnerMove

    from .extra import payables

    window = [today + timedelta(days=offset) for offset in range(days)]
    incoming = dict.fromkeys(window, ZERO)
    outgoing = dict.fromkeys(window, ZERO)
    overdue_in = overdue_out = ZERO
    by_partner = {}
    for doc in _unpaid().select_related("partner"):
        by_partner.setdefault(doc.partner_id, []).append(doc)
    moves = PartnerMove.objects.filter(partner_id__in=list(by_partner)).values("partner").annotate(s=Sum("amount"))
    balances = {row["partner"]: row["s"] for row in moves}
    for partner_id, invoices in by_partner.items():
        for doc, left in _open(invoices, balances.get(partner_id) or ZERO):
            due = doc.due_date or doc.date
            if due < today:
                overdue_in += left
            elif due in incoming:
                incoming[due] += left
    owed = {row["partner"] for row in payables()["rows"]}
    bills = Document.objects.filter(doc_type="receipt", status__in=ACTIVE, paid=False, partner_id__in=owed)
    for doc in bills:
        due = doc.due_date or doc.date
        if due < today:
            overdue_out += doc.total
        elif due in outgoing:
            outgoing[due] += doc.total
    balance, rows = Decimal(money), []
    for day in window:
        balance += incoming[day] - outgoing[day]
        rows.append({"date": day, "in": incoming[day], "out": outgoing[day], "balance": balance})
    lowest = min(rows, key=lambda row: row["balance"]) if rows else None
    return {"start": Decimal(money), "days": rows, "overdue_in": overdue_in, "overdue_out": overdue_out, "lowest": lowest}


def receivables_aging(today, top=5):
    """Cat datoreaza clientii, pe vechimea intarzierii, si cei mai mari datornici (dupa suma intarziata)."""
    from partners.services import BUCKETS, receivables

    data = receivables(today)
    sums = [ZERO] * len(BUCKETS)
    for row in data["rows"]:
        for index, value in enumerate(row["amounts"]):
            sums[index] += Decimal(value)
    debtors = [{"name": row["name"], "partner": row["partner"], "overdue": Decimal(row["overdue"]), "total": Decimal(row["total"])}
               for row in data["rows"][:top]]
    return {"buckets": [{"label": label, "value": value} for label, value in zip(BUCKETS, sums)], "top": debtors}


def stock_aging(today, top=5):
    """Valoarea stocului pe vechime si produsele care stau cel mai mult."""
    data = aging.report(today=today)
    buckets = [{"label": name, "value": data["totals"][name]["value"].quantize(Decimal("0.01"))} for name in data["buckets"]]
    oldest = [{"name": row["product_name"], "code": row["product_code"], "value": row["value"].quantize(Decimal("0.01")),
               "days": row["oldest_days"]} for row in data["products"][:top]]
    return {"buckets": buckets, "top": oldest}


def group_margins(date_from, date_to):
    """Vanzarile si marja pe grupe de produse; grupele mici se aduna in „Alte grupe”."""
    rows = sorted(profit.report(date_from, date_to, "pgroup")["rows"], key=lambda row: -row["revenue"])
    shown, rest = rows[:GROUPS_SHOWN], rows[GROUPS_SHOWN:]
    if rest:
        revenue = sum((row["revenue"] for row in rest), ZERO)
        margin = sum((row["margin"] for row in rest), ZERO)
        shown.append({"label": "Alte grupe", "revenue": revenue, "margin": margin,
                      "percent": (margin / revenue * 100).quantize(Decimal("0.1")) if revenue else None})
    return [{"label": row["label"], "revenue": row["revenue"], "margin": row["margin"], "percent": row["percent"]} for row in shown]


def heatmap(today, own=None, days=90):
    """Cand se vinde: vanzarile din ultimele 90 de zile pe zi a saptamanii (luni..duminica) si ora inregistrarii."""
    cells = [[ZERO for _ in HOURS] for _ in range(7)]
    for line in _sales_lines(today - timedelta(days=days - 1), today, own):
        moment = line.document.posted_at
        hour = timezone.localtime(moment).hour if moment else 12
        column = min(max(hour, HOURS[0]), HOURS[-1]) - HOURS[0]
        cells[line.document.date.weekday()][column] += _revenue(line)
    return {"hours": HOURS, "cells": cells, "days": days}


def above_market(top=5):
    """Produsele la care pretul nostru e peste cel mai mic pret gasit la concurenti, cu cat la suta."""
    from catalog.models import Product

    from .competitors import _our_price, summary

    market = summary()
    rows = []
    for product in Product.objects.filter(pk__in=[int(key) for key, row in market.items() if row["min"]]):
        ours = _our_price(product)
        lowest = Decimal(market[str(product.pk)]["min"])
        if ours and lowest and ours > lowest:
            rows.append({"product": product.pk, "name": product.name, "ours": ours.quantize(Decimal("0.01")), "market": lowest,
                         "site": market[str(product.pk)]["site"], "diff": ((ours - lowest) / lowest * 100).quantize(Decimal("0.1"))})
    rows.sort(key=lambda row: -row["diff"])
    return {"count": len(rows), "top": rows[:top]}


def rates(today, days=30):
    """Cursul oficial BNM pentru USD si EUR, pe ultimele 30 de zile."""
    from .models import CurrencyRate

    since = today - timedelta(days=days - 1)
    out = {}
    for code in ("USD", "EUR"):
        rows = CurrencyRate.objects.filter(code=code, date__range=(since, today)).order_by("date")
        out[code] = [{"date": row.date, "rate": row.rate} for row in rows]
    return out

