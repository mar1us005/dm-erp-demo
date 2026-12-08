from core.exceptions import BusinessError
from documents.registry import TRANSFER, DocumentHandler, register
from reservations import services as reservations
from stock import services as stock


@register
class TransferHandler(DocumentHandler):
    code = "transfer"
    title = "Transfer"
    new_title = "Transfer nou"
    prefix = "TRF"
    stock_role = TRANSFER

    def validate(self, doc):
        if not doc.warehouse_id or not doc.to_warehouse_id:
            raise BusinessError("Alege depozitul sursă și depozitul destinație.")
        if doc.warehouse_id == doc.to_warehouse_id:
            raise BusinessError("Depozitele trebuie să fie diferite.")
        stock.validate_serials(doc)
        reservations.check_invoice(doc)

    def post(self, doc):
        stock.rebuild(doc)

    def unpost(self, doc):
        stock.rebuild(doc)
