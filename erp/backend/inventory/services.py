from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum

from core.exceptions import BusinessError
from documents.models import Document, DocumentLine, LineSerial
from stock.models import SerialNumber, StockMove


@transaction.atomic
def fill_from_stock(doc, blind=False):
    """Completeaza ciorna cu stocul la data documentului.

    blind = numaratoare oarba: cantitatea numarata incepe de la zero.
    """
    doc.refresh_from_db()
    if doc.doc_type != "inventory" or doc.status != Document.DRAFT:
        raise BusinessError("Se completează doar inventarierile în ciornă.")
    if not doc.warehouse_id:
        raise BusinessError("Alege depozitul.")
    rows = (
        StockMove.objects.filter(lot__warehouse_id=doc.warehouse_id, date__lte=doc.date)
        .values("lot__product_id", "lot__product__tracks_serials", "lot__product__name")
        .annotate(qty=Sum("qty"))
        .filter(qty__gt=0)
        .order_by("lot__product__name")
    )
    doc.lines.all().delete()
    for row in rows:
        line = DocumentLine.objects.create(
            document=doc,
            product_id=row["lot__product_id"],
            qty=Decimal("0") if blind else row["qty"],
            book_qty=row["qty"],
            price=Decimal("0"),
        )
        if row["lot__product__tracks_serials"] and not blind:
            serials = SerialNumber.objects.filter(
                Q(sold_line__isnull=True) | Q(sold_line__document__date__gt=doc.date),
                product_id=row["lot__product_id"],
                lot__warehouse_id=doc.warehouse_id,
                lot__date__lte=doc.date,
            )
            LineSerial.objects.bulk_create(LineSerial(line=line, number=item.number) for item in serials)
    return doc
