from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from catalog.models import Product
from documents.services import post_document
from insights import feed

from .conftest import D1, D2
from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db


def test_feed_needs_the_secret_key(product):
    assert APIClient().get("/api/feed/products/").status_code == 403
    assert APIClient().get("/api/feed/products/?key=gresit").status_code == 403
    assert APIClient().get(f"/api/feed/products/?key={feed.key()}").status_code == 200


def test_feed_has_free_stock_and_retail_price_only(receipt, make_doc, client, product):
    product.sale_price = Decimal("150")
    product.save()
    receipt(D1, "5", "100")
    reservation = make_doc("reservation", client, D2, [(product, "2", "150")])
    post_document(reservation)
    rows = APIClient().get(f"/api/feed/products/?key={feed.key()}").json()
    assert rows == [{"code": "P1", "name": "Monitor", "stock": "3", "price": "150.00"}]


def test_feed_skips_services_and_inactive(product):
    Product.objects.create(code="S1", name="Asamblare", kind="service")
    Product.objects.create(code="X1", name="Vechi", disabled=True)
    codes = [row["code"] for row in feed.rows()]
    assert codes == ["P1"]


def test_feed_as_csv(product):
    response = APIClient().get(f"/api/feed/products/?key={feed.key()}&as=csv")
    assert response["Content-Type"].startswith("text/csv")
    assert response.content.decode("utf-8-sig").splitlines()[0] == "cod;denumire;stoc;pret"


def test_admin_can_renew_the_key(product):
    old = feed.key()
    admin = api_for(user_with_role("sef", "admin"))
    data = admin.post("/api/feed/settings/").data
    assert data["key"] != old
    assert APIClient().get(f"/api/feed/products/?key={old}").status_code == 403


def test_feed_accepts_key_in_header_and_is_not_cached(product):
    response = APIClient().get("/api/feed/products/", HTTP_X_FEED_KEY=feed.key())
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    assert response["Referrer-Policy"] == "no-referrer"
