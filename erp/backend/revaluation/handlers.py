"""Reevaluarea costului, ca „Переоценка себестоимости товара” din TN: seriile alese (sau o cantitate, la marfa fara
serii) trec intr-un lot nou, cu alt cost. Schimba doar costul de gestiune din DM: nu pleaca in 1C si nu are partener."""
from core.exceptions import BusinessError
from documents.registry import REVALUE, DocumentHandler, register
from stock import services as stock


@register
class RevaluationHandler(DocumentHandler):
    code = "revaluation"
    title = "Reevaluarea costului"
    new_title = "Reevaluare nouă"
    prefix = "REV"
    stock_role = REVALUE

    def validate(self, doc):
        if not doc.warehouse_id:
            raise BusinessError("Alege depozitul în care se află marfa.")
        for line in doc.lines.select_related("product"):
            if line.price < 0:
                raise BusinessError(f"Costul pentru {line.product.name} nu poate fi negativ.")
        stock.validate_serials(doc)

    def post(self, doc):
        stock.rebuild(doc)

    def unpost(self, doc):
        stock.rebuild(doc)
