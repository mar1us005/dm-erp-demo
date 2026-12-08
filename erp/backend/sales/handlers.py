from datetime import timedelta

from core.exceptions import BusinessError
from documents.registry import OUT, RETURN_IN, DocumentHandler, register
from documents.services import check_source, remaining_lines
from efactura import services as efactura
from reservations import services as reservations
from settlements import services as settlements
from stock import services as stock


@register
class InvoiceHandler(DocumentHandler):
    code = "invoice"
    title = "Factură"
    new_title = "Factură nouă"
    prefix = "FAC"
    stock_role = OUT
    payable = True
    derives = ("client_return",)

    def derive_lines(self, doc, doc_type):
        return remaining_lines(doc, doc_type)

    def validate(self, doc):
        if not doc.partner_id or not doc.warehouse_id:
            raise BusinessError("Alege clientul și depozitul.")
        settlements.check_credit(doc.partner, doc.total)
        stock.validate_serials(doc)
        reservations.check_invoice(doc)

    def post(self, doc):
        stock.rebuild(doc)
        reservations.consume(doc)
        settlements.book(doc, doc.total)
        # Scadenta: daca nu e scrisa de mana, vine din termenul de plata al contractului.
        if doc.due_date is None and doc.contract_id and doc.contract.payment_days:
            doc.due_date = doc.date + timedelta(days=doc.contract.payment_days)
            type(doc).objects.filter(pk=doc.pk).update(due_date=doc.due_date)

    def unpost(self, doc):
        efactura.ensure_can_unpost(doc)
        stock.rebuild(doc)
        reservations.release(doc)
        settlements.clear(doc)


@register
class SaleExpenseHandler(DocumentHandler):
    """Cheltuiala aditionala a unei facturi: datoria noastra catre agentul ales. Se creeaza singura la inregistrarea
    facturii si dispare la anularea ei."""

    code = "sale_expense"
    title = "Cheltuială pe factură"
    prefix = "CHF"
    uses_lines = False
    needs_source = True

    def validate(self, doc):
        if not doc.partner_id or doc.total <= 0:
            raise BusinessError("Cheltuiala adițională are nevoie de agent și de sumă.")

    def post(self, doc):
        settlements.book(doc, -doc.total)

    def unpost(self, doc):
        settlements.clear(doc)


@register
class ClientReturnHandler(DocumentHandler):
    code = "client_return"
    title = "Retur de la client"
    prefix = "RCL"
    stock_role = RETURN_IN
    needs_source = True

    def validate(self, doc):
        check_source(doc, "invoice", "Returul de la client se creează dintr-o factură înregistrată.")
        if not doc.warehouse_id:
            raise BusinessError("Alege depozitul.")
        stock.validate_serials(doc)

    def post(self, doc):
        stock.rebuild(doc)
        settlements.book(doc, -doc.total)

    def unpost(self, doc):
        stock.rebuild(doc)
        settlements.clear(doc)


@register
class OfferHandler(DocumentHandler):
    """Oferta catre client: nu misca stocul si nici datoria; din ea se fac cont, rezervare sau factura."""

    code = "offer"
    title = "Ofertă"
    new_title = "Ofertă nouă"
    prefix = "OFR"
    derives = ("proforma", "reservation", "invoice")

    def validate(self, doc):
        if not doc.partner_id:
            raise BusinessError("Alege clientul.")


@register
class ProformaHandler(DocumentHandler):
    """Contul de plata (proforma) cu rechizitele bancare ale firmei."""

    code = "proforma"
    title = "Cont de plată"
    new_title = "Cont de plată nou"
    prefix = "CP"
    derives = ("reservation", "invoice")

    def validate(self, doc):
        if not doc.partner_id:
            raise BusinessError("Alege clientul.")
