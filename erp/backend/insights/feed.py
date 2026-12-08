"""Fluxul pentru magazinul online: cod, denumire, stoc liber si pret Retail. Fara serii si fara costuri.

Stoc liber = stocul din toate depozitele minus rezervarile inca nefolosite.
Accesul se face cu o cheie secreta pe care administratorul o poate reinnoi.
"""
import secrets
from decimal import Decimal

from django.db.models import Sum

from accounts.models import SecuritySetting
from catalog.models import Product
from documents.models import Document
from reservations.models import Reservation
from stock.models import StockMove

KEY = "site_feed_key"
ENABLED = "site_feed_enabled"


def enabled():
    return bool(SecuritySetting.get(ENABLED, True))


def switch(on):
    SecuritySetting.put(ENABLED, bool(on))
    return enabled()


def key():
    value = SecuritySetting.get(KEY)
    if not value:
        value = renew()
    return value


def renew():
    value = secrets.token_urlsafe(24)
    SecuritySetting.put(KEY, value)
    return value


def valid(candidate):
    return enabled() and bool(candidate) and secrets.compare_digest(str(candidate), key())


def _plain(value):
    return f"{value.normalize():f}"


def rows():
    on_hand = dict(StockMove.objects.values("lot__product_id").annotate(q=Sum("qty")).values_list("lot__product_id", "q"))
    reserved = {}
    active = Reservation.objects.filter(document__status__in=(Document.POSTED, Document.PROTECTED)).annotate(used=Sum("uses__qty"))
    for item in active:
        left = item.qty - (item.used or 0)
        if left > 0:
            reserved[item.product_id] = reserved.get(item.product_id, Decimal("0")) + left
    result = []
    rates = {}

    def lei(product):
        """Pretul pentru site e in lei: cel scris in valuta se calculeaza la cursul implicit de azi; fara curs, 0."""
        from catalog.prices import currency_of
        from insights.rates import display_rate

        price = product.sale_price or Decimal("0")
        code = currency_of(product)
        if not code:
            return price
        if code not in rates:
            rates[code] = display_rate(code)[0]
        return price * rates[code] if rates[code] else Decimal("0")

    for product in Product.objects.filter(disabled=False, kind=Product.GOODS).select_related("currency").order_by("code"):
        free = max(Decimal("0"), (on_hand.get(product.id) or Decimal("0")) - reserved.get(product.id, Decimal("0")))
        result.append({
            "code": product.code,
            "name": product.name,
            "stock": _plain(free),
            "price": f"{lei(product):.2f}",
        })
    return result
