"""Diferentele de curs: ce ramane in lei pe un partener cand valuta e stinsa, si reevaluarea soldului in valuta."""
from datetime import date
from decimal import Decimal

import pytest

from documents.models import Document
from insights import fx
from insights.models import CurrencyRate
from settlements.models import PartnerMove

from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db
TODAY = date(2026, 11, 19)


def moved(company, partner, doc_type, usd, rate, sign):
    """Un document in dolari cu miscarea lui in lei: sign +1 = partenerul ne datoreaza mai mult."""
    lei = (Decimal(usd) * Decimal(rate)).quantize(Decimal("0.01"))
    doc = Document.objects.create(company=company, doc_type=doc_type, date=date(2026, 11, 1), partner=partner, total=lei,
                                  currency="USD", amount_currency=Decimal(usd), rate=Decimal(rate), status=Document.POSTED)
    PartnerMove.objects.create(partner=partner, document=doc, date=doc.date, amount=sign * lei)
    return doc


def test_paid_in_full_in_currency_leaves_only_the_rate_difference(company, vendor):
    CurrencyRate.objects.create(code="USD", date=TODAY, rate=Decimal("18.40"))
    moved(company, vendor, "receipt", "100", "18.00", -1)    # datoram 100 USD = 1800 lei
    moved(company, vendor, "cash_out", "100", "18.50", 1)    # platim 100 USD = 1850 lei
    (row,) = fx.report(TODAY)["rows"]
    assert row["partner"] == vendor.id and row["currency"] == "USD"
    assert Decimal(row["foreign"]) == 0 and Decimal(row["lei"]) == Decimal("50.00")
    assert Decimal(row["difference"]) == Decimal("50.00") and row["settled"] is True


def test_open_balance_in_currency_is_valued_at_todays_rate(company, vendor):
    CurrencyRate.objects.create(code="USD", date=TODAY, rate=Decimal("18.40"))
    moved(company, vendor, "receipt", "100", "18.00", -1)
    data = api_for(user_with_role("contabil", "accountant")).get("/api/reports/fx-differences/?date=2026-11-19").data
    (row,) = data["rows"]
    # Datoram 100 USD: in lei sunt trecuti 1800, azi valoreaza 1840, deci 40 lei diferenta nefavorabila.
    assert Decimal(row["foreign"]) == Decimal("-100") and Decimal(row["now"]) == Decimal("-1840.00")
    assert Decimal(row["difference"]) == Decimal("40.00") and row["settled"] is False
    assert Decimal(data["total"]) == Decimal("40.00")


def test_documents_in_lei_are_not_in_the_report(company, vendor):
    doc = Document.objects.create(company=company, doc_type="receipt", date=TODAY, partner=vendor, total=Decimal("500"), status=Document.POSTED)
    PartnerMove.objects.create(partner=vendor, document=doc, date=TODAY, amount=Decimal("-500"))
    assert fx.report(TODAY)["rows"] == []
