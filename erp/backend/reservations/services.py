from collections import defaultdict
from decimal import Decimal

from django.db.models import Q, Sum

from core.exceptions import BusinessError
from documents.models import Document
from stock.services import stock_on_hand

from .models import Reservation, ReservationUse


def remaining(reservation):
    used = reservation.uses.aggregate(s=Sum("qty"))["s"] or Decimal("0")
    return reservation.qty - used


def reserved_qty(product, warehouse, at, exclude_document=None):
    """Cantitatea rezervata activ. O rezervare expirata nu mai blocheaza marfa."""
    rows = Reservation.objects.filter(product=product, warehouse=warehouse).filter(
        Q(due_date__isnull=True) | Q(due_date__gte=at)
    )
    if exclude_document is not None:
        rows = rows.exclude(document=exclude_document)
    return sum((remaining(row) for row in rows), Decimal("0"))


def required_by_product(doc):
    totals = defaultdict(Decimal)
    products = {}
    for line in doc.lines.select_related("product"):
        totals[line.product_id] += line.qty
        products[line.product_id] = line.product
    return [(products[pid], qty) for pid, qty in totals.items()]


def check_new_reservation(doc):
    for product, qty in required_by_product(doc):
        free = stock_on_hand(product, doc.warehouse, doc.date) - reserved_qty(product, doc.warehouse, doc.date)
        if qty > free:
            raise BusinessError(f"Rezerva pentru {product.name} depășește stocul disponibil.")


def _reservation_source(doc):
    source = doc.source
    return source if source and source.doc_type == "reservation" else None


def check_invoice(doc):
    source = _reservation_source(doc)
    if source:
        if source.status == Document.DRAFT:
            raise BusinessError("Rezervarea nu este înregistrată.")
        if source.partner_id != doc.partner_id or source.warehouse_id != doc.warehouse_id:
            raise BusinessError("Factura trebuie să aibă clientul și depozitul rezervării.")
    for product, qty in required_by_product(doc):
        on_hand = stock_on_hand(product, doc.warehouse, doc.date)
        free = on_hand - reserved_qty(product, doc.warehouse, doc.date, exclude_document=source)
        if qty > free and qty <= on_hand:
            raise BusinessError(f"Marfa {product.name} este rezervată.")


def create(doc):
    Reservation.objects.bulk_create(
        Reservation(
            document=doc,
            line=line,
            product_id=line.product_id,
            warehouse_id=doc.warehouse_id,
            qty=line.qty,
            due_date=doc.due_date,
        )
        for line in doc.lines.all()
    )


def cancel(doc):
    if ReservationUse.objects.filter(reservation__document=doc).exists():
        raise BusinessError("Rezervarea este folosită într-o factură.")
    Reservation.objects.filter(document=doc).delete()


def consume(doc):
    source = _reservation_source(doc)
    if not source:
        return
    for line in doc.lines.all():
        wanted = line.qty
        for row in Reservation.objects.filter(document=source, product_id=line.product_id):
            take = min(wanted, remaining(row))
            if take > 0:
                ReservationUse.objects.create(reservation=row, document=doc, qty=take)
                wanted -= take


def release(doc):
    ReservationUse.objects.filter(document=doc).delete()
