from decimal import Decimal

import pytest

from catalog.models import Product, ProductGroup

from .conftest import D1
from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db


@pytest.fixture
def api():
    return api_for(user_with_role("contabil", "accountant"))


def test_new_product_has_24_months_warranty_and_serials(api):
    response = api.post("/api/products/", {"name": "Placa video"}, format="json")
    assert response.status_code == 201, response.data
    product = Product.objects.get(name="Placa video")
    assert product.warranty_months == 24
    assert product.tracks_serials is True


def test_service_has_no_serials_and_no_warranty_by_default(api):
    api.post("/api/products/", {"name": "Instalare Windows", "kind": "service"}, format="json")
    product = Product.objects.get(name="Instalare Windows")
    assert product.tracks_serials is False
    assert product.warranty_months is None


def test_warranty_can_be_removed(api):
    response = api.post("/api/products/", {"name": "Cablu", "warranty_months": None}, format="json")
    assert response.status_code == 201
    assert Product.objects.get(name="Cablu").warranty_months is None


def test_list_shows_stock_and_average_cost_on_request(api, receipt, product):
    receipt(D1, "4", "10")
    receipt(D1, "6", "15")
    row = next(r for r in api.get("/api/products/?stock=1").data if r["id"] == product.id)
    assert Decimal(row["stock"]) == Decimal("10")
    assert Decimal(row["avg_cost"]) == Decimal("13.00")
    assert row["stock_by_warehouse"][0]["qty"] == "10.000"
    assert "stock" not in api.get("/api/products/").data[0]


def test_seller_sees_stock_but_not_cost(receipt, product):
    receipt(D1, "4", "10")
    seller = api_for(user_with_role("vanzator", "seller"))
    row = next(r for r in seller.get("/api/products/?stock=1").data if r["id"] == product.id)
    assert Decimal(row["stock"]) == Decimal("4")
    assert row["avg_cost"] is None


def test_many_products_move_to_a_group_at_once(api):
    group = ProductGroup.objects.create(name="Monitoare")
    ids = [Product.objects.create(code=f"M{i}", name=f"Monitor {i}").id for i in range(3)]
    response = api.post("/api/products/move/", {"ids": ids, "group": group.id}, format="json")
    assert response.status_code == 200
    assert response.data == {"moved": 3}
    assert Product.objects.filter(group=group).count() == 3


def test_group_becomes_subgroup_but_not_of_its_own_child(api):
    parent = ProductGroup.objects.create(name="Componente")
    child = ProductGroup.objects.create(name="CPU", parent=parent)
    other = ProductGroup.objects.create(name="Procesoare")
    assert api.patch(f"/api/product-groups/{other.id}/", {"parent": parent.id}, format="json").status_code == 200
    assert api.patch(f"/api/product-groups/{parent.id}/", {"parent": child.id}, format="json").status_code == 400
    assert api.patch(f"/api/product-groups/{parent.id}/", {"parent": parent.id}, format="json").status_code == 400


def test_groups_report_how_many_products_they_hold(api):
    group = ProductGroup.objects.create(name="RAM")
    Product.objects.create(code="R1", name="DDR4", group=group)
    row = next(g for g in api.get("/api/product-groups/").data if g["id"] == group.id)
    assert row["count"] == 1


def test_product_list_can_be_limited_to_some_ids():
    wanted = Product.objects.create(code="ID-1", name="Ales")
    Product.objects.create(code="ID-2", name="Altul")
    rows = api_for(user_with_role("lista-ids", "admin")).get(f"/api/products/?stock=1&ids={wanted.id}").json()
    assert [row["code"] for row in rows] == ["ID-1"]
