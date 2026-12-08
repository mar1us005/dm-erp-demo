"""Nomenclatoarele: articolele, grilele de pret, codurile de furnizor, istoricul preturilor si contractele care expira."""
from datetime import timedelta

import pytest
from django.utils import timezone

from accounts.models import ChangeEntry
from cash.models import Category
from catalog.models import PriceList, Product, ProductPrice
from core import notices
from documents.models import Document
from efactura.models import SupplierProduct
from partners.models import Contract, Partner
from sync1c.models import ExchangeItem

from .helpers import api_for, user_with_role


@pytest.fixture
def admin(db):
    return user_with_role("sef", "admin")


# Articole de venituri si cheltuieli


def test_category_can_be_renamed_and_moved_to_the_other_kind(admin, company):
    rent = Category.objects.create(name="Chirie", kind="expense")
    api = api_for(admin)
    data = api.patch(f"/api/categories/{rent.pk}/", {"name": "Chirie birou", "kind": "income"}, format="json").data
    assert (data["name"], data["kind"], data["used"], data["in_1c"]) == ("Chirie birou", "income", 0, False)
    assert ExchangeItem.objects.get(kind="category", object_id=rent.pk).state == ExchangeItem.PENDING


def test_category_names_are_unique(admin):
    Category.objects.create(name="Chirie", kind="expense")
    answer = api_for(admin).post("/api/categories/", {"name": " chirie ", "kind": "income"}, format="json")
    assert answer.status_code == 400


def test_used_or_sent_category_is_not_deleted(admin, company):
    api = api_for(admin)
    used = Category.objects.create(name="Transport", kind="expense")
    Document.objects.create(company=company, doc_type="cash_out", date=timezone.localdate(), category=used)
    answer = api.delete(f"/api/categories/{used.pk}/")
    assert answer.status_code == 400 and "1 documente" in answer.data["detail"]
    sent = Category.objects.create(name="Telefon", kind="expense")
    ExchangeItem.objects.create(company=company, kind="category", object_id=sent.pk, code_1c="00012")
    assert api.delete(f"/api/categories/{sent.pk}/").status_code == 400
    free = Category.objects.create(name="Diverse", kind="expense")
    assert api.delete(f"/api/categories/{free.pk}/").status_code == 204
    assert not Category.objects.filter(pk=free.pk).exists()


# Grile de pret


def test_grids_are_added_renamed_ordered_and_deleted(admin):
    PriceList.objects.all().delete()
    retail = PriceList.objects.create(name="Retail", is_default=True)
    api = api_for(admin)
    dealer = api.post("/api/price-lists/", {"name": "Dealer", "discount": "10", "order": 2}, format="json").data
    assert (dealer["name"], dealer["partners"]) == ("Dealer", 0)
    Partner.objects.create(name="Client SRL", price_list_id=dealer["id"])
    assert api.patch(f"/api/price-lists/{dealer['id']}/", {"name": "Dealeri", "order": 1}, format="json").data["partners"] == 1
    assert api.patch(f"/api/price-lists/{dealer['id']}/", {"discount": "150"}, format="json").status_code == 400
    assert api.delete(f"/api/price-lists/{retail.pk}/").status_code == 400
    assert api.delete(f"/api/price-lists/{dealer['id']}/").status_code == 204
    assert Partner.objects.get(name="Client SRL").price_list is None


# Istoricul preturilor


def test_price_history_shows_retail_and_grid_changes(admin):
    PriceList.objects.all().delete()
    retail = PriceList.objects.create(name="Retail", is_default=True)
    dealer = PriceList.objects.create(name="Dealer", order=1)
    laptop = Product.objects.create(code="L1", name="Laptop", sale_price=100)
    api = api_for(admin)
    api.post("/api/prices/", {"product": laptop.pk, "price_list": retail.pk, "price": "120"}, format="json")
    api.post("/api/prices/", {"product": laptop.pk, "price_list": dealer.pk, "price": "95"}, format="json")
    api.post("/api/prices/", {"product": laptop.pk, "price_list": dealer.pk, "price": ""}, format="json")
    api.post("/api/prices/", {"product": laptop.pk, "price_list": dealer.pk, "price": ""}, format="json")
    rows = api.get(f"/api/products/{laptop.pk}/price-history/").data["rows"]
    assert [(row["grid"], row["before"], row["after"]) for row in rows] == [
        ("Dealer", "95.00", "calculat"), ("Dealer", "calculat", "95.00"), ("Retail", "100", "120"),
    ]
    assert not ProductPrice.objects.filter(product=laptop).exists()


# Codurile de furnizor


def test_supplier_codes_are_listed_relinked_and_removed(admin):
    vendor = Partner.objects.create(name="Furnizor SRL")
    laptop = Product.objects.create(code="L1", name="Laptop")
    monitor = Product.objects.create(code="M1", name="Monitor")
    link = SupplierProduct.objects.create(partner=vendor, code="ABC-1", name="Notebook 15", product=laptop)
    api = api_for(admin)
    rows = api.get("/api/supplier-products/").data
    assert rows == [{"id": link.pk, "partner": vendor.pk, "partner_name": "Furnizor SRL", "code": "ABC-1", "name": "Notebook 15",
                     "product": laptop.pk, "product_code": "L1", "product_name": "Laptop", "doubtful": False}]
    assert api.patch(f"/api/supplier-products/{link.pk}/", {"product": monitor.pk}, format="json").data["product_name"] == "Monitor"
    assert ChangeEntry.objects.get(model="Cod de furnizor").changes == {"produs": ["Laptop", "Monitor"]}
    assert api.patch(f"/api/supplier-products/{link.pk}/", {"product": 0}, format="json").status_code == 400
    assert api.delete(f"/api/supplier-products/{link.pk}/").status_code == 204
    assert not SupplierProduct.objects.exists()
    keeper = api_for(user_with_role("dan", "storekeeper"))
    assert keeper.get("/api/supplier-products/").status_code == 403


# Contracte


def test_expiring_contracts_reach_the_bell(admin):
    client = Partner.objects.create(name="Client SRL")
    today = timezone.localdate()
    Contract.objects.create(partner=client, name="Vechi", ends=today - timedelta(days=3))
    Contract.objects.create(partner=client, name="Curând", ends=today + timedelta(days=10))
    Contract.objects.create(partner=client, name="Departe", ends=today + timedelta(days=90))
    Contract.objects.create(partner=client, name="Închis", ends=today, closed=True)
    found = [item for item in notices.for_user(admin) if item["kind"] == "contracts"]
    assert found == [{"kind": "contracts", "text": "2 contracte expiră în 30 de zile sau a expirat deja", "action": "contracts"}]
    assert not [item for item in notices.for_user(user_with_role("dan", "storekeeper")) if item["kind"] == "contracts"]


def test_contract_is_created_and_closed_from_the_list(admin):
    client = Partner.objects.create(name="Client SRL")
    api = api_for(admin)
    made = api.post("/api/contracts/", {"partner": client.pk, "name": "Principal", "kind": "bank", "currency": "MDL", "is_main": True}, format="json")
    assert made.status_code == 201
    assert api.patch(f"/api/contracts/{made.data['id']}/", {"closed": True}, format="json").data["closed"] is True


# Functiile adaugate listelor


def test_supplier_code_is_added_by_hand(admin):
    vendor = Partner.objects.create(name="Furnizor SRL")
    laptop = Product.objects.create(code="L1", name="Laptop")
    api = api_for(admin)
    body = {"partner": vendor.pk, "product": laptop.pk, "code": " abc-1 ", "name": " Notebook 15 "}
    made = api.post("/api/supplier-products/", body, format="json")
    assert made.status_code == 201 and made.data["code"] == "abc-1" and made.data["name"] == "Notebook 15"
    assert ChangeEntry.objects.filter(model="Cod de furnizor", action="create").exists()
    again = api.post("/api/supplier-products/", body, format="json")
    assert again.status_code == 400 and "există deja" in again.data["detail"]
    assert api.post("/api/supplier-products/", {"partner": vendor.pk, "product": laptop.pk, "name": ""}, format="json").status_code == 400
    assert api.post("/api/supplier-products/", {"partner": 0, "product": laptop.pk, "name": "x"}, format="json").status_code == 400


def test_contract_with_documents_is_not_deleted(admin, company):
    client = Partner.objects.create(name="Client SRL")
    used = Contract.objects.create(partner=client, name="Principal")
    Document.objects.create(company=company, doc_type="invoice", date=timezone.localdate(), partner=client, contract=used)
    api = api_for(admin)
    answer = api.delete(f"/api/contracts/{used.pk}/")
    assert answer.status_code == 400 and "1 documente" in answer.data["detail"]
    free = Contract.objects.create(partner=client, name="Vechi")
    assert api.delete(f"/api/contracts/{free.pk}/").status_code == 204


def test_money_account_is_deleted_only_when_unused(admin, company):
    from cash.models import MoneyAccount

    api = api_for(admin)
    used = MoneyAccount.objects.create(company=company, name="Casa", kind="cash")
    Document.objects.create(company=company, doc_type="cash_in", date=timezone.localdate(), money_account=used)
    answer = api.delete(f"/api/money-accounts/{used.pk}/")
    assert answer.status_code == 400 and "documente" in answer.data["detail"]
    linked = MoneyAccount.objects.create(company=company, name="maib lei", kind="bank", bank_ref="2251")
    assert api.delete(f"/api/money-accounts/{linked.pk}/").status_code == 400
    free = MoneyAccount.objects.create(company=company, name="Casa veche", kind="cash")
    assert api.delete(f"/api/money-accounts/{free.pk}/").status_code == 204
    assert MoneyAccount.objects.filter(pk=used.pk).exists() and not MoneyAccount.objects.filter(pk=free.pk).exists()


def test_duplicate_category_is_merged_into_another(admin, company):
    from bank.models import BankRule

    api = api_for(admin)
    keep = Category.objects.create(name="Transport", kind="expense")
    twin = Category.objects.create(name="Transport marfă", kind="expense")
    doc = Document.objects.create(company=company, doc_type="cash_out", date=timezone.localdate(), category=twin)
    rule = BankRule.objects.create(name="Curier", category=twin)
    answer = api.post(f"/api/categories/{twin.pk}/merge/", {"into": keep.pk}, format="json")
    assert answer.status_code == 200 and answer.data["moved"] == 1
    doc.refresh_from_db()
    rule.refresh_from_db()
    assert doc.category_id == keep.pk and rule.category_id == keep.pk and not Category.objects.filter(pk=twin.pk).exists()
    assert ChangeEntry.objects.filter(model="Articol de bani", action="delete").exists()
    income = Category.objects.create(name="Dobânzi", kind="income")
    assert api.post(f"/api/categories/{keep.pk}/merge/", {"into": income.pk}, format="json").status_code == 400
    assert api.post(f"/api/categories/{keep.pk}/merge/", {"into": keep.pk}, format="json").status_code == 400
    sent = Category.objects.create(name="Telefon", kind="expense")
    ExchangeItem.objects.create(company=company, kind="category", object_id=sent.pk, code_1c="00012")
    assert api.post(f"/api/categories/{sent.pk}/merge/", {"into": keep.pk}, format="json").status_code == 400


# Drepturi stranse dupa verificarea colegului


def test_only_who_keeps_the_books_changes_accounting_schemes(db):
    scheme = [{"name": "Marfă", "supplier": "521.1", "debit": "217.1", "vat": "534.2"}]
    director = api_for(user_with_role("dir", "director"))
    assert director.get("/api/accounting-schemes/").status_code == 200
    assert director.put("/api/accounting-schemes/", scheme, format="json").status_code == 400
    assert api_for(user_with_role("conta", "accountant")).put("/api/accounting-schemes/", scheme, format="json").status_code == 200


def test_only_admin_changes_warehouses(admin, company):
    from catalog.models import Warehouse

    store = Warehouse.objects.create(company=company, name="Magazin")
    operator = api_for(user_with_role("ana", "operator"))
    assert operator.get("/api/warehouses/").status_code == 200
    assert operator.post("/api/warehouses/", {"company": company.id, "name": "Alt"}, format="json").status_code == 403
    assert operator.patch(f"/api/warehouses/{store.pk}/", {"name": "Schimbat"}, format="json").status_code == 403
    assert operator.delete(f"/api/warehouses/{store.pk}/").status_code == 403
    assert api_for(admin).patch(f"/api/warehouses/{store.pk}/", {"name": "Magazin centru"}, format="json").status_code == 200
