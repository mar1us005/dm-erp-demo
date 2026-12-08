"""O singura cifra pentru „cat ni se datoreaza”: raportul De incasat, pagina de start, jurnalul si incasarea."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from documents.services import post_document
from partners.models import Partner
from settlements.models import PartnerMove

from .helpers import api_for, user_with_role
from .test_clients import sell

pytestmark = pytest.mark.django_db


@pytest.fixture
def api():
    return api_for(user_with_role("contabil", "accountant"))


def owing(make_doc, client, product, receipt, days_ago, price):
    doc = sell(make_doc, client, product, date.today() - timedelta(days=days_ago), price, receipt)
    post_document(doc)
    return doc


def test_home_shows_the_same_total_as_the_receivables_report(api, make_doc, client, product, receipt, vendor):
    doc = owing(make_doc, client, product, receipt, 20, "300")
    # Un furnizor caruia i-am platit in avans are sold pozitiv, dar nu e o factura de incasat.
    PartnerMove.objects.create(partner=vendor, document=doc, date=date.today(), amount=Decimal("5000"))
    report = api.get("/api/reports/receivables/").data
    home = api.get("/api/home/").data
    assert Decimal(report["total"]) == Decimal("300")
    assert Decimal(str(home["kpis"]["receivables"])) == Decimal("300")


def test_journal_row_says_how_much_of_the_invoice_is_still_owed(api, make_doc, client, product, receipt):
    old = owing(make_doc, client, product, receipt, 50, "300")
    new = owing(make_doc, client, product, receipt, 10, "100")
    # Incasare de 350 nelegata de o factura: stinge factura veche si o parte din cea noua.
    PartnerMove.objects.create(partner=client, document=new, date=date.today(), amount=Decimal("-350"))
    rows = {row["id"]: row for row in api.get("/api/documents/?doc_type=invoice").data}
    assert Decimal(rows[old.id]["owed"]) == 0
    assert Decimal(rows[new.id]["owed"]) == Decimal("50")
    assert Decimal(api.get(f"/api/documents/{new.id}/").data["owed"]) == Decimal("50")


def test_open_invoices_of_a_partner_for_the_payment_window(api, make_doc, client, product, receipt):
    old = owing(make_doc, client, product, receipt, 50, "300")
    new = owing(make_doc, client, product, receipt, 10, "100")
    other = Partner.objects.create(name="Alt client")
    owing(make_doc, other, product, receipt, 5, "70")
    data = api.get(f"/api/partners/{client.id}/open-invoices/").data
    assert [row["id"] for row in data["rows"]] == [old.id, new.id]
    assert [Decimal(row["left"]) for row in data["rows"]] == [Decimal("300"), Decimal("100")]
    assert data["rows"][0]["number"] == old.number and data["rows"][0]["late_days"] == 50
    assert Decimal(data["total"]) == Decimal("400")
