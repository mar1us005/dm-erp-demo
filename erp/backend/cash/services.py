from decimal import Decimal

from django.db.models import Sum
from django.db.models.functions import Coalesce

from core.exceptions import BusinessError
from documents.registry import get_handler

from .models import MoneyAccount, MoneyMove

ZERO = Decimal("0.00")


def account_balance(account, before=None):
    moves = MoneyMove.objects.filter(account=account)
    if before:
        moves = moves.filter(date__lt=before)
    return moves.aggregate(s=Sum("amount"))["s"] or ZERO


def default_account(company):
    account = MoneyAccount.objects.filter(company=company, is_default=True).first()
    if account is None:
        raise BusinessError("Setează contul implicit pentru plăți.")
    return account


def book(doc, account, amount, amount_currency=None):
    """amount in lei (cu semn); amount_currency in valuta documentului (cu acelasi semn)."""
    MoneyMove.objects.create(
        account=account, document=doc, date=doc.date, amount=amount,
        currency=doc.currency or "MDL", amount_currency=amount if amount_currency is None else amount_currency,
    )


def balances(account):
    """Soldul pe fiecare valuta a contului: {"MDL": ..., "USD": ...}."""
    rows = (
        MoneyMove.objects.filter(account=account).values("currency")
        .annotate(s=Sum(Coalesce("amount_currency", "amount"))).order_by("currency")
    )
    found = {row["currency"]: row["s"] or ZERO for row in rows}
    return {currency: found.get(currency, ZERO) for currency in dict.fromkeys([*account.currency_list, *found])}


def apply_currency(doc):
    """Documentul de bani in valuta: cursul tipului de curs ales (sau cel scris de mana) si suma in lei."""
    from insights import rate_types

    currency = doc.currency or "MDL"
    if currency == "MDL":
        doc.currency, doc.rate, doc.rate_manual, doc.rate_type = "MDL", Decimal("1"), False, ""
        doc.amount_currency = doc.total
        return doc
    if doc.amount_currency is None:
        doc.amount_currency = Decimal("0")
    rate_types.apply(doc)
    doc.total = (doc.amount_currency * doc.rate).quantize(Decimal("0.01"))
    return doc


def check_currency(doc, account):
    if (doc.currency or "MDL") not in account.currency_list:
        raise BusinessError(f"{account.name} nu ține {doc.currency}. Valute: {', '.join(account.currency_list)}.")


def clear(doc):
    MoneyMove.objects.filter(document=doc).delete()


def check_balance(account):
    """Soldul nu poate fi negativ la sfarsitul niciunei zile."""
    if account.allow_negative:
        return
    days = (
        MoneyMove.objects.filter(account=account)
        .values("currency", "date")
        .annotate(total=Sum(Coalesce("amount_currency", "amount")))
        .order_by("currency", "date")
    )
    running = {}
    for day in days:
        running[day["currency"]] = running.get(day["currency"], ZERO) + day["total"]
        if running[day["currency"]] < 0:
            raise BusinessError(
                f"Soldul {day['currency']} din {account.name} devine negativ la {day['date']:%d.%m.%Y}."
            )


def account_statement(account, date_from=None, date_to=None):
    opening = account_balance(account, before=date_from) if date_from else ZERO
    moves = MoneyMove.objects.filter(account=account).select_related("document", "document__partner")
    if date_from:
        moves = moves.filter(date__gte=date_from)
    if date_to:
        moves = moves.filter(date__lte=date_to)
    running = opening
    rows = []
    for move in moves.order_by("date", "id"):
        running += move.amount
        doc = move.document
        rows.append(
            {
                "date": move.date,
                "document": doc.id,
                "doc_type": doc.doc_type,
                "number": doc.number,
                "title": get_handler(doc.doc_type).title,
                "partner": doc.partner.name if doc.partner else "",
                "debit": max(move.amount, Decimal("0")),
                "credit": max(-move.amount, Decimal("0")),
                "balance": running,
            }
        )
    return {"opening": opening, "rows": rows, "closing": running}
