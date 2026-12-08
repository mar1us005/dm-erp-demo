from django.db.models import Sum

from core.exceptions import BusinessError
from documents.models import Document
from documents.registry import DocumentHandler, register
from settlements import services as settlements

from . import services as cash


def check_account(doc, account):
    if account is None:
        raise BusinessError("Alege contul sau casa.")
    if account.company_id != doc.company_id:
        raise BusinessError(f"Contul {account.name} aparține altei firme.")


def check_sum(doc):
    if doc.total <= 0:
        raise BusinessError("Suma trebuie să fie pozitivă.")


class MoneyHandler(DocumentHandler):
    uses_lines = False
    uses_money = True
    sign = 1  # +1 intra bani, -1 ies bani

    def validate(self, doc):
        check_account(doc, doc.money_account)
        cash.check_currency(doc, doc.money_account)
        cash.apply_currency(doc)
        check_sum(doc)
        if not doc.partner_id and not doc.category_id:
            raise BusinessError("Alege partenerul sau articolul de venit sau cheltuială.")

    def post(self, doc):
        cash.book(doc, doc.money_account, self.sign * doc.total, self.sign * doc.amount_currency)
        if doc.partner_id:
            settlements.book(doc, -self.sign * doc.total)
        cash.check_balance(doc.money_account)

    def unpost(self, doc):
        cash.clear(doc)
        settlements.clear(doc)
        cash.check_balance(doc.money_account)


@register
class CashInHandler(MoneyHandler):
    code = "cash_in"
    title = "Încasare"
    new_title = "Încasare nouă"
    prefix = "INC"
    sign = 1


@register
class CashOutHandler(MoneyHandler):
    code = "cash_out"
    title = "Plată"
    new_title = "Plată nouă"
    prefix = "PLT"
    sign = -1


@register
class OpeningHandler(DocumentHandler):
    """Soldul cu care porneste DM: al unui cont sau al unei case, ori datoria unui partener.

    Suma are semn. La cont: pozitiv = bani in cont. La partener: pozitiv = ne datoreaza, negativ = noi ii datoram."""

    code = "opening"
    title = "Sold inițial"
    new_title = "Sold inițial nou"
    prefix = "SLD"
    uses_lines = False
    uses_money = True

    def validate(self, doc):
        if bool(doc.money_account_id) == bool(doc.partner_id):
            raise BusinessError("Soldul inițial e fie al unui cont sau al unei case, fie al unui partener.")
        if doc.money_account_id:
            check_account(doc, doc.money_account)
            cash.check_currency(doc, doc.money_account)
            cash.apply_currency(doc)
        if not doc.total:
            raise BusinessError("Soldul inițial nu poate fi zero.")

    def post(self, doc):
        if doc.money_account_id:
            cash.book(doc, doc.money_account, doc.total, doc.amount_currency)
            cash.check_balance(doc.money_account)
        else:
            settlements.book(doc, doc.total)

    def unpost(self, doc):
        cash.clear(doc)
        settlements.clear(doc)
        if doc.money_account_id:
            cash.check_balance(doc.money_account)


@register
class MoneyMoveHandler(DocumentHandler):
    code = "money_move"
    title = "Mutare bani"
    new_title = "Mutare bani nouă"
    prefix = "MUT"
    uses_lines = False
    uses_money = True

    def validate(self, doc):
        check_account(doc, doc.money_account)
        check_account(doc, doc.to_money_account)
        cash.check_currency(doc, doc.money_account)
        cash.check_currency(doc, doc.to_money_account)
        cash.apply_currency(doc)
        check_sum(doc)
        if doc.money_account_id == doc.to_money_account_id:
            raise BusinessError("Conturile trebuie să fie diferite.")

    def post(self, doc):
        cash.book(doc, doc.money_account, -doc.total, -doc.amount_currency)
        cash.book(doc, doc.to_money_account, doc.total, doc.amount_currency)
        cash.check_balance(doc.money_account)

    def unpost(self, doc):
        cash.clear(doc)
        cash.check_balance(doc.to_money_account)


@register
class PaymentOrderHandler(DocumentHandler):
    """Cerere către bancă. Banii se mișcă doar la plata creată din ordin."""

    code = "payment_order"
    title = "Ordin de plată"
    new_title = "Ordin de plată nou"
    prefix = "ORD"
    uses_lines = False
    uses_money = True
    derives = ("cash_out",)

    def validate(self, doc):
        check_account(doc, doc.money_account)
        check_sum(doc)
        if doc.money_account.kind != "bank":
            raise BusinessError("Ordinul de plată se face dintr-un cont bancar.")
        if not doc.partner_id:
            raise BusinessError("Alege beneficiarul.")

    def derive_total(self, doc, doc_type):
        paid = Document.objects.filter(
            source=doc, doc_type=doc_type, status__in=[Document.POSTED, Document.PROTECTED]
        ).aggregate(s=Sum("total"))["s"]
        return doc.total - (paid or 0)
