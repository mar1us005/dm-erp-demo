"""Pretul de vanzare dupa grila clientului.

Evidenta e in lei. Pretul unui produs poate fi scris in valuta (valuta produsului, ca in 1C); la vanzare se
calculeaza in lei la cursul implicit al zilei documentului (maib vinde; fara el, BNM), deci se schimba singur
in fiecare zi odata cu cursul.
"""
from decimal import ROUND_HALF_UP, Decimal

from core.exceptions import BusinessError

from .models import PriceList, ProductPrice

CENT = Decimal("0.01")
LEI = ("", "MDL", "LEI", "LEU", "ЛЕЙ")


def currency_of(product):
    """Codul ISO al valutei in care e scris pretul produsului; gol pentru lei. In 1C codul valutei e un numar,
    iar denumirea e „USD” sau „Lei”, deci se cauta in ambele."""
    currency = product.currency if product.currency_id else None
    if currency is None:
        return ""
    names = [str(value or "").strip().upper() for value in (currency.code, currency.name)]
    if any(name in LEI for name in names):
        return ""
    return next((name for name in names if len(name) == 3 and name.isalpha()), "")


def in_lei(product, amount, day=None):
    """(suma in lei, valuta pretului, cursul folosit). Pentru preturile in lei cursul lipseste."""
    from insights.rates import display_rate

    code = currency_of(product)
    if not code:
        return Decimal(amount).quantize(CENT, rounding=ROUND_HALF_UP), "", None
    rate, _ = display_rate(code, day)
    if rate is None:
        when = f" pentru {day:%d.%m.%Y}" if day else ""
        raise BusinessError(f"Nu este curs {code}{when}; prețul în valută al produsului „{product.name}” nu poate fi calculat în lei.")
    return (Decimal(amount) * rate).quantize(CENT, rounding=ROUND_HALF_UP), code, rate


def grid_of(partner):
    if partner is not None and partner.price_list_id:
        return partner.price_list
    return PriceList.objects.filter(is_default=True).first()


def computed(product, grid):
    """Fara pret fixat pe grila: Retail (pretul produsului) minus reducerea grilei. In valuta produsului."""
    base = product.sale_price or Decimal("0")
    if grid is None or grid.is_default:
        return base.quantize(CENT)
    return (base * (100 - grid.discount) / 100).quantize(CENT)


def listed(product, partner=None):
    """Pretul din grila clientului, in valuta in care e scris pretul produsului."""
    grid = grid_of(partner)
    if grid is not None and not grid.is_default:
        fixed = ProductPrice.objects.filter(price_list=grid, product=product).first()
        if fixed:
            return fixed.price.quantize(CENT)
    return computed(product, grid)


def price_for(product, partner=None, day=None):
    """Pretul de vanzare in lei, in ziua data (implicit azi)."""
    return in_lei(product, listed(product, partner), day)[0]
