from decimal import Decimal

from core.exceptions import BusinessError
from documents.registry import IN, RETURN_OUT, DocumentHandler, register
from documents.services import check_source, remaining_lines
from reservations import services as reservations
from settlements import services as settlements
from stock import services as stock


@register
class ReceiptHandler(DocumentHandler):
    code = "receipt"
    title = "Intrare marfă"
    new_title = "Intrare nouă"
    prefix = "REC"
    stock_role = IN
    derives = ("vendor_return",)

    def derive_lines(self, doc, doc_type):
        return remaining_lines(doc, doc_type)

    def validate(self, doc):
        if not doc.partner_id or not doc.warehouse_id:
            raise BusinessError("Alege furnizorul și depozitul.")
        from documents.details import clean_costs

        for row in clean_costs((doc.details or {}).get("costs") or []):
            if not row["partner"] or Decimal(row["amount"]) <= 0:
                raise BusinessError("Fiecare cheltuială pe intrare are nevoie de agent și de sumă.")
        stock.validate_new_serials(doc)

    def post(self, doc):
        stock.receive(doc)
        settlements.book(doc, -doc.total)
        # „Preț de vânzare nou” de pe rand devine pretul produsului, ca in TN.
        for line in doc.lines.filter(new_sale_price__gt=0).select_related("product"):
            if line.product.sale_price != line.new_sale_price:
                line.product.sale_price = line.new_sale_price
                line.product.save(update_fields=["sale_price"])

    def unpost(self, doc):
        stock.cancel_receipt(doc)
        settlements.clear(doc)


@register
class ReceiptCostHandler(DocumentHandler):
    """Cheltuiala pe intrare (transport, vama): datoria noastra catre transportator sau declarant. Se creeaza singura la
    inregistrarea intrarii si dispare la anularea ei; in 1C pleaca impreuna cu intrarea, ca „Дополнительные расходы”."""

    code = "receipt_cost"
    title = "Cheltuială pe intrare"
    prefix = "CHI"
    uses_lines = False
    needs_source = True

    def validate(self, doc):
        if not doc.partner_id or doc.total <= 0:
            raise BusinessError("Cheltuiala pe intrare are nevoie de agent și de sumă.")

    def post(self, doc):
        settlements.book(doc, -doc.total)

    def unpost(self, doc):
        settlements.clear(doc)


@register
class VendorReturnHandler(DocumentHandler):
    code = "vendor_return"
    title = "Retur la furnizor"
    prefix = "RFZ"
    stock_role = RETURN_OUT
    needs_source = True

    def prepare(self, doc):
        """Seria returnata pleaca la costul ei din intrare, nu la media randului. Un pret schimbat de mana ramane."""
        if doc.source_id is None:
            return
        costs = {}
        for line in doc.source.lines.prefetch_related("line_serials"):
            for item in line.line_serials.all():
                if item.cost is not None:
                    costs[(line.product_id, item.number)] = (item.cost, line.price)
        if not costs:
            return
        for line in doc.lines.prefetch_related("line_serials"):
            found = [costs.get((line.product_id, item.number)) for item in line.line_serials.all()]
            if not found or None in found or any(price != line.price for _cost, price in found):
                continue
            for item, (cost, _price) in zip(line.line_serials.all(), found):
                item.cost = cost
                item.save(update_fields=["cost"])

    def validate(self, doc):
        check_source(doc, "receipt", "Returul la furnizor se creează dintr-o intrare de marfă înregistrată.")
        if not doc.warehouse_id:
            raise BusinessError("Alege depozitul.")
        stock.validate_serials(doc)
        reservations.check_invoice(doc)

    def post(self, doc):
        stock.rebuild(doc)
        settlements.book(doc, doc.total)

    def unpost(self, doc):
        stock.rebuild(doc)
        settlements.clear(doc)
