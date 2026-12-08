import pytest

from catalog.models import Product, ProductGroup
from partners.models import Partner
from sync1c.models import ExchangeItem

from .conftest import D1
from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db


@pytest.fixture
def api():
    return api_for(user_with_role("contabil", "accountant"))


def test_product_without_history_is_deleted(api):
    product = Product.objects.create(code="X1", name="Gresit")
    assert api.delete(f"/api/products/{product.id}/").status_code == 204
    assert not Product.objects.filter(pk=product.pk).exists()


def test_product_with_documents_cannot_be_deleted(api, receipt, product):
    receipt(D1, "5", "10")
    response = api.delete(f"/api/products/{product.id}/")
    assert response.status_code == 400
    assert "inactiv" in response.data["detail"]
    assert Product.objects.filter(pk=product.pk).exists()


def test_product_sent_to_1c_cannot_be_deleted(api, company):
    product = Product.objects.create(code="X2", name="In 1C")
    ExchangeItem.objects.create(company=company, kind="product", object_id=product.pk, code_1c="PRO.1", state="confirmed")
    assert api.delete(f"/api/products/{product.id}/").status_code == 400


def test_pending_exchange_row_goes_with_deleted_product(api, company):
    product = Product.objects.create(code="X3", name="Nou")
    ExchangeItem.objects.create(company=company, kind="product", object_id=product.pk, state="pending")
    assert api.delete(f"/api/products/{product.id}/").status_code == 204
    assert not ExchangeItem.objects.filter(kind="product", object_id=product.pk).exists()


def test_products_list_flags_1c_and_inactive(api, company):
    sent = Product.objects.create(code="A1", name="Trimis")
    Product.objects.create(code="A2", name="Inactiv", disabled=True)
    ExchangeItem.objects.create(company=company, kind="product", object_id=sent.pk, code_1c="PRO.1", state="confirmed")
    rows = {row["code"]: row for row in api.get("/api/products/").data}
    assert rows["A1"]["in_1c"] is True
    assert rows["A2"]["disabled"] is True and rows["A2"]["in_1c"] is False


def test_partner_with_documents_cannot_be_deleted_but_can_be_inactive(api, receipt, vendor):
    receipt(D1, "5", "10")
    assert api.delete(f"/api/partners/{vendor.id}/").status_code == 400
    assert api.patch(f"/api/partners/{vendor.id}/", {"disabled": True}, format="json").status_code == 200
    assert Partner.objects.get(pk=vendor.pk).disabled


def test_partner_without_history_is_deleted(api):
    partner = Partner.objects.create(name="Greseala")
    assert api.delete(f"/api/partners/{partner.id}/").status_code == 204


def test_group_with_products_cannot_be_deleted(api):
    group = ProductGroup.objects.create(name="CPU")
    Product.objects.create(code="C1", name="Intel", group=group)
    assert api.delete(f"/api/product-groups/{group.id}/").status_code == 400
    empty = ProductGroup.objects.create(name="Gol")
    assert api.delete(f"/api/product-groups/{empty.id}/").status_code == 204
