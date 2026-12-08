from decimal import Decimal

from django.db.models import DecimalField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from core.exceptions import BusinessError
from documents.registry import get_handler

from .models import PartnerMove


def with_balance(partners):
    """Adauga soldul fiecarui partener in aceeasi interogare cu lista."""
    total = PartnerMove.objects.filter(partner=OuterRef("pk")).values("partner").annotate(s=Sum("amount")).values("s")
    return partners.annotate(balance_value=Coalesce(Subquery(total), Value(Decimal("0.00")), output_field=DecimalField()))


def partner_balance(partner, before=None):
    moves = PartnerMove.objects.filter(partner=partner)
    if before:
        moves = moves.filter(date__lt=before)
    return moves.aggregate(s=Sum("amount"))["s"] or Decimal("0.00")


def book(doc, amount):
    PartnerMove.objects.create(partner=doc.partner, document=doc, date=doc.date, amount=amount)


def clear(doc):
    PartnerMove.objects.filter(document=doc).delete()


def check_credit(partner, amount):
    if partner.blocked:
        raise BusinessError(f"Clientul {partner.name} este blocat.")
    if partner.credit_limit is not None and partner_balance(partner) + amount > partner.credit_limit:
        raise BusinessError(f"Creditul clientului {partner.name} este depășit.")


def partner_statement(partner, date_from=None, date_to=None):
    """Fisa partenerului. Sold pozitiv: partenerul ne datoreaza."""
    opening = partner_balance(partner, before=date_from) if date_from else Decimal("0.00")
    moves = PartnerMove.objects.filter(partner=partner).select_related("document")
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
                "debit": max(move.amount, Decimal("0")),
                "credit": max(-move.amount, Decimal("0")),
                "balance": running,
            }
        )
    return {"opening": opening, "rows": rows, "closing": running}
