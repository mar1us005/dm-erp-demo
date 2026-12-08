"""Miscarea produsului (ca „Движение товара” din TN): sold initial, intrari, iesiri, sold dupa fiecare document."""
from .conftest import D1, D2, D3
from .helpers import api_for, user_with_role


def movement(api, product, **params):
    return api.get(f"/api/products/{product.id}/movement/", params).data


def test_period_starts_from_the_balance_before_it(receipt, invoice, product):
    receipt(D1, 5, "100")
    invoice(D2, 2)
    receipt(D3, 4, "110")
    api = api_for(user_with_role("contabil", "accountant"))
    data = movement(api, product, date_from=D2.isoformat(), date_to=D3.isoformat())
    assert data["opening"] == {"qty": "5.000", "value": "500.00"}
    assert [(r["in"], r["out"], r["balance"]) for r in data["rows"]] == [("0.000", "2.000", "3.000"), ("4.000", "0.000", "7.000")]
    assert (data["in"], data["out"], data["closing"]["qty"]) == ("4.000", "2.000", "7.000")
    assert data["rows"][1]["cost"] == "440.00" and data["closing"]["value"] == "740.00"


def test_whole_history_and_seller_view(receipt, invoice, product, vendor):
    receipt(D1, 5, "100")
    invoice(D2, 2)
    seller = api_for(user_with_role("vanzator", "seller"))
    data = movement(seller, product)
    assert data["opening"] == {"qty": "0.000"} and len(data["rows"]) == 2
    assert "cost" not in data["rows"][0] and data["rows"][0]["partner"] == ""  # furnizorul se vede doar cu costuri


def test_one_warehouse_only(receipt, product, company):
    from catalog.models import Warehouse

    receipt(D1, 5, "100")
    other = Warehouse.objects.create(company=company, name="Magazin")
    api = api_for(user_with_role("contabil", "accountant"))
    assert movement(api, product, warehouse=other.id)["rows"] == []
