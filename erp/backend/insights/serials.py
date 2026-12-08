"""Registrul seriilor: starea, costul in lei si dolari, zilele in depozit si marja la vanzare."""
from datetime import date as Date
from decimal import Decimal

from django.db.models import Sum

from core.exceptions import BusinessError
from documents.models import Document, LineSerial
from reservations.models import Reservation
from stock.models import SerialNumber

from .rates import display_rate

CENT = Decimal("0.01")
IN_STOCK, RESERVED, SOLD, RMA, SCRAPPED = "În stoc", "Rezervat", "Vândut", "În garanție (RMA)", "Casat"
STATUSES = (IN_STOCK, RESERVED, RMA, SOLD, SCRAPPED)


def _reserved():
    """(produs, serie) de pe rezervarile inregistrate care mai au cantitate nefolosita."""
    open_lines = []
    active = Reservation.objects.filter(document__status__in=(Document.POSTED, Document.PROTECTED))
    for reservation in active.annotate(used=Sum("uses__qty")):
        if reservation.qty - (reservation.used or 0) > 0:
            open_lines.append(reservation.line_id)
    return set(LineSerial.objects.filter(line_id__in=open_lines).values_list("line__product_id", "number"))


def status_of(serial, reserved):
    if serial.sold_line_id:
        return SCRAPPED if serial.sold_line.document.doc_type == "inventory" else SOLD
    if serial.rma_at:
        return RMA
    if (serial.product_id, serial.number) in reserved:
        return RESERVED
    return IN_STOCK


def _usd_rates():
    cache = {}

    def usd(day):
        if day not in cache:
            cache[day] = display_rate("USD", day)[0]
        return cache[day]

    return usd


def rows(q="", status="", product=None, today=None, with_cost=True, limit=2000):
    today = today or Date.today()
    reserved = _reserved()
    usd = _usd_rates()
    serials = SerialNumber.objects.select_related(
        "product", "lot__warehouse", "origin_lot__document", "sold_line__document__partner",
    ).order_by("origin_lot__age_date", "number")
    if q:
        serials = serials.filter(number__icontains=q) | serials.filter(product__name__icontains=q)
    if product:
        serials = serials.filter(product_id=product)
    result = []
    for serial in serials:
        state = status_of(serial, reserved)
        if status and state != status:
            continue
        origin = serial.origin_lot
        # Costul de acum: cel al lotului in care se afla seria (dupa reevaluare, cel nou).
        cost = unit_cost(serial.lot)
        sale = serial.sold_line.document if serial.sold_line_id else None
        until = sale.date if sale else today
        row = {
            "id": serial.id,
            "number": serial.number,
            "product": serial.product_id,
            "product_name": serial.product.name,
            "warehouse_name": serial.lot.warehouse.name,
            "status": state,
            "received": origin.date,
            "receipt": origin.document.number,
            "days": (until - origin.age_date).days,
            "sale": sale.number if sale else "",
            "sale_date": sale.date if sale else None,
            "client": sale.partner.name if sale and sale.partner else "",
            "rma_at": serial.rma_at,
            "rma_note": serial.rma_note,
            "cost": None, "cost_usd": None, "sale_price": None, "margin": None,
        }
        if with_cost:
            rate = usd(origin.date)
            row["cost"] = cost
            row["cost_usd"] = (cost / rate).quantize(CENT) if rate else None
            if sale and state == SOLD:
                line = serial.sold_line
                price = (line.gross / line.qty).quantize(CENT) if line.qty else Decimal("0.00")
                row["sale_price"] = price
                row["margin"] = price - cost
        result.append(row)
        if len(result) >= limit:
            break
    return result


def unit_cost(lot):
    """Costul unei bucati din lot, cu TVA."""
    return (lot.cost * lot.vat_factor / lot.qty).quantize(CENT) if lot.qty else Decimal("0.00")


def cost_history(serial):
    """Cum s-a format costul seriei: intrarea si fiecare reevaluare, cele mai vechi primele. Transferurile si
    retururile muta seria, dar nu ii schimba costul, deci nu apar."""
    steps, lot = [], serial.lot
    while lot is not None:
        if lot.origin_lot_id is None or lot.document.doc_type == "revaluation":
            steps.append({
                "date": lot.date, "cost": unit_cost(lot), "document": lot.document_id,
                "number": lot.document.number, "doc_type": lot.document.doc_type,
            })
        lot = lot.origin_lot
    return steps[::-1]


def counts():
    reserved = _reserved()
    totals = dict.fromkeys(STATUSES, 0)
    for serial in SerialNumber.objects.select_related("sold_line__document"):
        totals[status_of(serial, reserved)] += 1
    return totals


def send_to_rma(serial, note, day=None):
    if serial.sold_line_id:
        raise BusinessError("Seria este vândută. Garanția clientului se face din retur.")
    if serial.rma_at:
        raise BusinessError("Seria este deja trimisă în garanție.")
    serial.rma_at = day or Date.today()
    serial.rma_note = (note or "").strip()[:250]
    serial.save(update_fields=["rma_at", "rma_note"])


def back_from_rma(serial):
    if not serial.rma_at:
        raise BusinessError("Seria nu este în garanție.")
    serial.rma_at, serial.rma_note = None, ""
    serial.save(update_fields=["rma_at", "rma_note"])
