from decimal import Decimal

import pytest

from catalog.models import Currency, Product, Unit, VatRate
from catalog.services import next_code
from sync1c import direct, services

from .helpers import api_for, user_with_role
from .test_sync1c_direct import FakeOneC, onec_settings, run  # noqa: F401

pytestmark = pytest.mark.django_db

REFERENCES = {
    "units": [{"code": "1", "name": "buc"}, {"code": "2", "name": "kg"}],
    "vat_rates": [{"code": "1", "name": "20%", "rate": Decimal("20")}, {"code": "3", "name": "8%", "rate": Decimal("8")}],
    "currencies": [{"code": "1", "name": "Lei"}, {"code": "2", "name": "USD"}],
}


class OneCWithReferences(FakeOneC):
    def references(self):
        return REFERENCES

    def save_product(self, code, data):
        """Ca 1C real: produsul nou pastreaza codul primit din aplicatie."""
        self.saved_products.append((code, data))
        return code or data["code"]


@pytest.fixture
def onec():
    return OneCWithReferences()


@pytest.fixture
def lists():
    Unit.objects.create(code="1", name="buc")
    VatRate.objects.create(code="1", name="20%", rate=Decimal("20"))
    VatRate.objects.create(code="3", name="8%", rate=Decimal("8"))
    Currency.objects.create(code="1", name="Lei")


def test_next_code_continues_the_1c_series():
    Product.objects.create(code=".003398", name="A")
    Product.objects.create(code=".003399", name="B")
    Product.objects.create(code="MON-24", name="C")
    assert next_code() == ".003400"


def test_next_code_without_products():
    assert next_code() == "000001"


def test_import_brings_units_vat_rates_and_currencies(company, onec):
    run(company, onec, "import")
    assert list(Unit.objects.values_list("name", flat=True)) == ["buc", "kg"]
    assert VatRate.objects.get(code="3").rate == Decimal("8")
    assert list(Currency.objects.values_list("name", flat=True)) == ["Lei", "USD"]


def test_second_import_updates_lists_without_duplicates(company, onec):
    run(company, onec, "import")
    REFERENCES["units"][1]["name"] = "kilogram"
    try:
        run(company, onec, "import")
    finally:
        REFERENCES["units"][1]["name"] = "kg"
    assert Unit.objects.count() == 2
    assert Unit.objects.get(code="2").name == "kilogram"


@pytest.mark.django_db
def test_new_product_gets_code_and_defaults(lists):
    api = api_for(user_with_role("contabil", "accountant"))
    response = api.post("/api/products/", {"name": "Accesorii Blade"}, format="json")
    assert response.status_code == 201, response.data
    product = Product.objects.get(name="Accesorii Blade")
    assert product.code == "000001"
    assert product.kind == "goods"
    assert product.unit == "buc"
    assert product.vat.code == "1" and product.vat_rate == Decimal("20")
    assert product.currency.name == "Lei"


@pytest.mark.django_db
def test_chosen_vat_rate_sets_the_rate(lists):
    api = api_for(user_with_role("contabil", "accountant"))
    vat = VatRate.objects.get(code="3")
    response = api.post("/api/products/", {"name": "Serviciu", "kind": "service", "vat": vat.id}, format="json")
    assert response.status_code == 201, response.data
    assert Product.objects.get(name="Serviciu").vat_rate == Decimal("8")


@pytest.mark.django_db
def test_unit_must_come_from_1c_list(lists):
    api = api_for(user_with_role("contabil", "accountant"))
    response = api.post("/api/products/", {"name": "X", "unit": "cutie"}, format="json")
    assert response.status_code == 400


def test_push_sends_type_unit_vat_and_currency(company, onec, lists):
    vat = VatRate.objects.get(code="3")
    product = Product.objects.create(
        code=".003400", name="Mentenanta", kind="service", unit="buc", vat=vat, vat_rate=vat.rate,
        currency=Currency.objects.get(code="1"),
    )
    services.collect(company)
    run(company, onec, "push")
    code, data = onec.saved_products[0]
    assert code == ""
    assert data == {
        "code": ".003400", "name": "Mentenanta", "barcode": "", "kind": "service",
        "unit_code": "1", "vat_code": "3", "currency_code": "1",
    }
    assert direct._code(company, "product", product.id) == ".003400"


def test_products_sent_before_upgrade_keep_the_same_fingerprint():
    """Produsele trimise inainte au amprenta fara campurile noi; nu trebuie sa plece din nou in 1C."""
    product = Product.objects.create(code="P1", name="Vechi")
    assert set(services._product(product)) == {"code", "name", "barcode", "unit", "vat_rate", "tracks_serials"}


def test_code_longer_than_1c_allows_is_refused(lists):
    api = api_for(user_with_role("contabil", "accountant"))
    response = api.post("/api/products/", {"name": "X", "code": "12345678901"}, format="json")
    assert response.status_code == 400
