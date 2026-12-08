"""Setarile de afisare: pe utilizator, pe server, doar valori permise."""
from .helpers import api_for, user_with_role


def test_each_user_keeps_own_settings(db):
    ana = api_for(user_with_role("ana", "seller"))
    ion = api_for(user_with_role("ion", "accountant"))
    assert ana.get("/api/me/display/").data["theme"] == "light"
    saved = ana.put("/api/me/display/", {"theme": "dark", "scale": "125", "density": "compact"}, format="json").data
    assert (saved["theme"], saved["scale"], saved["density"], saved["accent"]) == ("dark", "125", "compact", "violet")
    assert ana.get("/api/me/display/").data["theme"] == "dark"
    assert ion.get("/api/me/display/").data["theme"] == "light"


def test_unknown_values_fall_back_to_defaults(db):
    api = api_for(user_with_role("ana", "seller"))
    saved = api.put("/api/me/display/", {"theme": "neon", "scale": "400", "hack": "<script>"}, format="json").data
    assert (saved["theme"], saved["scale"]) == ("light", "100") and "hack" not in saved


def test_needs_login(client):
    from rest_framework.test import APIClient

    assert APIClient().get("/api/me/display/").status_code in (401, 403)


def test_shortcuts_are_saved_and_checked(db):
    api = api_for(user_with_role("ana", "seller"))
    saved = api.put("/api/me/display/", {"zebra": "on", "keys": {"products": "alt+x", "partners": "alt+x", "search": "rm -rf", "cashIn": "ctrl+shift+i"}}, format="json").data
    assert saved["zebra"] == "on"
    keys = saved["keys"]
    assert (keys["products"], keys["cashIn"]) == ("alt+x", "ctrl+shift+i")
    assert keys["partners"] == "alt+k"  # aceeasi combinatie nu se da la doua actiuni
    assert keys["search"] == "ctrl+k"  # o combinatie gresita revine la cea implicita


def test_own_columns_are_saved_and_checked(db):
    api = api_for(user_with_role("ana", "seller"))
    saved = api.put("/api/me/display/", {"columns": [
        {"id": "a1", "list": "products", "title": "  Cost dolari ", "formula": "cost / curs_usd", "show": "cost", "digits": 2},
        {"id": "a1", "list": "products", "title": "Dublura", "formula": "cost", "show": "always", "digits": 2},
        {"id": "b2", "list": "products", "title": "Periculoasa", "formula": "alert('x'); <script>", "show": "always", "digits": 2},
        {"id": "c3", "list": "altceva", "title": "Alta lista", "formula": "cost", "show": "always", "digits": 2},
        {"id": "d4", "list": "partners", "title": "Sold dublu", "formula": "sold * 2", "show": "ciudat", "digits": 9},
        "gunoi",
    ]}, format="json").data
    assert saved["columns"] == [
        {"id": "a1", "list": "products", "title": "Cost dolari", "formula": "cost / curs_usd", "show": "cost", "digits": 2},
        {"id": "d4", "list": "partners", "title": "Sold dublu", "formula": "sold * 2", "show": "always", "digits": 2},
    ]
    assert api.get("/api/me/display/").data["columns"] == saved["columns"]
    assert api_for(user_with_role("ion", "seller")).get("/api/me/display/").data["columns"] == []


def test_own_columns_can_be_made_for_offers_and_proforma(db):
    api = api_for(user_with_role("ana-oferte", "seller"))
    column = {"id": "q1", "list": "quotes", "title": "Câștig în dolari", "formula": "castig / curs_usd", "show": "cost", "digits": 2}
    assert api.put("/api/me/display/", {"columns": [column]}, format="json").data["columns"] == [column]
