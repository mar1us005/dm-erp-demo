from decimal import Decimal

import pytest

from accounts.models import SecuritySetting
from catalog.models import Product, ProductGroup, VatRate
from sync1c import direct
from sync1c.models import ExchangeItem, OneCBalance, SyncConflict

from .conftest import D1
from .helpers import api_for, user_with_role
from .test_sync1c_direct import FakeOneC, onec_settings, run  # noqa: F401

pytestmark = pytest.mark.django_db


class OneC(FakeOneC):
    """1C de proba: tine minte produsele dupa cod, ca 1C adevarat."""

    def __init__(self):
        super().__init__()
        self.balance_rows = [{"code": "PRO.1", "qty": Decimal("3"), "amount": Decimal("300")}]
        self.taken = set()

    def references(self):
        return {"units": [], "vat_rates": [], "currencies": []}

    def balances(self):
        return list(self.balance_rows)

    def save_product(self, code, data):
        if not code and data["code"] in self.taken:
            raise direct.CodeTaken(data["code"])
        self.saved_products.append((code, data))
        return code or data["code"]


@pytest.fixture
def onec():
    return OneC()


@pytest.fixture
def api():
    return api_for(user_with_role("contabil", "accountant"))


def test_sync_sends_changes_then_reads_1c(company, onec):
    product = Product.objects.create(code="NOU.1", name="Produs nou")
    job = run(company, onec, "sync")
    assert job.state == "done", job.message
    assert onec.saved_products[0][1]["code"] == "NOU.1"
    assert ExchangeItem.objects.get(kind="product", object_id=product.pk).state == "confirmed"
    assert Product.objects.filter(code="PRO.1").exists()
    assert OneCBalance.objects.get(code="PRO.1").qty == Decimal("3")
    assert job.result["products_sent"] == 1


def test_sync_does_not_send_documents(company, onec, receipt):
    receipt(D1, "1", "10")
    run(company, onec, "sync")
    assert onec.documents == []


def test_excluded_product_and_group_are_not_sent(company, onec):
    hidden = ProductGroup.objects.create(name="Doar la noi", sync_1c=False)
    inner = ProductGroup.objects.create(name="Sub", parent=hidden)
    Product.objects.create(code="X1", name="Exclus", sync_1c=False)
    Product.objects.create(code="X2", name="In grupa exclusa", group=inner)
    Product.objects.create(code="X3", name="Trimis")
    run(company, onec, "sync")
    assert [data["code"] for _, data in onec.saved_products] == ["X3"]


def test_name_changed_in_1c_becomes_a_conflict(company, onec):
    run(company, onec, "sync")
    onec.products_rows[0]["name"] = "CPU Intel i7"
    run(company, onec, "sync")
    conflict = SyncConflict.objects.get(kind="name_changed")
    assert conflict.name_1c == "CPU Intel i7"
    assert conflict.product.name == "CPU Intel"


def test_take_name_from_1c(api, company, onec):
    run(company, onec, "sync")
    onec.products_rows[0]["name"] = "CPU Intel i7"
    run(company, onec, "sync")
    conflict = SyncConflict.objects.get(kind="name_changed")
    response = api.post(f"/api/sync1c/conflicts/{conflict.id}/", {"choice": "take_1c"}, format="json")
    assert response.status_code == 200, response.data
    assert Product.objects.get(code="PRO.1").name == "CPU Intel i7"
    assert not SyncConflict.objects.filter(resolved=False).exists()


def test_new_1c_products_wait_when_auto_import_is_off(api, company, onec):
    SecuritySetting.put("onec_auto_new", False)
    run(company, onec, "sync")
    assert not Product.objects.filter(code="PRO.1").exists()
    conflict = SyncConflict.objects.get(kind="new_in_1c", code_1c="PRO.1")
    api.post(f"/api/sync1c/conflicts/{conflict.id}/", {"choice": "import"}, format="json")
    assert Product.objects.filter(code="PRO.1", name="CPU Intel").exists()


def test_same_name_in_both_is_offered_for_linking(api, company, onec):
    mine = Product.objects.create(code="DM.7", name="Monitor")
    run(company, onec, "sync")
    conflict = SyncConflict.objects.get(kind="same_name")
    assert conflict.product == mine and conflict.code_1c == "PRO.2"
    api.post(f"/api/sync1c/conflicts/{conflict.id}/", {"choice": "link"}, format="json")
    assert ExchangeItem.objects.get(kind="product", object_id=mine.pk).code_1c == "PRO.2"
    assert Product.objects.filter(name="Monitor").count() == 1


def test_code_taken_in_1c_gets_a_new_code(api, company, onec):
    product = Product.objects.create(code="PRO.9", name="Nou in DM")
    onec.taken.add("PRO.9")
    run(company, onec, "sync")
    conflict = SyncConflict.objects.get(kind="code_taken")
    api.post(f"/api/sync1c/conflicts/{conflict.id}/", {"choice": "new_code"}, format="json")
    product.refresh_from_db()
    assert product.code != "PRO.9"


def test_list_shows_sync_state_and_1c_balance(api, company, onec):
    run(company, onec, "sync")
    VatRate.objects.create(code="1", name="20%", rate=Decimal("20"))
    Product.objects.filter(code="PRO.1").update(vat_rate=Decimal("20"))
    waiting = Product.objects.create(code="W1", name="Asteapta")
    rows = {row["code"]: row for row in api.get("/api/products/?onec=1").data}
    assert rows["PRO.1"]["sync"] == "ok"
    assert Decimal(rows["PRO.1"]["onec_qty"]) == Decimal("3")
    assert Decimal(rows["PRO.1"]["onec_cost_vat"]) == Decimal("120.00")
    assert Decimal(rows["PRO.1"]["onec_value"]) == Decimal("360.00")
    assert rows[waiting.code]["sync"] == "pending"


def test_editing_a_synced_product_marks_it_pending(api, company, onec):
    run(company, onec, "sync")
    product = Product.objects.get(code="PRO.1")
    api.patch(f"/api/products/{product.id}/", {"name": "CPU nou"}, format="json")
    assert ExchangeItem.objects.get(kind="product", object_id=product.pk).state == "pending"


def test_sync_status_counts_waiting_products(api, company, onec):
    Product.objects.create(code="W1", name="Asteapta")
    Product.objects.create(code="W2", name="Exclus", sync_1c=False)
    data = api.get(f"/api/sync1c/products/?company={company.id}").data
    assert data["pending"] == 1
    assert data["excluded"] == 1
    assert data["auto_new"] is True


def test_sync_status_counts_groups_and_partners_too(api, company, onec):
    from partners.models import Partner

    run(company, onec, "sync")
    before = api.get(f"/api/sync1c/products/?company={company.id}").data
    assert before["waiting"] == 0
    ProductGroup.objects.create(name="Grupa noua", in_1c=True)
    partner = Partner.objects.get(name="Client Unu")
    ExchangeItem.objects.filter(kind="partner", object_id=partner.pk).update(state="pending")
    data = api.get(f"/api/sync1c/products/?company={company.id}").data
    assert data["pending_groups"] == 1
    assert data["pending_partners"] == 1
    assert data["waiting"] == 2


def test_list_marks_a_product_with_an_open_difference(api, company, onec):
    run(company, onec, "sync")
    product = Product.objects.get(code="PRO.1")
    SyncConflict.objects.create(company=company, kind="name_changed", product=product, code_1c="PRO.1", name_1c="Alt nume")
    rows = {row["code"]: row for row in api.get("/api/products/?onec=1").data}
    assert rows["PRO.1"]["sync"] == "conflict"
    assert rows["PRO.2"]["sync"] == "ok"


def test_check_only_reads_1c_and_counts_the_news(api, company, onec):
    run(company, onec, "sync")
    onec.saved_products.clear()
    onec.products_rows.append({"code": "PRO.3", "name": "Tastatura", "barcode": "", "unit": "buc"})
    onec.products_rows[0]["name"] = "CPU Intel i9"
    onec.partners_rows.append({"code": "C3", "name": "Client Trei", "fiscal_code": "", "vat_code": "", "address": ""})
    Product.objects.create(code="W1", name="Asteapta")
    job = run(company, onec, "check")
    assert job.state == "done", job.message
    assert job.result == {"new_products": 1, "names_changed": 1, "new_partners": 1}
    assert not Product.objects.filter(code="PRO.3").exists()
    assert Product.objects.get(code="PRO.1").name == "CPU Intel"
    assert onec.saved_products == [] and onec.saved_partners == []
    assert not SyncConflict.objects.exists()
    data = api.get(f"/api/sync1c/products/?company={company.id}").data
    assert data["news"] == 3
    assert data["checked_at"] is not None
    assert data["job"]["result"]["products_read"] == 2  # ultima sincronizare ramane cea aratata


def test_news_are_cleared_by_the_next_sync(api, company, onec):
    run(company, onec, "sync")
    onec.products_rows.append({"code": "PRO.3", "name": "Tastatura", "barcode": "", "unit": "buc"})
    run(company, onec, "check")
    run(company, onec, "sync")
    assert api.get(f"/api/sync1c/products/?company={company.id}").data["news"] == 0


def test_check_skips_what_the_operator_already_decided(api, company, onec):
    SecuritySetting.put("onec_auto_new", False)
    run(company, onec, "sync")
    for conflict in SyncConflict.objects.filter(kind="new_in_1c"):
        api.post(f"/api/sync1c/conflicts/{conflict.id}/", {"choice": "ignore"}, format="json")
    job = run(company, onec, "check")
    assert job.result["new_products"] == 0


def test_agent_asks_for_a_check_only_when_idle_and_due(company, onec, settings):
    from sync1c.models import SyncJob

    settings.ONEC_CHECK_MINUTES = 60
    assert direct.queue_checks() == 1
    assert SyncJob.objects.get().action == "check"
    assert direct.queue_checks() == 0  # una e deja in asteptare
    direct.run_job(SyncJob.objects.get(), lambda: onec)
    assert direct.queue_checks() == 0  # abia a rulat
    settings.ONEC_CHECK_MINUTES = 0
    SyncJob.objects.all().delete()
    assert direct.queue_checks() == 0  # oprit din setari


def test_products_brought_from_1c_track_serials_unless_they_are_services(company, onec):
    onec.products_rows.append({"code": "SRV.1", "name": "Montaj", "barcode": "", "unit": "buc", "kind": "service"})
    run(company, onec, "sync")
    assert Product.objects.get(code="PRO.1").tracks_serials is True
    assert Product.objects.get(code="SRV.1").tracks_serials is False


def test_send_writes_only_what_changed_and_reads_nothing(api, company, onec):
    run(company, onec, "sync")
    onec.saved_products.clear()
    onec.products_rows.append({"code": "PRO.3", "name": "Tastatura", "barcode": "", "unit": "buc"})
    onec.products = lambda: (_ for _ in ()).throw(AssertionError("trimiterea nu citeste nomenclatorul"))
    onec.partners = onec.products
    changed = Product.objects.get(code="PRO.1")
    api.patch(f"/api/products/{changed.id}/", {"name": "CPU nou"}, format="json")
    job = run(company, onec, "send")
    assert job.state == "done", job.message
    assert [data["name"] for _, data in onec.saved_products] == ["CPU nou"]
    assert job.result["products_sent"] == 1
    assert not Product.objects.filter(code="PRO.3").exists()
    assert ExchangeItem.objects.get(kind="product", object_id=changed.pk).state == "confirmed"
    assert api.get(f"/api/sync1c/products/?company={company.id}").data["waiting"] == 0


def test_send_keeps_open_differences_and_skips_their_products(api, company, onec):
    run(company, onec, "sync")
    onec.saved_products.clear()
    product = Product.objects.get(code="PRO.1")
    api.patch(f"/api/products/{product.id}/", {"name": "CPU nou"}, format="json")
    SyncConflict.objects.create(company=company, kind="name_changed", product=product, code_1c="PRO.1", name_1c="Alt nume")
    run(company, onec, "send")
    assert onec.saved_products == []
    assert SyncConflict.objects.filter(resolved=False).count() == 1
