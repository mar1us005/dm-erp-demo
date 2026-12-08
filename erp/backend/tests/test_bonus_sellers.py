from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import User

from accounts.models import SecuritySetting
from documents.models import Document
from insights import bonus

from .conftest import D1, D2
from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db


@pytest.fixture
def ana(db):
    return user_with_role("ana", "seller")


@pytest.fixture
def ion(db):
    return user_with_role("ion", "seller")


def sell(invoice, seller, day, qty, price):
    doc = invoice(day, qty, price, post=False)
    Document.objects.filter(pk=doc.pk).update(seller=seller)
    doc.refresh_from_db()
    from documents.services import post_document

    post_document(doc)
    return doc


def test_new_document_gets_its_author_as_seller(company, warehouse, client, ana):
    api = api_for(ana)
    response = api.post("/api/documents/", {"company": company.id, "doc_type": "invoice", "date": "2026-01-10", "partner": client.id, "warehouse": warehouse.id, "lines": []}, format="json")
    assert response.status_code == 201, response.data
    assert Document.objects.get().seller == ana


def test_bonus_rate_depends_on_stock_age(receipt, invoice, product, ana):
    receipt(D1 - timedelta(days=400), "1", "100")   # stoc vechi
    receipt(D1, "1", "100")                          # stoc proaspat
    sell(invoice, ana, D2, "2", "200")               # FIFO: intai lotul vechi, apoi cel nou
    report = bonus.report(D1, D2)
    row = report["rows"][0]
    assert row["seller"] == "ana"
    assert row["revenue"] == Decimal("400.00")
    assert row["margin"] == Decimal("200.00")
    rates = bonus.grid()
    expected = Decimal("100") * Decimal(rates["fresh"]) / 100 + Decimal("100") * Decimal(rates["stale"]) / 100
    assert row["bonus"] == expected.quantize(Decimal("0.01"))
    assert row["tiers"]["fresh"]["margin"] == Decimal("100.00")
    assert row["tiers"]["stale"]["margin"] == Decimal("100.00")


def test_grid_can_be_changed_by_admin(receipt, invoice, product, ana):
    admin = api_for(user_with_role("sef", "admin"))
    response = admin.put("/api/settings/bonus/", {"fresh": 12, "standard": 6, "slow": 3, "stale": 1, "dead_penalty": 5}, format="json")
    assert response.status_code == 200
    assert bonus.grid()["fresh"] == 12
    assert SecuritySetting.get("bonus_grid")["fresh"] == 12


def test_seller_sees_only_own_volume_and_bonus(receipt, invoice, product, ana, ion):
    receipt(D1, "5", "100")
    sell(invoice, ana, D2, "1", "200")
    sell(invoice, ion, D2, "1", "300")
    data = api_for(ana).get("/api/reports/bonus/?date_from=2026-01-01&date_to=2026-01-31").data
    assert [row["seller"] for row in data["rows"]] == ["ana"]
    assert data["rows"][0]["revenue"] == Decimal("200.00") or data["rows"][0]["revenue"] == "200.00"
    assert data["rows"][0].get("margin") is None


def test_team_penalty_for_dead_stock(receipt, product):
    receipt(D1 - timedelta(days=800), "2", "50")
    report = bonus.report(D1, D2, today=D2)
    assert report["dead_stock"]["value"] == Decimal("100.00")
    assert report["dead_stock"]["penalty"] == (Decimal("100.00") * Decimal(bonus.grid()["dead_penalty"]) / 100).quantize(Decimal("0.01"))


def test_profit_grouped_by_seller(receipt, invoice, product, ana):
    from insights import profit

    receipt(D1, "5", "100")
    sell(invoice, ana, D2, "1", "250")
    rows = profit.report(D1, D2, group="seller")["rows"]
    assert rows[0]["label"] == "ana" and rows[0]["margin"] == Decimal("150.00")


def test_sellers_list_for_document_header(ana, ion):
    data = api_for(ana).get("/api/sellers/").data
    assert {row["username"] for row in data} >= {"ana", "ion"}
    assert User.objects.count() >= 2


def test_seller_cannot_assign_a_sale_to_someone_else(company, warehouse, client, ana, ion):
    body = {"company": company.id, "doc_type": "invoice", "date": "2026-01-10", "partner": client.id, "warehouse": warehouse.id, "lines": [], "seller": ion.id}
    response = api_for(ana).post("/api/documents/", body, format="json")
    assert response.status_code == 201
    assert Document.objects.get().seller == ana


def test_accountant_can_assign_a_sale_to_a_seller(company, warehouse, client, ion):
    body = {"company": company.id, "doc_type": "invoice", "date": "2026-01-10", "partner": client.id, "warehouse": warehouse.id, "lines": [], "seller": ion.id}
    api_for(user_with_role("contabil", "accountant")).post("/api/documents/", body, format="json")
    assert Document.objects.get().seller == ion


def test_seller_cannot_move_an_existing_sale(company, warehouse, client, ana, ion):
    doc = Document.objects.create(company=company, doc_type="invoice", date=D1, partner=client, warehouse=warehouse, seller=ana)
    response = api_for(ana).patch(f"/api/documents/{doc.id}/", {"seller": ion.id}, format="json")
    assert response.status_code == 400
    doc.refresh_from_db()
    assert doc.seller == ana
