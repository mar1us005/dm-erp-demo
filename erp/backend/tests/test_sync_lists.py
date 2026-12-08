"""Grupele din 1C, partenerii (separatorul, soldurile 1C, tipul, codul fiscal) si soldul initial din 1C."""
from decimal import Decimal

import pytest
from django.utils import timezone

from catalog.models import Product, ProductGroup
from documents.models import Document
from partners.models import Partner, PartnerGroup
from sync1c.models import OneCBalance, OneCPartnerBalance

from .conftest import D1
from .helpers import api_for, user_with_role
from .test_sync1c_direct import onec_settings, run  # noqa: F401
from .test_sync_products import OneC

pytestmark = pytest.mark.django_db


class Lists(OneC):
    def __init__(self):
        super().__init__()
        self.product_group_rows = [
            {"code": "G1", "name": "Notebook", "parent": ""},
            {"code": "G2", "name": "Gaming", "parent": "G1"},
        ]
        self.partner_group_rows = [{"code": "K", "name": "Clienți Chișinău", "parent": ""}]
        self.products_rows[0]["group"] = "G2"
        self.partners_rows.append({"code": "SEP", "name": "------------", "fiscal_code": "", "vat_code": "", "address": "", "group": ""})
        for row in self.partners_rows:
            row.setdefault("group", "K")
        self.partner_balance_rows = [{"code": self.partners_rows[0]["code"], "receivable": Decimal("150"), "payable": Decimal("0")}]

    def product_groups(self):
        return list(self.product_group_rows)

    def partner_groups(self):
        return list(self.partner_group_rows)

    def partner_balances(self):
        return list(self.partner_balance_rows)


@pytest.fixture
def onec():
    return Lists()


@pytest.fixture
def api():
    return api_for(user_with_role("contabil", "accountant"))


def test_groups_come_from_1c_with_their_tree(company, onec):
    run(company, onec, "sync")
    gaming = ProductGroup.objects.get(name="Gaming")
    assert gaming.parent.name == "Notebook"
    assert Product.objects.get(code="PRO.1").group == gaming
    run(company, onec, "sync")
    assert ProductGroup.objects.filter(name="Gaming").count() == 1


def test_group_moved_in_dm_is_kept(company, onec):
    run(company, onec, "sync")
    mine = ProductGroup.objects.create(name="Ale mele")
    Product.objects.filter(code="PRO.1").update(group=mine)
    run(company, onec, "sync")
    assert Product.objects.get(code="PRO.1").group == mine


def test_partner_groups_and_separator(company, onec):
    run(company, onec, "sync")
    assert not Partner.objects.filter(name__startswith="---").exists()
    group = PartnerGroup.objects.get(name="Clienți Chișinău")
    assert Partner.objects.filter(group=group).exists()


def test_old_separator_partner_is_hidden(company, onec):
    Partner.objects.create(name="- - - - -")
    run(company, onec, "sync")
    assert Partner.objects.get(name="- - - - -").disabled


def test_partner_balances_from_1c(company, onec, api):
    run(company, onec, "sync")
    code = onec.partners_rows[0]["code"]
    assert OneCPartnerBalance.objects.get(code=code).receivable == Decimal("150")
    rows = api.get("/api/partners/?onec=1").data
    row = next(r for r in rows if r["onec_receivable"] is not None)
    assert row["onec_receivable"] == "150.00"


def test_partner_role_comes_from_documents(api, client, vendor, receipt, invoice):
    receipt(D1, "5", "10")
    invoice(D1, "1", "20")
    rows = {r["id"]: r for r in api.get("/api/partners/?balance=1").data}
    assert rows[vendor.id]["used_as"] == ["vendor"]
    assert rows[client.id]["used_as"] == ["client"]


def test_fiscal_code_checks(api):
    Partner.objects.create(name="Bun", fiscal_code="1003600000001")
    Partner.objects.create(name="Scurt", fiscal_code="123")
    Partner.objects.create(name="Cu litere", fiscal_code="10036A0000001")
    Partner.objects.create(name="Avocat", fiscal_code="43476014")
    Partner.objects.create(name="Amazon", fiscal_code="5210", non_resident=True)
    Partner.objects.create(name="GAMA - AUTO SRL", fiscal_code="1000000000077")
    Partner.objects.create(name="GAMA-AUTO SRL", fiscal_code="1000000000077")
    Partner.objects.create(name="MAIB fil. nr. 10", fiscal_code="1002600003778")
    Partner.objects.create(name="MAIB fil. nr. 11", fiscal_code="1002600003778")
    rows = {r["name"]: r for r in api.get("/api/partners/").data}
    assert rows["Bun"]["fiscal_issue"] is None
    assert rows["Scurt"]["fiscal_issue"] == "invalid"
    assert rows["Cu litere"]["fiscal_issue"] == "invalid"
    assert rows["Avocat"]["fiscal_issue"] is None
    assert rows["Amazon"]["fiscal_issue"] is None
    assert rows["GAMA - AUTO SRL"]["fiscal_issue"] == "duplicate"
    assert rows["MAIB fil. nr. 10"]["fiscal_issue"] is None


def test_opening_balance_draft_from_1c(company, warehouse, api):
    from cash.models import Category

    Category.objects.create(name="Inventariere", kind="expense")
    Product.objects.create(code="PRO.1", name="Laptop", vat_rate=20)
    now = timezone.now()
    OneCBalance.objects.create(code="PRO.1", qty=Decimal("3"), amount=Decimal("300"), read_at=now)
    OneCBalance.objects.create(code="LIPSA", qty=Decimal("1"), amount=Decimal("10"), read_at=now)
    OneCBalance.objects.create(code="ZERO", qty=Decimal("0"), amount=Decimal("0"), read_at=now)
    response = api.post("/api/sync1c/opening/", {"warehouse": warehouse.id}, format="json")
    assert response.status_code == 201, response.data
    doc = Document.objects.get(pk=response.data["id"])
    assert doc.doc_type == "inventory" and doc.status == Document.DRAFT
    line = doc.lines.get()
    # 1C tine costul fara TVA (300 / 3 = 100); in document costul plusului este cu TVA.
    assert line.qty == Decimal("3") and line.price == Decimal("120.00")
    assert response.data["missing"] == ["LIPSA"]
    again = api.post("/api/sync1c/opening/", {"warehouse": warehouse.id}, format="json")
    assert again.status_code == 400


def test_opening_balance_needs_sync_rights(warehouse):
    seller = api_for(user_with_role("ana", "seller"))
    assert seller.post("/api/sync1c/opening/", {"warehouse": warehouse.id}, format="json").status_code == 403
