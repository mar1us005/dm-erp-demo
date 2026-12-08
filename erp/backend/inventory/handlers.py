from core.exceptions import BusinessError
from documents.models import Document
from documents.registry import INVENTORY, DocumentHandler, register
from stock import services as stock


@register
class InventoryHandler(DocumentHandler):
    code = "inventory"
    title = "Inventariere"
    new_title = "Inventariere nouă"
    prefix = "INV"
    stock_role = INVENTORY
    allows_zero_qty = True

    def validate(self, doc):
        if not doc.warehouse_id:
            raise BusinessError("Alege depozitul.")
        if not doc.category_id:
            raise BusinessError("Alege articolul de cheltuială.")
        seen = set()
        for line in doc.lines.select_related("product"):
            if line.product_id in seen:
                raise BusinessError(f"Produsul {line.product.name} apare de două ori.")
            seen.add(line.product_id)
        stock.validate_serials(doc)

    def post(self, doc):
        stock.rebuild(doc)

    def unpost(self, doc):
        stock.rebuild(doc)
        Document.objects.filter(pk=doc.pk).update(total=0)
