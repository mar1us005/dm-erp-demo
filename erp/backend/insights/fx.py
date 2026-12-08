"""Diferentele de curs pe parteneri, doar de citit.

Fiecare document in valuta intra in soldul partenerului in lei, la cursul lui. Cand factura si plata au cursuri
diferite, valuta se stinge, dar in lei ramane o suma: diferenta de curs. Cat timp soldul in valuta e deschis, el
valoreaza azi altfel decat e trecut in lei. Raportul arata ambele; nu inregistreaza nimic si nu trimite nimic in 1C:
ce se trece in contabilitate hotaraste contabilul.

Semnul: pozitiv = pierdere din curs (cheltuiala), negativ = castig (venit).
"""
from datetime import date as Date
from decimal import Decimal

from settlements.models import PartnerMove

from . import rate_types

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
SMALL = Decimal("0.005")


def report(day=None):
    day = day or Date.today()
    moves = (
        PartnerMove.objects.filter(date__lte=day, document__rate__gt=0)
        .exclude(document__currency__in=("", "MDL"))
        .select_related("partner", "document")
    )
    sums = {}
    for move in moves:
        doc = move.document
        foreign = doc.amount_currency or (abs(move.amount) / doc.rate)
        entry = sums.setdefault((move.partner_id, doc.currency), {"partner": move.partner, "foreign": ZERO, "lei": ZERO, "documents": 0})
        entry["foreign"] += foreign if move.amount > 0 else -foreign
        entry["lei"] += move.amount
        entry["documents"] += 1
    rates, rows = {}, []
    for (partner_id, currency), entry in sums.items():
        if currency not in rates:
            rates[currency] = rate_types.value(rate_types.BNM, currency, day)
        rate = rates[currency]
        foreign = entry["foreign"].quantize(CENT)
        settled = abs(foreign) < SMALL
        if not settled and not rate:
            continue  # fara cursul zilei soldul in valuta nu se poate evalua
        now = ZERO if settled else (foreign * rate).quantize(CENT)
        difference = (entry["lei"] - now).quantize(CENT)
        if not difference:
            continue
        rows.append({
            "partner": partner_id, "name": entry["partner"].name, "currency": currency, "documents": entry["documents"],
            "foreign": f"{ZERO if settled else foreign:.2f}", "lei": f"{entry['lei']:.2f}", "rate": f"{rate:.4f}" if rate else "",
            "now": f"{now:.2f}", "difference": f"{difference:.2f}", "settled": settled,
        })
    rows.sort(key=lambda row: (-abs(Decimal(row["difference"])), row["name"]))
    return {"date": day, "rows": rows, "total": f"{sum((Decimal(row['difference']) for row in rows), ZERO):.2f}"}
