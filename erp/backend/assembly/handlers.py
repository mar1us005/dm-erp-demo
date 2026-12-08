"""Asamblarea calculatoarelor din componente si dezasamblarea lor.

Randurile au rol: "consume" iese din stoc (componentele, sau calculatorul la dezasamblare),
"produce" intra in stoc. Un serviciu consumat (de exemplu "Asamblarea computerului") adauga
manopera la cost. Costul produsului = costul real al componentelor + manopera.
"""
from catalog.models import Product
from core.exceptions import BusinessError
from documents.registry import ASSEMBLY, DocumentHandler, register
from stock import services as stock
from stock.models import SerialNumber


class AssemblyBase(DocumentHandler):
    stock_role = ASSEMBLY
    consumes = "componentă"
    produces = "rezultat"

    def validate(self, doc):
        if not doc.warehouse_id:
            raise BusinessError("Alege depozitul.")
        lines = list(doc.lines.select_related("product"))
        consumed = [line for line in lines if line.role == "consume"]
        produced = [line for line in lines if line.role == "produce"]
        if any(line.role not in ("consume", "produce") for line in lines):
            raise BusinessError("Fiecare rând trebuie să fie componentă sau rezultat.")
        if not [line for line in consumed if line.product.kind != Product.SERVICE]:
            raise BusinessError(f"Adaugă cel puțin o {self.consumes} din stoc.")
        if not produced:
            raise BusinessError(f"Adaugă {self.produces}.")
        if any(line.product.kind == Product.SERVICE for line in produced):
            raise BusinessError("Un serviciu nu se poate produce.")
        if {line.product_id for line in produced} & {line.product_id for line in consumed}:
            raise BusinessError("Același produs nu poate fi și consumat, și produs.")
        stock.validate_serials(doc)
        for line in produced:
            for number in line.serial_numbers:
                existing = SerialNumber.objects.select_related("sold_line__document").filter(
                    product_id=line.product_id, number=number,
                ).first()
                if existing and not stock.reusable_serial(existing, doc):
                    raise BusinessError(f"Seria {number} există deja.")

    def post(self, doc):
        stock.rebuild(doc)

    def unpost(self, doc):
        stock.rebuild(doc)


@register
class AssemblyHandler(AssemblyBase):
    code = "assembly"
    title = "Asamblare"
    new_title = "Asamblare nouă"
    prefix = "ASM"
    consumes = "componentă"
    produces = "produsul asamblat"


@register
class DisassemblyHandler(AssemblyBase):
    code = "disassembly"
    title = "Dezasamblare"
    new_title = "Dezasamblare nouă"
    prefix = "DSM"
    consumes = "piesă de dezasamblat"
    produces = "componentele rezultate"
