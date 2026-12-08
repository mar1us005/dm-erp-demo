"""Depozitele din Nomenclatoare: se adauga, se redenumesc, iar unul folosit nu se sterge."""
from .conftest import D1
from .helpers import api_for, user_with_role


def test_add_rename_and_delete_warehouse(company, receipt):
    api = api_for(user_with_role("sef", "admin"))
    created = api.post("/api/warehouses/", {"company": company.id, "name": "Magazin"}, format="json")
    assert created.status_code == 201
    renamed = api.patch(f"/api/warehouses/{created.data['id']}/", {"name": "Magazin centru"}, format="json")
    assert renamed.data["name"] == "Magazin centru"
    assert api.delete(f"/api/warehouses/{created.data['id']}/").status_code == 204


def test_used_warehouse_is_not_deleted(receipt, warehouse):
    receipt(D1, 2, "10")
    api = api_for(user_with_role("sef", "admin"))
    response = api.delete(f"/api/warehouses/{warehouse.id}/")
    assert response.status_code == 400 and "nu se poate șterge" in str(response.data)
