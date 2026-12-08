"""Uneltele listei de produse: rezervat si disponibil, ultima intrare, stocul minim, De comandat,
fisa produsului si modificarea in bloc.

Costul si pretul de intrare le vede doar cine are domeniul Produse; marja, doar cine vede banii.
"""
from datetime import date as Date
from decimal import Decimal

from django.db import transaction
from django.db.models import Max, Q, Sum

from core.exceptions import BusinessError
from documents.models import Document, DocumentLine
from reservations.models import Reservation
from stock.models import StockMove, gross_cost

ACTIVE = (Document.POSTED, Document.PROTECTED)
ZERO = Decimal("0")
VENDOR_SIDE = ("receipt", "vendor_return")


def reserved_by_product(today=None, product_ids=None):
    """Cantitatea inca rezervata: rezervarile neexpirate, minus ce au consumat facturile."""
    today = today or Date.today()
    rows = Reservation.objects.filter(document__status__in=ACTIVE).filter(Q(due_date__isnull=True) | Q(due_date__gte=today))
    if product_ids is not None:
        rows = rows.filter(product_id__in=product_ids)
    totals = {}
    for row in rows.annotate(used=Sum("uses__qty")):
        left = row.qty - (row.used or ZERO)
        if left > 0:
            totals[row.product_id] = totals.get(row.product_id, ZERO) + left
    return totals


def last_receipts(product_ids=None):
    """Ultima intrare de la furnizor pe produs: data, pretul fara TVA si furnizorul."""
    lines = (
        DocumentLine.objects.filter(document__doc_type="receipt", document__status__in=ACTIVE)
        .select_related("document__partner").order_by("product_id", "-document__date", "-id")
    )
    if product_ids is not None:
        lines = lines.filter(product_id__in=product_ids)
    found = {}
    for line in lines:
        found.setdefault(line.product_id, line)
    return found


def last_moves():
    return dict(StockMove.objects.values("lot__product_id").annotate(last=Max("date")).values_list("lot__product_id", "last"))


def stock_by_product(product_ids=None):
    moves = StockMove.objects.all()
    if product_ids is not None:
        moves = moves.filter(lot__product_id__in=product_ids)
    return dict(moves.values("lot__product_id").annotate(q=Sum("qty")).values_list("lot__product_id", "q"))


def extra_columns(rows, shows_cost):
    """Se adauga la coloanele Stoc: rezervat, disponibil, ultima miscare si ultima intrare."""
    reserved, receipts, moved = reserved_by_product(), last_receipts(), last_moves()
    for row in rows:
        held = reserved.get(row["id"], ZERO)
        row["reserved"] = f"{held:.3f}"
        row["available"] = f"{Decimal(row['stock']) - held:.3f}"
        row["last_move"] = moved[row["id"]].isoformat() if row["id"] in moved else None
        line = receipts.get(row["id"])
        row["last_in_date"] = line.document.date.isoformat() if line else None
        row["last_in_price"] = f"{line.price:.2f}" if line and shows_cost else None
        row["last_in_vendor"] = line.document.partner.name if line and shows_cost and line.document.partner else None
        # Contul contabil de la ultima intrare: se propune pe randul nou, ca sa nu fie ales de fiecare data.
        row["last_in_account"] = line.account if line else ""
    return rows


def reorder_rows(shows_cost):
    """Produsele cu stoc minim la care disponibilul a scazut sub minim, cu ultimul furnizor si pret."""
    from .models import Product

    products = list(Product.objects.filter(min_stock__isnull=False, disabled=False).order_by("code"))
    ids = [p.id for p in products]
    stock, reserved, receipts = stock_by_product(ids), reserved_by_product(product_ids=ids), last_receipts(ids)
    rows = []
    for product in products:
        available = (stock.get(product.id) or ZERO) - reserved.get(product.id, ZERO)
        if available >= product.min_stock:
            continue
        line = receipts.get(product.id)
        partner = line.document.partner if line else None
        rows.append({
            "id": product.id, "code": product.code, "name": product.name,
            "min_stock": f"{product.min_stock:.3f}", "available": f"{available:.3f}",
            "needed": f"{product.min_stock - available:.3f}",
            "vendor": partner.id if partner and shows_cost else None,
            "vendor_name": partner.name if partner and shows_cost else None,
            "last_price": f"{line.price:.2f}" if line and shows_cost else None,
        })
    return rows


@transaction.atomic
def draft_receipt(partner, items, warehouse, company, user):
    """Ciorna de intrare din lista De comandat; pretul propus e ultimul pret de intrare."""
    from .models import Product

    if not items:
        raise BusinessError("Alege cel puțin un produs.")
    receipts = last_receipts([item["product"] for item in items])
    doc = Document.objects.create(company=company, doc_type="receipt", date=Date.today(), partner=partner, warehouse=warehouse, seller=user)
    for item in items:
        product = Product.objects.get(pk=item["product"])
        qty = Decimal(str(item["qty"]))
        if qty <= 0:
            raise BusinessError(f"Cantitatea pentru {product.name} trebuie să fie mai mare ca zero.")
        last = receipts.get(product.id)
        price = last.price if last else ZERO
        DocumentLine.objects.create(
            document=doc, product=product, qty=qty, price=price, vat_rate=product.vat_rate,
        )
    return doc


@transaction.atomic
def serials_on_everywhere(apply=False):
    """Porneste evidenta pe serii la toate marfurile care nu o au si nu au istoric de stoc.

    Produsele cu miscari raman cum sunt: stocul lor exista fara serii. Cele deja sincronizate cu 1C raman
    sincronizate; schimbarea e doar a aplicatiei si nu trebuie sa le retrimita.
    """
    from sync1c import services as sync
    from sync1c.models import ExchangeItem

    from .models import Product

    goods = Product.objects.filter(kind=Product.GOODS, tracks_serials=False)
    with_history = set(StockMove.objects.filter(lot__product__in=goods).values_list("lot__product_id", flat=True))
    result = {"changed": goods.exclude(pk__in=with_history).count(), "with_history": len(with_history)}
    if not apply:
        return result
    products = {product.pk: product for product in goods.exclude(pk__in=with_history)}
    items = ExchangeItem.objects.filter(kind="product", state=ExchangeItem.CONFIRMED, object_id__in=list(products))
    untouched = [item for item in items if item.payload_hash == sync._hash(sync._product(products[item.object_id]))]
    Product.objects.filter(pk__in=list(products)).update(tracks_serials=True)
    for item in untouched:
        product = products[item.object_id]
        product.tracks_serials = True
        item.payload_hash = sync._hash(sync._product(product))
    ExchangeItem.objects.bulk_update(untouched, ["payload_hash"], batch_size=500)
    return result


BULK_FIELDS = ("warranty_months", "tracks_serials", "vat", "disabled", "min_stock")


@transaction.atomic
def bulk_update(ids, changes):
    """Aceeasi schimbare pe mai multe produse. Seriile nu se pornesc/opresc la produsele cu istoric de stoc."""
    from sync1c.services import queue_product

    from .models import Product, VatRate

    unknown = set(changes) - set(BULK_FIELDS)
    if unknown or not changes:
        raise BusinessError("Se pot schimba în bloc doar garanția, seriile, TVA-ul, stocul minim și starea.")
    values = dict(changes)
    if "vat" in values:
        values["vat"] = VatRate.objects.filter(pk=values["vat"]).first()
        if values["vat"] is None:
            raise BusinessError("Alege o cotă TVA din listă.")
    if "min_stock" in values:
        values["min_stock"] = Decimal(str(values["min_stock"])) if values["min_stock"] not in (None, "") else None
    if "warranty_months" in values and values["warranty_months"] in ("", None):
        values["warranty_months"] = None
    with_history = set(StockMove.objects.filter(lot__product_id__in=ids).values_list("lot__product_id", flat=True))
    changed, skipped = 0, []
    for product in Product.objects.filter(pk__in=ids).order_by("code"):
        if "tracks_serials" in values and product.tracks_serials != values["tracks_serials"] and product.id in with_history:
            skipped.append(product.name)
            continue
        for field, value in values.items():
            setattr(product, field, value)
        if "vat" in values:
            product.vat_rate = values["vat"].rate
        product.save()
        queue_product(product)
        changed += 1
    return {"changed": changed, "skipped": skipped}


def card(product, shows_cost, shows_money):
    """Fisa produsului: stocul pe depozite, toate miscarile cu soldul, seriile, rezervarile, ultima intrare si marja."""
    from insights import profit, serials

    moves = (
        StockMove.objects.filter(lot__product=product)
        .values(
            "document_id", "document__doc_type", "document__number", "document__date", "document__partner__name", "lot__warehouse__name",
        )
        .annotate(qty=Sum("qty"), cost=gross_cost()).order_by("document__date", "document_id", "lot__warehouse__name")
    )
    balance, history = ZERO, []
    for move in moves:
        balance += move["qty"]
        row = {
            "document": move["document_id"], "doc_type": move["document__doc_type"], "number": move["document__number"],
            "date": move["document__date"], "warehouse": move["lot__warehouse__name"],
            # Furnizorii sunt informatie de achizitie: ii vede doar cine vede costurile.
            "partner": (move["document__partner__name"] or "") if shows_cost or move["document__doc_type"] not in VENDOR_SIDE else "",
            "qty": f"{move['qty']:.3f}", "balance": f"{balance:.3f}",
        }
        if shows_cost:
            row["cost"] = f"{move['cost']:.2f}"
        history.append(row)
    places = (
        StockMove.objects.filter(lot__product=product).values("lot__warehouse__name")
        .annotate(qty=Sum("qty")).order_by("lot__warehouse__name")
    )
    held = Reservation.objects.filter(product=product, document__status__in=ACTIVE).filter(
        Q(due_date__isnull=True) | Q(due_date__gte=Date.today())
    ).select_related("document__partner").annotate(used=Sum("uses__qty"))
    reservations = [
        {
            "document": r.document_id, "number": r.document.number, "partner": r.document.partner.name if r.document.partner else "",
            "qty": f"{r.qty - (r.used or ZERO):.3f}", "due_date": r.due_date,
        }
        for r in held if r.qty - (r.used or ZERO) > 0
    ]
    reserved = sum((Decimal(r["qty"]) for r in reservations), ZERO)
    last = last_receipts([product.id]).get(product.id)
    margin = None
    if shows_money:
        totals = {"revenue": ZERO, "cost": ZERO}
        for line in profit._lines(Date(2000, 1, 1), Date.today()).filter(product=product):
            sign = profit.SALES[line.document.doc_type]
            totals["revenue"] += line.gross * sign
            totals["cost"] += -line.moved
        revenue = totals["revenue"]
        margin = {
            "revenue": f"{revenue:.2f}", "cost": f"{totals['cost']:.2f}", "margin": f"{revenue - totals['cost']:.2f}",
            "percent": f"{(revenue - totals['cost']) / revenue * 100:.1f}" if revenue else None,
        }
    serial_rows = []
    if product.tracks_serials:
        for row in serials.rows(product=product.id, with_cost=shows_cost, limit=500):
            serial_rows.append({"number": row["number"], "status": row["status"], "warehouse": row["warehouse_name"]})
    return {
        "id": product.id, "code": product.code, "name": product.name, "unit": product.unit,
        "tracks_serials": product.tracks_serials, "warranty_months": product.warranty_months,
        "min_stock": f"{product.min_stock:.3f}" if product.min_stock is not None else None,
        "stock": f"{balance:.3f}", "reserved": f"{reserved:.3f}", "available": f"{balance - reserved:.3f}",
        "places": [{"warehouse": p["lot__warehouse__name"], "qty": f"{p['qty']:.3f}"} for p in places if p["qty"]],
        "moves": history, "reservations": reservations, "serials": serial_rows,
        "last_in": {
            "date": last.document.date, "price": f"{last.price:.2f}", "vendor": last.document.partner.name if last.document.partner else "",
            "document": last.document_id,
        } if last and shows_cost else None,
        "margin": margin,
        "onec": _onec(product, shows_cost),
    }


def _onec(product, shows_cost):
    """Soldul din contabilitatea 1C (contul 217) la ultima sincronizare; costul doar pentru cine il vede."""
    from sync1c.models import OneCBalance

    balance = OneCBalance.objects.filter(code=product.code).first()
    if balance is None:
        return None
    rate = 1 + (product.vat_rate or 0) / 100
    cost = balance.amount / balance.qty * rate if balance.qty > 0 else None
    return {
        "qty": f"{balance.qty:.3f}", "read_at": balance.read_at,
        "cost_vat": f"{cost:.2f}" if cost is not None and shows_cost else None,
        "value_vat": f"{balance.amount * rate:.2f}" if shows_cost else None,
    }


def movement(product, date_from=None, date_to=None, warehouse=None, shows_cost=False):
    """Miscarea produsului, ca „Движение товара” din TN: soldul la inceputul perioadei, fiecare document cu
    intrarea, iesirea si soldul dupa el, apoi soldul final. Optional pe un singur depozit."""
    moves = StockMove.objects.filter(lot__product=product)
    if warehouse:
        moves = moves.filter(lot__warehouse_id=warehouse)
    before = moves.filter(date__lt=date_from) if date_from else moves.none()
    opening = before.aggregate(q=Sum("qty"), c=gross_cost())
    balance, value = opening["q"] or ZERO, opening["c"] or ZERO
    start = {"qty": f"{balance:.3f}", **({"value": f"{value:.2f}"} if shows_cost else {})}
    if date_from:
        moves = moves.filter(date__gte=date_from)
    if date_to:
        moves = moves.filter(date__lte=date_to)
    rows = (
        moves.values(
            "document_id", "document__doc_type", "document__number", "document__date", "document__partner__name", "lot__warehouse__name",
        )
        .annotate(qty=Sum("qty"), cost=gross_cost()).order_by("document__date", "document_id", "lot__warehouse__name")
    )
    history, came, went = [], ZERO, ZERO
    for move in rows:
        if not move["qty"]:
            continue
        balance += move["qty"]
        value += move["cost"]
        came += max(move["qty"], ZERO)
        went += max(-move["qty"], ZERO)
        row = {
            "document": move["document_id"], "doc_type": move["document__doc_type"], "number": move["document__number"],
            "date": move["document__date"], "warehouse": move["lot__warehouse__name"],
            "partner": (move["document__partner__name"] or "") if shows_cost or move["document__doc_type"] not in VENDOR_SIDE else "",
            "in": f"{max(move['qty'], ZERO):.3f}", "out": f"{max(-move['qty'], ZERO):.3f}", "balance": f"{balance:.3f}",
        }
        if shows_cost:
            row["cost"] = f"{abs(move['cost']):.2f}"
            row["value"] = f"{value:.2f}"
        history.append(row)
    end = {"qty": f"{balance:.3f}", **({"value": f"{value:.2f}"} if shows_cost else {})}
    return {
        "product": product.id, "code": product.code, "name": product.name, "unit": product.unit,
        "opening": start, "rows": history, "closing": end, "in": f"{came:.3f}", "out": f"{went:.3f}",
    }
