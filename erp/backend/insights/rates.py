"""Cursul valutar al zilei. Sunt doua, cu rosturi diferite:

- `rate_for`: cursul documentelor de bani (incasari, plati, extrase trimise in 1C). Este cel oficial BNM, cum cere
  contabilitatea; se descarca singur daca ziua lipseste.
- `display_rate`: cursul implicit pentru afisare si calcule (coloanele proprii, lista de valute, costul in USD din
  rapoarte). Este cursul maib, citit odata cu cel al celorlalte banci; cand lipseste, ramane cel BNM.
"""
from decimal import Decimal

from django.conf import settings

from .bnm import ensure, rate_on


def _bnm(currency, day):
    rate = rate_on(currency, day)
    if rate is None:
        ensure({day})
        rate = rate_on(currency, day)
    return rate


def _bank(currency, day):  # pragma: no cover - se completeaza la conectarea bancii
    raise NotImplementedError("API-ul bancii nu este conectat încă.")


SOURCES = {"bnm": _bnm, "bank": _bank}
# Banca firmei: cursul ei este cel implicit la afisare.
DEFAULT_BANK = "maib"


def display_rate(currency, day=None, side="sell"):
    """(lei pentru o unitate, sursa) pentru afisare si calcule: cursul maib valabil in ziua data, altfel BNM.

    side="sell": cat te costa valuta (banca o vinde), pentru calcule si plati; side="buy": cat iti da banca pe ea,
    pentru incasari. Sursa e "maib" sau "bnm"; pentru lei, cursul e 1 si sursa goala.
    """
    from datetime import date as Date

    from .models import BankRate

    if not currency or currency == "MDL":
        return Decimal("1"), ""
    day = day or Date.today()
    row = BankRate.objects.filter(name__iexact=DEFAULT_BANK, code=currency, date__lte=day).order_by("-date").first()
    value = getattr(row, side, None) if row is not None else None
    if value is not None:
        return value, DEFAULT_BANK
    return rate_on(currency, day), "bnm"


def source_name():
    return getattr(settings, "RATE_SOURCE", "bnm")


def rate_for(currency, day):
    """Lei pentru o unitate de valuta in ziua data; 1 pentru lei; None daca nu se gaseste."""
    if not currency or currency == "MDL":
        return Decimal("1")
    rate = SOURCES.get(source_name(), _bnm)(currency, day)
    return Decimal(rate).quantize(Decimal("0.0001")) if rate is not None else None
