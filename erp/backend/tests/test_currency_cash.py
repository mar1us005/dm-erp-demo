"""Case in mai multe valute cu cursul zilei, depozitul virtual 1C si datele firmei pe documente."""
from datetime import date
from decimal import Decimal

import pytest

from cash.models import MoneyAccount, MoneyMove
from cash.services import balances
from catalog.models import Warehouse
from core.exceptions import BusinessError
from documents.models import Document
from documents.services import post_document
from insights.models import CurrencyRate

from .helpers import api_for, user_with_role

DAY = date(2026, 3, 5)


@pytest.fixture
def usd(db):
    CurrencyRate.objects.create(code="USD", date=DAY, rate=Decimal("17.50"))


@pytest.fixture
def till(company):
    return MoneyAccount.objects.create(company=company, name="Casa valută", kind="cash", currencies=["MDL", "USD"], allow_negative=False)


def money_doc(company, doc_type, account, client, **fields):
    return Document.objects.create(company=company, doc_type=doc_type, date=DAY, money_account=account, partner=client, **fields)


def test_cash_in_usd_takes_the_rate_of_the_day(company, client, till, usd):
    doc = money_doc(company, "cash_in", till, client, currency="USD", amount_currency=Decimal("100"))
    post_document(doc)
    doc.refresh_from_db()
    assert (doc.rate, doc.total) == (Decimal("17.5000"), Decimal("1750.00"))
    move = MoneyMove.objects.get(document=doc)
    assert (move.amount, move.currency, move.amount_currency) == (Decimal("1750.00"), "USD", Decimal("100.00"))
    assert balances(till) == {"MDL": Decimal("0.00"), "USD": Decimal("100.00")}


def test_balance_is_checked_per_currency(company, client, till, usd):
    post_document(money_doc(company, "cash_in", till, client, total=Decimal("5000")))
    out = money_doc(company, "cash_out", till, client, currency="USD", amount_currency=Decimal("10"))
    with pytest.raises(BusinessError, match="USD"):
        post_document(out)


def test_account_without_the_currency_is_refused(company, client, till, usd):
    doc = money_doc(company, "cash_in", till, client, currency="EUR", amount_currency=Decimal("5"))
    with pytest.raises(BusinessError, match="nu ține EUR"):
        post_document(doc)


def test_api_accounts_and_draft_currency(company, client, till, usd):
    api = api_for(user_with_role("contabil", "accountant"))
    bad = api.post("/api/money-accounts/", {"company": company.id, "name": "MAIB", "kind": "bank", "currencies": ["MDL", "USD"]}, format="json")
    assert bad.status_code == 400
    good = api.post("/api/money-accounts/", {"company": company.id, "name": "MAIB USD", "kind": "bank", "currencies": ["USD"], "bank_name": "MAIB"}, format="json")
    assert good.status_code == 201 and good.data["currencies"] == ["USD"]
    draft = api.post("/api/documents/", {"company": company.id, "doc_type": "cash_in", "date": DAY.isoformat(), "partner": client.id,
                                         "money_account": till.id, "currency": "USD", "amount_currency": "20"}, format="json")
    assert draft.status_code == 201, draft.data
    assert (draft.data["rate"], draft.data["total"]) == ("17.5000", "350.00")
    listed = {row["name"]: row for row in api.get("/api/money-accounts/").data}
    assert listed["Casa valută"]["balances"] == {"MDL": "0.00", "USD": "0.00"}


def test_virtual_1c_warehouse_is_not_used_in_documents(company, client, product, make_doc):
    virtual = Warehouse.objects.create(company=company, name="Depozit 1C", kind=Warehouse.ONEC)
    doc = make_doc("invoice", client, DAY, [(product, 1, 10)])
    doc.warehouse = virtual
    doc.save()
    with pytest.raises(BusinessError, match="virtual 1C"):
        post_document(doc)
    api = api_for(user_with_role("contabil", "accountant"))
    data = api.get("/api/warehouses/").data
    assert next(w for w in data if w["id"] == virtual.id)["onec"]["positions"] == 0


def test_only_one_default_warehouse(company, warehouse):
    other = Warehouse.objects.create(company=company, name="Magazin", is_default=True)
    warehouse.is_default = True
    warehouse.save()
    other.refresh_from_db()
    assert not other.is_default


def test_new_company_starts_with_cash_and_warehouses(db):
    from core.models import Company

    Company.objects.create(name="Prima")
    api = api_for(user_with_role("admin1", "admin"))
    created = api.post("/api/companies/", {"name": "DEMOTRADE 2", "phone": "022 000 000"}, format="json")
    assert created.status_code == 201
    company = Company.objects.get(pk=created.data["id"])
    assert MoneyAccount.objects.filter(company=company, is_default=True).count() == 1
    assert sorted(Warehouse.objects.filter(company=company).values_list("kind", flat=True)) == ["onec", "real"]
    accountant = api_for(user_with_role("contabil", "accountant"))
    assert accountant.patch(f"/api/companies/{company.id}/", {"phone": "1"}, format="json").status_code == 403


def test_offer_shows_company_contacts_and_footer(company, client, product, make_doc):
    from printing.services import render_document

    company.phone, company.email, company.doc_footer = "022 123 456", "office@example.com", "Ofertă valabilă 5 zile."
    company.save()
    offer = make_doc("offer", client, DAY, [(product, 1, 10)])
    html = render_document(offer)
    assert "022 123 456" in html and "office@example.com" in html and "Ofertă valabilă 5 zile." in html
