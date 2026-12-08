"""Conturi: sesiuni pe dispozitiv, blocare temporara, verificare in doi pasi, jurnal, trafic, actualizare semnata."""
import base64
import time
from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import totp
from accounts.middleware import flush
from accounts.models import AccountSecurity, ChangeEntry, DeviceSession, LoginEvent, SecuritySetting
from catalog.models import Product

from .helpers import PASSWORD, api_for, user_with_role


def login(username, password=PASSWORD, code=None, ip="10.0.0.5"):
    body = {"username": username, "password": password}
    if code:
        body["code"] = code
    return APIClient().post("/api/login/", body, REMOTE_ADDR=ip, HTTP_USER_AGENT="Teste/1.0")


def with_key(key):
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Token {key}")
    return api


@pytest.fixture
def admin(db):
    return user_with_role("sef", "admin")


# Sesiuni pe dispozitiv


def test_login_opens_a_session_that_stores_only_a_hash(db):
    user_with_role("ana", "seller")
    key = login("ana").data["token"]
    session = DeviceSession.objects.get()
    assert key not in session.key_hash and len(session.key_hash) == 64
    assert session.ip == "10.0.0.5" and session.user_agent == "Teste/1.0"
    assert with_key(key).get("/api/me/").status_code == 200


def test_logout_closes_only_this_device(db):
    user_with_role("ana", "seller")
    first, second = login("ana").data["token"], login("ana").data["token"]
    assert with_key(first).post("/api/logout/").status_code == 204
    assert with_key(first).get("/api/me/").status_code == 401
    assert with_key(second).get("/api/me/").status_code == 200


def test_idle_session_expires(db, settings):
    user_with_role("ana", "seller")
    key = login("ana").data["token"]
    DeviceSession.objects.update(last_seen=timezone.now() - timedelta(hours=settings.ERP_SESSION_IDLE_HOURS + 1))
    assert with_key(key).get("/api/me/").status_code == 401
    assert not DeviceSession.objects.exists()


def test_old_session_expires_even_if_used(db, settings):
    user_with_role("ana", "seller")
    key = login("ana").data["token"]
    DeviceSession.objects.update(created_at=timezone.now() - timedelta(days=settings.ERP_SESSION_MAX_DAYS + 1))
    assert with_key(key).get("/api/me/").status_code == 401


def test_user_sees_and_closes_his_own_devices(db):
    user = user_with_role("ana", "seller")
    here = with_key(login("ana").data["token"])
    other = login("ana", ip="10.0.0.9").data["token"]
    rows = here.get("/api/me/sessions/").data
    assert len(rows) == 2 and sum(row["current"] for row in rows) == 1
    far = next(row for row in rows if not row["current"])
    assert here.delete(f"/api/me/sessions/{far['id']}/").status_code == 204
    assert with_key(other).get("/api/me/").status_code == 401
    assert DeviceSession.objects.filter(user=user).count() == 1


def test_admin_disconnects_any_device(admin):
    user_with_role("ana", "seller")
    key = login("ana").data["token"]
    api = api_for(admin)
    target = next(row for row in api.get("/api/sessions/").data if row["user"] == "ana")
    assert api.delete(f"/api/sessions/{target['id']}/").status_code == 204
    assert with_key(key).get("/api/me/").status_code == 401
    assert ChangeEntry.objects.filter(model="Dispozitiv").exists()


def test_sessions_list_is_only_for_admin(db):
    assert api_for(user_with_role("ana", "accountant")).get("/api/sessions/").status_code == 403


# Blocare si istoric


def test_account_locks_after_five_wrong_passwords(db, settings):
    user_with_role("ana", "seller")
    for _ in range(settings.ERP_LOCK_AFTER_FAILURES):
        assert login("ana", "gresita").status_code == 400
    response = login("ana")
    assert response.status_code == 400 and "blocat" in response.data["detail"]
    assert AccountSecurity.objects.get(user__username="ana").locked_until > timezone.now()


def test_admin_unlocks_an_account(admin, settings):
    user = user_with_role("ana", "seller")
    for _ in range(settings.ERP_LOCK_AFTER_FAILURES):
        login("ana", "gresita")
    api_for(admin).patch(f"/api/users/{user.id}/", {"unlock": True}, format="json")
    assert login("ana").status_code == 200


def test_unknown_user_and_wrong_password_look_the_same(db):
    user_with_role("ana", "seller")
    assert login("nimeni").data == login("ana", "gresita").data


def test_every_attempt_is_in_login_history(admin):
    user_with_role("ana", "seller")
    login("ana", "gresita")
    login("ana")
    rows = api_for(admin).get("/api/audit/logins/").data
    assert [(row["username"], row["ok"]) for row in rows[:2]] == [("ana", True), ("ana", False)]
    assert api_for(admin).get("/api/audit/logins/?failed=1").data[0]["reason"] == "parolă greșită"


def test_real_address_comes_from_caddy_only(db):
    user_with_role("ana", "seller")
    login("ana", ip="127.0.0.1")
    APIClient().post("/api/login/", {"username": "ana", "password": PASSWORD}, REMOTE_ADDR="127.0.0.1", HTTP_X_FORWARDED_FOR="1.2.3.4, 10.0.0.7")
    APIClient().post("/api/login/", {"username": "ana", "password": PASSWORD}, REMOTE_ADDR="10.0.0.8", HTTP_X_FORWARDED_FOR="6.6.6.6")
    assert list(LoginEvent.objects.order_by("id").values_list("ip", flat=True)) == ["127.0.0.1", "10.0.0.7", "10.0.0.8"]


# Verificare in doi pasi


def test_totp_matches_rfc_6238():
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert totp.code_at(secret, 59 // 30) == "287082"
    assert totp.code_at(secret, 1111111109 // 30) == "081804"


def enable_two_factor(api):
    secret = api.post("/api/me/2fa/", {"step": "start"}, format="json").data["secret"]
    assert api.post("/api/me/2fa/", {"step": "confirm", "code": totp.code_at(secret, int(time.time() // 30))}, format="json").status_code == 200
    return secret


def test_two_factor_setup_gives_qr_and_needs_a_valid_code(db):
    user_with_role("ana", "seller")
    api = with_key(login("ana").data["token"])
    started = api.post("/api/me/2fa/", {"step": "start"}, format="json").data
    assert started["qr"].startswith("<svg") and started["uri"].startswith("otpauth://totp/DM:ana")
    assert api.post("/api/me/2fa/", {"step": "confirm", "code": "000000"}, format="json").status_code == 400
    assert AccountSecurity.objects.get(user__username="ana").totp_enabled is False


def test_login_asks_for_code_after_two_factor_is_on(db):
    user_with_role("ana", "seller")
    secret = enable_two_factor(with_key(login("ana").data["token"]))
    assert login("ana").data == {"need_code": True}
    assert login("ana", code="123456").status_code == 400
    code = totp.code_at(secret, int(time.time() // 30) + 1)
    assert "token" in login("ana", code=code).data
    assert login("ana", code=code).status_code == 400, "acelasi cod nu merge de doua ori"


def test_wrong_codes_also_lock_the_account(db, settings):
    user_with_role("ana", "seller")
    enable_two_factor(with_key(login("ana").data["token"]))
    for _ in range(settings.ERP_LOCK_AFTER_FAILURES):
        login("ana", code="000000")
    assert "blocat" in login("ana").data["detail"]


def test_admin_resets_lost_phone(admin):
    user = user_with_role("ana", "seller")
    enable_two_factor(with_key(login("ana").data["token"]))
    api_for(admin).patch(f"/api/users/{user.id}/", {"reset_2fa": True}, format="json")
    assert "token" in login("ana").data


def test_required_two_factor_needs_it_on_the_admin_first(admin):
    api = api_for(admin)
    assert api.patch("/api/security-settings/", {"require_2fa_admins": True}, format="json").status_code == 400
    enable_two_factor(api)
    assert api.patch("/api/security-settings/", {"require_2fa_admins": True}, format="json").data["require_2fa_admins"] is True


def test_admin_without_two_factor_can_only_set_it_up(admin):
    other = user_with_role("alt", "admin")
    enable_two_factor(api_for(admin))
    SecuritySetting.put("require_2fa_admins", True)
    api = with_key(login("alt").data["token"])
    assert api.get("/api/me/").data["must_set_up_two_factor"] is True
    assert api.get("/api/users/").status_code == 403
    enable_two_factor(api)
    assert api.get("/api/users/").status_code == 200
    assert other.security.totp_enabled


# Jurnal de schimbari


def test_change_journal_keeps_old_and_new_values(admin):
    api = api_for(admin)
    product_id = api.post("/api/products/", {"code": "P9", "name": "Monitor"}, format="json").data["id"]
    api.patch(f"/api/products/{product_id}/", {"name": "Monitor 27"}, format="json")
    api.delete(f"/api/products/{product_id}/")
    rows = api.get("/api/audit/changes/?model=Produs").data
    assert [row["action"] for row in rows] == ["delete", "update", "create"]
    update = rows[1]
    assert update["user"] == "sef" and list(update["changes"].values()) == [["Monitor", "Monitor 27"]]


def test_changes_outside_requests_are_not_logged(db):
    Product.objects.create(code="X", name="Din script")
    assert not ChangeEntry.objects.exists()


def test_user_management_is_journaled(admin):
    api = api_for(admin)
    user_id = api.post("/api/users/", {"username": "ana", "password": "o-parola-lunga-9", "role": "operator"}, format="json").data["id"]
    api.patch(f"/api/users/{user_id}/", {"role": "storekeeper", "active": False}, format="json")
    entry = ChangeEntry.objects.filter(model="Utilizator", action="update").get()
    assert entry.changes["rol"] == ["Operator", "Depozitar"] and entry.changes["acces"] == ["activ", "blocat"]


def test_user_without_history_can_be_deleted(admin):
    api = api_for(admin)
    user_id = api.post("/api/users/", {"username": "ana", "password": "o-parola-lunga-9", "role": "operator"}, format="json").data["id"]
    assert api.delete(f"/api/users/{user_id}/").status_code == 204
    assert not User.objects.filter(username="ana").exists()


def test_user_with_history_is_blocked_not_deleted(admin):
    user = user_with_role("ana", "admin")
    api_for(user).post("/api/products/", {"code": "P1", "name": "Monitor"}, format="json")
    assert api_for(admin).delete(f"/api/users/{user.id}/").status_code == 400


# Trafic si stare


def test_traffic_is_counted_per_user(admin):
    api = api_for(admin)
    for _ in range(3):
        api.get("/api/me/")
    flush()
    data = api.get("/api/audit/traffic/").data
    assert next(row for row in data["users"] if row["user"] == "sef")["requests"] >= 3


def test_system_status_reports_the_basics(admin):
    data = api_for(admin).get("/api/system/status/").data
    assert {"version", "database", "disks", "backup", "sessions", "update"} <= set(data)


def test_admin_screens_are_closed_to_others(db):
    api = api_for(user_with_role("ana", "director"))
    for url in ["/api/audit/changes/", "/api/audit/logins/", "/api/audit/traffic/", "/api/system/status/", "/api/system/update/"]:
        assert api.get(url).status_code == 403, url


# Actualizare semnata


@pytest.fixture
def signing(settings, tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private = Ed25519PrivateKey.generate()
    raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    settings.ERP_RELEASE_PUBLIC_KEY = base64.b64encode(raw).decode()
    settings.ERP_UPDATE_DIR = str(tmp_path / "incoming")
    settings.ERP_UPDATE_STATUS = str(tmp_path / "update-status.json")
    settings.ERP_VERSION = "erp-20261101-000000"
    return private


def upload(api, name, content, signature):
    return api.post("/api/system/update/", {
        "package": SimpleUploadedFile(name, content), "signature": SimpleUploadedFile(f"{name}.sig", signature),
    }, format="multipart")


def test_signed_package_is_queued(admin, signing, tmp_path):
    content = b"pachet"
    signature = base64.b64encode(signing.sign(content))
    response = upload(api_for(admin), "erp-20261109-120000.zip", content, signature)
    assert response.status_code == 202, response.data
    assert (tmp_path / "incoming" / "erp-20261109-120000.zip").read_bytes() == content
    assert api_for(admin).get("/api/system/update/").data["state"] == "queued"


def test_forged_package_is_refused(admin, signing, tmp_path):
    signature = base64.b64encode(signing.sign(b"original"))
    response = upload(api_for(admin), "erp-20261109-120000.zip", b"modificat", signature)
    assert response.status_code == 400 and "Semnătura" in response.data["detail"]
    assert not list((tmp_path / "incoming").iterdir())


def test_older_version_is_refused(admin, signing):
    content = b"vechi"
    response = upload(api_for(admin), "erp-20261001-000000.zip", content, base64.b64encode(signing.sign(content)))
    assert response.status_code == 400 and "mai nouă" in response.data["detail"]


def test_update_is_only_for_admin(signing, db):
    content = b"x"
    api = api_for(user_with_role("ana", "accountant"))
    assert upload(api, "erp-20261109-120000.zip", content, base64.b64encode(signing.sign(content))).status_code == 403


def test_server_command_resets_a_lost_phone(db):
    from django.core.management import call_command

    user_with_role("ana", "admin")
    enable_two_factor(with_key(login("ana").data["token"]))
    call_command("reset_2fa", "ana")
    assert "token" in login("ana").data


def test_unknown_user_locks_the_same_way(db, settings):
    user_with_role("ana", "seller")
    for _ in range(settings.ERP_LOCK_AFTER_FAILURES):
        login("ana", "gresita")
        login("nimeni", "gresita")
    assert login("ana").data == login("nimeni").data


def test_a_code_is_claimed_only_once(db):
    from accounts.services import claim_step

    user = user_with_role("ana", "seller")
    security = AccountSecurity.objects.create(user=user, totp_enabled=True, totp_secret="X", totp_last_step=10)
    assert claim_step(security, 11) is True
    assert claim_step(security, 11) is False


def test_enabling_two_factor_signs_out_other_devices(db):
    user_with_role("ana", "seller")
    here, other = with_key(login("ana").data["token"]), with_key(login("ana").data["token"])
    enable_two_factor(here)
    assert here.get("/api/me/").status_code == 200
    assert other.get("/api/me/").status_code == 401
