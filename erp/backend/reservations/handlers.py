from core.exceptions import BusinessError
from documents.registry import DocumentHandler, register

from . import services
from .models import Reservation


@register
class ReservationHandler(DocumentHandler):
    code = "reservation"
    title = "Rezervare"
    new_title = "Rezervare nouă"
    prefix = "REZ"
    derives = ("invoice",)

    def derive_lines(self, doc, doc_type):
        rows = Reservation.objects.filter(document=doc).select_related("line__product")
        return [(row.line, services.remaining(row)) for row in rows]

    def validate(self, doc):
        if not doc.partner_id or not doc.warehouse_id:
            raise BusinessError("Alege clientul și depozitul.")
        services.check_new_reservation(doc)

    def post(self, doc):
        services.create(doc)

    def unpost(self, doc):
        services.cancel(doc)
