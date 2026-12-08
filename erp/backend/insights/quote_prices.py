"""Pretul propus pe oferta si pe contul de plata, din piata: cel mai mic pret al concurentilor (intai cei cu stoc)
minus cativa lei, rotunjit la 9, dar niciodata sub costul mediu + adaosul minim. Fara pret la concurenti produsul
nu primeste propunere, iar oferta ramane la pretul din fisa sau din grila clientului."""
import math
from decimal import Decimal, InvalidOperation

from django.db.models import Sum

from accounts.models import SecuritySetting
from core.exceptions import BusinessError
from stock.models import StockMove, gross_cost

from .competitors import SHOWN, SITES
from .models import CompetitorOffer

KEY = "quote_prices"
DEFAULTS = {"below": "10", "min_markup": "5", "nine": True}
CENT = Decimal("0.01")


def rule():
    stored = SecuritySetting.get(KEY) or {}
    return {**DEFAULTS, **{key: stored[key] for key in DEFAULTS if key in stored}}


def _number(value, label, low, high):
    try:
        number = Decimal(str(value).replace(",", "."))
    except InvalidOperation:
        raise BusinessError(f"{label}: scrie un număr.") from None
    if not (low <= number <= high):
        raise BusinessError(f"{label}: între {low} și {high}.")
    return f"{number.normalize():f}"


def save_rule(data):
    current = rule()
    if "below" in data:
        current["below"] = _number(data["below"], "Lei sub piață", 0, 100000)
    if "min_markup" in data:
        current["min_markup"] = _number(data["min_markup"], "Adaosul minim", 0, 1000)
    if "nine" in data:
        current["nine"] = bool(data["nine"])
    SecuritySetting.put(KEY, current)
    return current


def round_nine(value):
    """Ca in ecranul de preturi: in sus, la primul intreg terminat in 9 (2893 -> 2899); preturile mici raman."""
    if value < 20:
        return value
    whole = math.ceil(value)
    return Decimal(whole if whole % 10 == 9 else math.ceil((whole + 1) / 10) * 10 - 1)


def _markets(ids):
    best = {}
    offers = CompetitorOffer.objects.filter(product_id__in=ids, state__in=SHOWN, gone=False, price__isnull=False,
                                            currency="MDL", price__gt=0)
    for offer in offers:
        key = (not offer.in_stock, offer.price)
        if offer.product_id not in best or key < best[offer.product_id][0]:
            best[offer.product_id] = (key, offer)
    return {pid: offer for pid, (_key, offer) in best.items()}


def _costs(ids):
    rows = StockMove.objects.filter(lot__product_id__in=ids).values("lot__product_id").annotate(qty=Sum("qty"), value=gross_cost())
    return {row["lot__product_id"]: row["value"] / row["qty"] for row in rows if row["qty"] and row["qty"] > 0}


def suggest(ids):
    """{id produs: {price, source (market sau floor), market, site, site_title, in_stock, cost}} doar pentru produsele
    cu pret la concurenti. cost = costul mediu cu TVA, None fara stoc."""
    now = rule()
    below, markup = Decimal(now["below"]), Decimal(now["min_markup"])
    markets, costs = _markets(ids), _costs(ids)
    out = {}
    for pid, offer in markets.items():
        price = offer.price - below
        if now["nine"]:
            price = round_nine(price)
        source = "market"
        cost = costs.get(pid)
        if cost is not None:
            floor = cost * (1 + markup / 100)
            if now["nine"]:
                floor = round_nine(floor)
            if price < floor:
                price, source = floor, "floor"
        if price <= 0:
            continue
        out[pid] = {
            "price": f"{Decimal(price).quantize(CENT)}", "source": source, "market": f"{offer.price:.2f}", "site": offer.site,
            "site_title": SITES.get(offer.site, {}).get("title", offer.site), "in_stock": offer.in_stock,
            "cost": None if cost is None else f"{cost.quantize(CENT)}",
        }
    return out


def below_cost(doc):
    """Denumirile produselor vandute pe document sub costul lor mediu (pretul unitar cu TVA si reducere, in lei)."""
    from documents.services import line_sums

    lines = list(doc.lines.select_related("product"))
    costs = _costs([line.product_id for line in lines])
    rate = doc.rate if doc.currency != "MDL" and doc.rate else Decimal("1")
    names = []
    for line in lines:
        cost = costs.get(line.product_id)
        if cost is None or not line.qty:
            continue
        net, vat, _cut = line_sums(line.qty, line.price, line.vat_rate, line.discount, rate)
        if (net + vat) / line.qty < cost.quantize(CENT):
            names.append(line.product.name)
    return names


def last_prices(partner_id, ids, kinds=("offer", "proforma", "invoice")):
    """Ce a primit clientul ultima data, pe produs: ultimul pret oferit (oferta sau cont de plata inregistrate) si
    ultimul pret vandut (factura inregistrata), pe unitate, cu TVA si reducere, in lei."""
    from documents.models import DocumentLine

    out = {}
    lines = (DocumentLine.objects.filter(document__partner_id=partner_id, product_id__in=ids, document__status="posted",
                                         document__doc_type__in=kinds)
             .select_related("document").order_by("-document__date", "-document__id"))
    for line in lines:
        kind = "sold" if line.document.doc_type == "invoice" else "offered"
        row = out.setdefault(line.product_id, {})
        if kind in row or not line.qty:
            continue
        row[kind] = {"price": f"{((line.amount + line.vat_amount) / line.qty).quantize(CENT)}", "date": line.document.date,
                     "number": line.document.number, "id": line.document_id}
    return out
