"""Cautarea de pe server (Ctrl+K, scanerul) are aceleasi reguli ca listele: greseli iertate, sinonime, cod pe scurt."""
import pytest

from catalog.models import Product
from core.fuzzy import fold, rank
from partners.models import Partner

from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db

ROWS = [
    {"id": 1, "code": "PRO.002538", "name": "Case mATX Deepcool MATREXX 30 SI, Black"},
    {"id": 2, "code": "PRO.000050", "name": "17\" Samsung SM 793DF, Ivory"},
    {"id": 3, "code": "PRO.001111", "name": "MFD Canon i-Sensys MF3010"},
    {"id": 4, "code": "PRO.000777", "name": "Carcasă PC Gamemax Silent Hill"},
]


def ids(text):
    return [row["id"] for row in rank(ROWS, text, ("code", "name"))]


def test_fold_drops_diacritics():
    assert fold("Carcasă ȘINĂ") == "carcasa sina"


def test_same_rules_as_the_lists():
    assert ids("samsnug") == [2]
    assert ids("deepcol") == [1]
    assert ids("black matrexx 30") == [1]
    assert ids("mf3010") == [3]
    assert ids("isensys") == [3]
    assert ids("2538") == [1]
    assert ids("pro.2538") == [1]
    assert ids("ыфьыгтп") == [2]
    assert set(ids("корпус")) == {1, 4}
    assert ids("lh") == []
    assert ids("PRO.000050")[0] == 2


def test_quick_search_forgives_a_typo():
    Product.objects.create(code="LAP-77", name="Laptop Lenovo IdeaPad")
    Partner.objects.create(name="Academia de Studii Economice")
    api = api_for(user_with_role("cauta-greseli", "admin"))
    assert api.get("/api/search/?q=lenvo").data["products"][0]["code"] == "LAP-77"
    assert api.get("/api/search/?q=acadmia").data["partners"][0]["name"] == "Academia de Studii Economice"
