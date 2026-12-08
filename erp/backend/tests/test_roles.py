"""Rolurile se aplica pe server, indiferent ce arata interfata."""
from datetime import date

import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from documents.models import Document

from .helpers import PASSWORD, api_for, user_with_role


def client_for(role):
    return api_for(user_with_role(role, role))


def draft(company, doc_type, partner=None):
    return Document.objects.create(company=company, doc_type=doc_type, date=date(2026, 11, 6), partner=partner)


@pytest.fixture
def admin(db):
    return client_for("admin")


def invoice_payload(company, client, product, warehouse):
    return {
        "company": company.id, "doc_type": "invoice", "date": "2026-11-06", "partner": client.id, "warehouse": warehouse.id,
        "lines": [{"product": product.id, "qty": "1", "price": "10", "vat_rate": "20"}],
    }


# Acces de baza


def test_user_without_role_cannot_use_the_application(db):
    api = api_for(User.objects.create_user("nou", password=PASSWORD))
    response = api.get("/api/products/")
    assert response.status_code == 403
    assert "rol" in str(response.data["detail"])


def test_user_without_role_can_read_who_he_is(db):
    data = api_for(User.objects.create_user("nou", password=PASSWORD)).get("/api/me/").data
    assert data["role"] is None and data["documents"] == []


def test_superuser_is_administrator(db):
    data = api_for(User.objects.create_superuser("root", password=PASSWORD)).get("/api/me/").data
    assert data["role"] == "admin" and "admin" in data["areas"]


def test_me_says_what_the_seller_may_do(db):
    data = client_for("seller").get("/api/me/").data
    assert data["role_title"] == "Vânzător"
    assert "invoice" in data["documents"] and "receipt" not in data["documents"]
    assert data["sees_all"] is False


# Documente


def test_seller_creates_invoice_but_not_receipt(db, company, client, product, warehouse):
    api = client_for("seller")
    assert api.post("/api/documents/", invoice_payload(company, client, product, warehouse), format="json").status_code == 201
    payload = {**invoice_payload(company, client, product, warehouse), "doc_type": "receipt"}
    assert api.post("/api/documents/", payload, format="json").status_code == 403


def test_seller_cannot_turn_his_invoice_into_a_receipt(db, company, client, product, warehouse):
    api = client_for("seller")
    doc_id = api.post("/api/documents/", invoice_payload(company, client, product, warehouse), format="json").data["id"]
    assert api.patch(f"/api/documents/{doc_id}/", {"doc_type": "receipt"}, format="json").status_code == 403


def test_warehouse_cannot_post_invoice(db, company, client):
    doc = draft(company, "invoice", client)
    assert client_for("warehouse").post(f"/api/documents/{doc.id}/post/").status_code in (403, 404)
    doc.refresh_from_db()
    assert doc.status == Document.DRAFT


def test_each_role_sees_only_its_journals(db, company, client):
    draft(company, "invoice", client)
    draft(company, "receipt", client)
    seen = [row["doc_type"] for row in client_for("seller").get("/api/documents/").data]
    assert seen == ["invoice"]


def test_director_sees_everything_and_changes_nothing(db, company, client, product, warehouse):
    doc = draft(company, "invoice", client)
    api = client_for("director")
    assert len(api.get("/api/documents/").data) == 1
    assert api.post(f"/api/documents/{doc.id}/post/").status_code == 403
    assert api.post("/api/documents/", invoice_payload(company, client, product, warehouse), format="json").status_code == 403
    assert api.patch(f"/api/products/{product.id}/", {"name": "Alt"}, format="json").status_code == 403


def test_accountant_works_with_every_document_type(db, company, client, product, warehouse):
    api = client_for("accountant")
    payload = {**invoice_payload(company, client, product, warehouse), "doc_type": "receipt"}
    assert api.post("/api/documents/", payload, format="json").status_code == 201


# Nomenclatoare si trezorerie


def test_seller_edits_partners_not_products(db, client, product):
    api = client_for("seller")
    assert api.patch(f"/api/partners/{client.id}/", {"phone": "1"}, format="json").status_code == 200
    assert api.patch(f"/api/products/{product.id}/", {"name": "Alt"}, format="json").status_code == 403
    assert api.get("/api/products/").status_code == 200


def test_warehouse_edits_products_not_partners(db, client, product):
    api = client_for("warehouse")
    assert api.patch(f"/api/products/{product.id}/", {"name": "Alt"}, format="json").status_code == 200
    assert api.patch(f"/api/partners/{client.id}/", {"phone": "1"}, format="json").status_code == 403


def test_account_statement_is_not_for_seller(db, company):
    account = company.moneyaccount_set.first()
    assert client_for("seller").get(f"/api/money-accounts/{account.id}/statement/").status_code == 403
    assert client_for("director").get(f"/api/money-accounts/{account.id}/statement/").status_code == 200


def test_seller_does_not_see_money_balances(db, company):
    assert client_for("seller").get("/api/money-accounts/").data[0]["balance"] is None
    assert client_for("director").get("/api/money-accounts/").data[0]["balance"] is not None


def test_seller_sees_stock_quantities_but_not_cost(db, company, vendor, product, warehouse):
    api = client_for("accountant")
    payload = {**invoice_payload(company, vendor, product, warehouse), "doc_type": "receipt"}
    api.post(f"/api/documents/{api.post('/api/documents/', payload, format='json').data['id']}/post/")
    seller = client_for("seller").get("/api/stock/").data[0]
    assert seller["value"] is None and seller["qty"]
    assert client_for("warehouse").get("/api/stock/").data[0]["value"] is not None
    assert client_for("director").get("/api/stock/").data[0]["value"] is not None


def test_only_treasury_changes_accounts(db, company):
    account = company.moneyaccount_set.first()
    assert client_for("seller").patch(f"/api/money-accounts/{account.id}/", {"name": "X"}, format="json").status_code == 403


def test_only_administrator_changes_the_company(db, company):
    assert client_for("accountant").patch(f"/api/companies/{company.id}/", {"name": "X"}, format="json").status_code == 403
    assert client_for("admin").patch(f"/api/companies/{company.id}/", {"name": "X"}, format="json").status_code == 200


# Integrari


@pytest.mark.parametrize("url", ["/api/efactura/outgoing/?company=1", "/api/sync1c/summary/?company=1"])
def test_integrations_are_closed_for_seller(db, url):
    assert client_for("seller").get(url).status_code == 403


def test_warehouse_sees_incoming_invoices(db):
    assert client_for("warehouse").get("/api/efactura/incoming/").status_code == 200


def test_access_settings_are_only_for_administrator(db):
    assert client_for("director").get("/api/efactura/settings/").status_code == 403
    assert client_for("accountant").get("/api/efactura/logs/?date_from=2026-11-01&date_to=2026-11-06").status_code == 403


# Utilizatori


def test_only_administrator_manages_users(db):
    assert client_for("accountant").get("/api/users/").status_code == 403
    assert client_for("admin").get("/api/users/").status_code == 200


def test_administrator_creates_user_who_can_log_in(admin):
    body = {"username": "ana", "name": "Ana", "password": "o-parola-lunga-9", "role": "operator"}
    created = admin.post("/api/users/", body, format="json")
    assert created.status_code == 201
    assert "password" not in created.data
    login = APIClient().post("/api/login/", {"username": "ana", "password": "o-parola-lunga-9"})
    assert login.status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"username": "", "password": "o-parola-lunga-9", "role": "operator"},
        {"username": "ana", "password": "scurta", "role": "operator"},
        {"username": "ana", "password": "o-parola-lunga-9", "role": "sef-mare"},
    ],
)
def test_bad_user_is_refused(admin, body):
    assert admin.post("/api/users/", body, format="json").status_code == 400
    assert not User.objects.filter(username="ana").exists()


def test_duplicate_username_is_refused_whatever_the_case(admin):
    body = {"username": "Ana", "password": "o-parola-lunga-9", "role": "operator"}
    admin.post("/api/users/", body, format="json")
    assert admin.post("/api/users/", {**body, "username": "ana"}, format="json").status_code == 400


def test_role_change_applies_immediately(admin):
    user = user_with_role("ana", "seller")
    api = api_for(user)
    assert api.get("/api/sync1c/summary/?company=1").status_code == 403
    admin.patch(f"/api/users/{user.id}/", {"role": "storekeeper"}, format="json")
    assert api.get("/api/me/").data["role"] == "storekeeper"


def test_old_roles_can_no_longer_be_assigned(admin):
    user = user_with_role("ana", "operator")
    assert admin.patch(f"/api/users/{user.id}/", {"role": "seller"}, format="json").status_code == 400
    assert admin.post("/api/users/", {"username": "ion", "password": "o-parola-lunga-9", "role": "accountant"}, format="json").status_code == 400


def test_blocked_user_loses_access_at_once(admin):
    user = user_with_role("ana", "seller")
    api = api_for(user)
    admin.patch(f"/api/users/{user.id}/", {"active": False}, format="json")
    assert api.get("/api/products/").status_code == 401
    assert APIClient().post("/api/login/", {"username": "ana", "password": PASSWORD}).status_code == 400


def test_password_reset_closes_old_sessions(admin):
    user = user_with_role("ana", "seller")
    api = api_for(user)
    admin.patch(f"/api/users/{user.id}/", {"password": "alta-parola-lunga-9"}, format="json")
    assert api.get("/api/products/").status_code == 401


def test_administrator_cannot_remove_his_own_access(db):
    user = user_with_role("sef", "admin")
    api = api_for(user)
    assert api.patch(f"/api/users/{user.id}/", {"role": "seller"}, format="json").status_code == 400
    assert api.patch(f"/api/users/{user.id}/", {"active": False}, format="json").status_code == 400
    assert api.get("/api/me/").data["role"] == "admin"


def test_user_list_has_no_password_data(admin):
    assert "password" not in admin.get("/api/users/").data[0]


# Parola proprie si autentificare


def test_change_own_password_keeps_this_device_and_closes_the_others(db):
    user = user_with_role("ana", "seller")
    here, other = api_for(user), api_for(user)
    response = here.post("/api/me/password/", {"current": PASSWORD, "new": "alta-parola-lunga-9"}, format="json")
    assert response.status_code == 200
    user.refresh_from_db()
    assert user.check_password("alta-parola-lunga-9")
    assert here.get("/api/me/").status_code == 200
    assert other.get("/api/me/").status_code == 401


def test_change_password_needs_the_current_one(db):
    user = user_with_role("ana", "seller")
    response = api_for(user).post("/api/me/password/", {"current": "gresita", "new": "alta-parola-lunga-9"}, format="json")
    assert response.status_code == 400
    user.refresh_from_db()
    assert user.check_password(PASSWORD)


def test_weak_new_password_is_refused(db):
    api = api_for(user_with_role("ana", "seller"))
    assert api.post("/api/me/password/", {"current": PASSWORD, "new": "12345"}, format="json").status_code == 400


def test_login_attempts_are_limited(db, settings):
    from django.core.cache import cache

    from api.views.users import LoginView

    cache.clear()
    LoginView.throttle_classes[0].THROTTLE_RATES = {"login": "3/min", "login-user": "100/min"}
    try:
        answers = [APIClient().post("/api/login/", {"username": "x", "password": "y"}).status_code for _ in range(4)]
    finally:
        cache.clear()
        LoginView.throttle_classes[0].THROTTLE_RATES = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    assert answers == [400, 400, 400, 429]


def test_partner_statement_needs_the_partners_area(db, client):
    assert client_for("warehouse").get(f"/api/partners/{client.id}/statement/").status_code == 403
    assert client_for("seller").get(f"/api/partners/{client.id}/statement/").status_code == 200


def test_login_limit_holds_for_one_username_from_many_addresses(db, settings):
    from django.core.cache import cache

    from api.views.users import LoginView

    cache.clear()
    old = [throttle.THROTTLE_RATES for throttle in LoginView.throttle_classes]
    for throttle in LoginView.throttle_classes:
        throttle.THROTTLE_RATES = {"login": "100/min", "login-user": "3/min"}
    try:
        answers = [
            APIClient().post("/api/login/", {"username": "Ana", "password": "y"}, HTTP_X_FORWARDED_FOR=f"10.0.0.{i}").status_code
            for i in range(4)
        ]
    finally:
        cache.clear()
        for throttle, rates in zip(LoginView.throttle_classes, old):
            throttle.THROTTLE_RATES = rates
    assert answers == [400, 400, 400, 429]


def test_warehouse_does_not_see_partner_balances(db, client):
    assert client_for("warehouse").get("/api/partners/").data[0]["balance"] is None
    assert client_for("seller").get("/api/partners/").data[0]["balance"] is not None
