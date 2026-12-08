"""Meniul Administrare: reguli de securitate, dispozitive cu nume, baza 1C, jurnalul unic, starea sistemului,
sarcinile automate, perioada inchisa si drepturile pe roluri."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import policy
from accounts.models import ChangeEntry, DeviceName, DeviceSession, LoginEvent, SecuritySetting
from catalog.models import Product
from core import health, journal, tasks
from core.exceptions import BusinessError
from inventory import counting
from sync1c import base, direct
from sync1c.models import SyncJob

from .conftest import D1
from .helpers import PASSWORD, api_for, user_with_role

COPY, LIVE = r"E:\1C\copie", r"D:\1C\activa"
DEVICE = "scaner-0001-abcdef"


@pytest.fixture
def admin(db):
    return user_with_role("sef", "admin")


def login(username, password=PASSWORD, device=None):
    body = {"username": username, "password": password}
    if device:
        body["device"] = device
    return APIClient().post("/api/login/", body, REMOTE_ADDR="10.0.0.5", HTTP_USER_AGENT="Teste/1.0")


def with_key(key):
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Token {key}")
    return api


# Reguli de securitate


def test_admin_changes_security_rules_within_limits(admin):
    api = api_for(admin)
    answer = api.patch("/api/security-settings/", {"lock_after": 3, "idle_hours": 2}, format="json")
    assert answer.status_code == 200 and (answer.data["lock_after"], answer.data["idle_hours"]) == (3, 2)
    assert answer.data["limits"]["lock_after"] == [3, 20]
    assert ChangeEntry.objects.filter(model="Setări de securitate", title="Reguli de securitate").exists()
    assert api.patch("/api/security-settings/", {"lock_after": 1}, format="json").status_code == 400
    assert policy.value("lock_after") == 3


def test_lock_follows_the_chosen_rule(admin):
    user_with_role("ana", "operator")
    policy.save({"lock_after": 3})
    for _ in range(3):
        login("ana", "gresita")
    assert "blocat" in login("ana").data["detail"]


def test_password_length_follows_the_chosen_rule(admin):
    api = api_for(admin)
    policy.save({"min_password": 14})
    body = {"username": "nou", "role": "operator", "password": "Parola-de-12"}
    assert api.post("/api/users/", body, format="json").status_code == 400
    assert api.post("/api/users/", {**body, "password": "Parola-lunga-de-20-x"}, format="json").status_code == 201


def test_idle_limit_follows_the_chosen_rule(admin):
    key = login("sef").data["token"]
    policy.save({"idle_hours": 1})
    DeviceSession.objects.update(last_seen=timezone.now() - timedelta(hours=2))
    assert with_key(key).get("/api/me/").status_code == 401


# Utilizatori


def test_admin_renames_a_user(admin):
    ana = user_with_role("ana", "operator")
    api = api_for(admin)
    answer = api.patch(f"/api/users/{ana.pk}/", {"username": "ana.popa", "name": "Ana Popa"}, format="json")
    assert (answer.data["username"], answer.data["name"]) == ("ana.popa", "Ana Popa")
    assert ChangeEntry.objects.filter(model="Utilizator").latest("id").changes["utilizator"] == ["ana", "ana.popa"]
    assert api.patch(f"/api/users/{ana.pk}/", {"username": "SEF"}, format="json").status_code == 400
    assert api.patch(f"/api/users/{ana.pk}/", {"username": " "}, format="json").status_code == 400


def test_user_list_counts_only_live_devices(admin):
    ana = user_with_role("ana", "operator")
    login("ana")
    login("ana")
    old = DeviceSession.objects.filter(user=ana).first()
    DeviceSession.objects.filter(pk=old.pk).update(last_seen=timezone.now() - timedelta(days=3))
    api = api_for(admin)
    row = next(row for row in api.get("/api/users/").data if row["username"] == "ana")
    assert row["sessions"] == 1
    assert len([s for s in api.get("/api/sessions/").data if s["user"] == "ana"]) == 1


# Dispozitive cu nume


def test_device_name_stays_with_the_device(admin):
    user_with_role("dan", "storekeeper")
    login("dan", device=DEVICE)
    session = DeviceSession.objects.get(user__username="dan")
    api = api_for(admin)
    answer = api.patch(f"/api/sessions/{session.pk}/", {"device_name": "Casa 1"}, format="json")
    assert answer.data["device_name"] == "Casa 1"
    assert DeviceName.objects.get(device=DEVICE).name == "Casa 1"
    # La urmatoarea intrare de pe acelasi aparat denumirea e deja acolo, si in istoricul de conectari.
    DeviceSession.objects.filter(user__username="dan").delete()
    login("dan", device=DEVICE)
    assert DeviceSession.objects.get(user__username="dan").name == "Casa 1"
    assert LoginEvent.objects.filter(username="dan").first().device == "Casa 1"
    assert any(row["device_name"] == "Casa 1" for row in api.get("/api/sessions/").data)


def test_journals_say_which_device_did_the_work(admin, company, warehouse):
    dan = user_with_role("dan", "storekeeper")
    DeviceName.objects.create(device=DEVICE, name="Casa 1")
    scanner = with_key(login("dan", device=DEVICE).data["token"])
    session = counting.start(company, warehouse, "Inventar")
    laptop = Product.objects.create(code="L1", name="Laptop", tracks_serials=True)
    assert scanner.post(f"/api/counts/{session.pk}/products/{laptop.pk}/", {"action": "scan", "number": "SN1"}, format="json").status_code == 200
    assert session.events.first().device == "Casa 1"
    assert session.events.first().user == dan


def test_device_code_must_look_like_a_code(admin):
    login("sef", device="<script>")
    assert DeviceSession.objects.get(user=admin).device == ""


# Depozitarul nu schimba preturi de pe scaner


def test_storekeeper_cannot_change_prices_from_the_scanner(db):
    laptop = Product.objects.create(code="L1", name="Laptop", sale_price=100, vat_rate=20)
    scanner = api_for(user_with_role("dan", "storekeeper"))
    body = {"name": "Laptop 15", "barcode": "594000", "sale_price": "1", "vat_rate": "0", "disabled": True}
    assert scanner.post(f"/api/counts/product/{laptop.pk}/", body, format="json").status_code == 200
    laptop.refresh_from_db()
    # La un produs care exista deja depozitarul schimba doar codul de bare; denumirea ramane a operatorului.
    assert (laptop.name, laptop.barcode) == ("Laptop", "594000")
    assert (laptop.sale_price, laptop.vat_rate, laptop.disabled) == (100, 20, False)


def test_operator_still_changes_prices_from_the_scanner(db):
    laptop = Product.objects.create(code="L1", name="Laptop", sale_price=100)
    operator = api_for(user_with_role("ana", "operator"))
    assert operator.post(f"/api/counts/product/{laptop.pk}/", {"sale_price": "120"}, format="json").status_code == 200
    laptop.refresh_from_db()
    assert laptop.sale_price == 120


# Baza 1C


@pytest.fixture
def bases(settings):
    settings.ONEC_BASE_PATH = COPY
    settings.ONEC_BASES = f"Copie de test|{COPY};Baza activă|{LIVE}\\"
    return settings


def test_base_comes_from_the_server_until_the_admin_chooses(admin, bases):
    info = api_for(admin).get("/api/system/onec-base/").data
    assert (info["current"], info["name"]) == (COPY, "Copie de test")
    assert [(row["name"], row["current"]) for row in info["bases"]] == [("Copie de test", True), ("Baza activă", False)]


def test_admin_switches_the_base_with_his_password(admin, bases, company):
    api = api_for(admin)
    assert api.post("/api/system/onec-base/", {"path": LIVE, "password": "alta"}, format="json").status_code == 400
    assert base.current() == COPY
    answer = api.post("/api/system/onec-base/", {"path": LIVE, "password": PASSWORD}, format="json")
    assert answer.status_code == 200 and answer.data["name"] == "Baza activă"
    assert base.current() == LIVE and direct.configured()
    assert direct._same_base("d:\\1c\\ACTIVA\\") and not direct._same_base(COPY)
    assert ChangeEntry.objects.get(model="Baza 1C").changes == {"baza 1C": ["Copie de test", "Baza activă"]}
    assert direct.status(company)["base"] == "Baza activă"


def test_base_outside_the_allowed_list_is_refused(admin, bases):
    answer = api_for(admin).post("/api/system/onec-base/", {"path": r"C:\alta", "password": PASSWORD}, format="json")
    assert answer.status_code == 400 and base.current() == COPY


def test_base_does_not_change_while_the_agent_works(admin, bases, company):
    SyncJob.objects.create(company=company, action="sync")
    answer = api_for(admin).post("/api/system/onec-base/", {"path": LIVE, "password": PASSWORD}, format="json")
    assert answer.status_code == 400 and "în lucru" in answer.data["detail"]
    assert base.current() == COPY


def test_only_admin_reaches_the_base(db, bases):
    assert api_for(user_with_role("ana", "operator")).get("/api/system/onec-base/").status_code == 403


# Jurnalul unic


def test_journal_mixes_all_sources_newest_first(admin, company, warehouse):
    api = api_for(admin)
    login("sef", "gresita")
    api.post("/api/users/", {"username": "nou", "role": "operator", "password": PASSWORD}, format="json")
    session = counting.start(company, warehouse, "Inventar")
    counting.record(session, admin, "Inventariere pornită")
    SyncJob.objects.create(company=company, action="sync", state=SyncJob.ERROR, message="1C nu a pornit.", finished_at=timezone.now())
    SyncJob.objects.create(company=company, action="check", state=SyncJob.DONE, finished_at=timezone.now())
    data = api.get("/api/audit/journal/").data
    kinds = {row["kind"] for row in data["rows"]}
    assert {"change", "login", "count", "onec"} <= kinds
    assert [row["time"] for row in data["rows"]] == sorted((row["time"] for row in data["rows"]), reverse=True)
    onec = [row for row in data["rows"] if row["kind"] == "onec"]
    assert len(onec) == 1 and onec[0]["ok"] is False and "1C nu a pornit." in onec[0]["text"]
    assert {"code": "count", "title": "Inventariere"} in data["sources"]


def test_journal_filters_by_source_user_and_text(admin, company, warehouse):
    ana = user_with_role("ana", "operator")
    session = counting.start(company, warehouse, "Inventar")
    counting.record(session, ana, "Serie scanată: SN1")
    counting.record(session, admin, "Produs finalizat")
    assert [row["text"] for row in journal.entries(kind="count", user="ana")] == ["Serie scanată: SN1"]
    assert [row["text"] for row in journal.entries(q="finalizat")] == ["Produs finalizat"]
    tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
    assert journal.entries(date_from=tomorrow) == []


def test_journal_rows_point_to_their_document(admin, make_doc, vendor, product):
    from documents.services import post_document

    doc = post_document(make_doc("receipt", vendor, D1, [(product, 1, 10)]), admin)
    rows = journal.entries(kind="document")
    assert rows[0]["open"] == {"doc": doc.pk, "doc_type": "receipt"}
    assert "_doc" not in rows[0]
    assert all(row["open"] is None for row in journal.entries(kind="login"))


def test_journal_is_only_for_admin(db):
    assert api_for(user_with_role("ana", "operator")).get("/api/audit/journal/").status_code == 403


def test_price_list_changes_are_journaled(admin):
    from accounts import context
    from catalog.models import PriceList

    context.set_actor(admin, "10.0.0.5", "Birou")
    try:
        grid = PriceList.objects.create(name="Dealer")
        grid.name = "Dealer mare"
        grid.save()
    finally:
        context.clear()
    entry = ChangeEntry.objects.filter(model="Listă de prețuri").first()
    assert (entry.action, entry.device, entry.user) == ("update", "Birou", admin)
    assert entry.changes == {"denumire": ["Dealer", "Dealer mare"]}


# Starea sistemului si sarcinile automate


def state_of(code):
    return next(row for row in health.checks() if row["code"] == code)


def test_agent_is_reported_silent_without_a_heartbeat(db, settings):
    settings.ONEC_BASE_PATH = COPY
    assert state_of("onec")["state"] == "bad"
    tasks.beat()
    assert state_of("onec")["state"] == "ok" and COPY in state_of("onec")["text"]
    SecuritySetting.put(tasks.HEARTBEAT, (timezone.now() - timedelta(minutes=10)).isoformat())
    assert state_of("onec")["state"] == "bad"


def test_failed_job_is_a_warning(db, settings, company):
    settings.ONEC_BASE_PATH = COPY
    tasks.beat()
    SyncJob.objects.create(company=company, action="send", state=SyncJob.ERROR, message="Cod ocupat.", finished_at=timezone.now())
    assert state_of("onec")["state"] == "warn" and "Cod ocupat." in state_of("onec")["text"]


def test_unused_connections_are_off_not_alerts(db, settings):
    settings.MAIB_CLIENT_ID = settings.EFACTURA_URL = settings.ONEC_BASE_PATH = settings.ERP_CERT_FILE = ""
    assert {state_of(code)["state"] for code in ("maib", "efactura", "onec", "certificate")} == {"off"}
    assert not [row for row in health.alerts() if row["code"] in ("maib", "efactura", "onec", "certificate")]


def test_many_wrong_passwords_raise_an_alert(db):
    for _ in range(health.MANY_FAILED_LOGINS):
        LoginEvent.objects.create(username="x", ok=False, reason="parolă greșită")
    assert state_of("logins")["state"] == "warn"


def test_missing_backup_is_an_alert(db, settings):
    settings.ERP_BACKUP_STATUS = ""
    assert state_of("backup")["state"] == "bad"
    assert any(row["code"] == "backup" for row in health.alerts())


def test_expiring_certificate_is_an_alert(db, settings, tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "DM")])
    now = timezone.now()
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=10))
            .sign(key, hashes.SHA256()))
    path = tmp_path / "cert.crt"
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    settings.ERP_CERT_FILE = str(path)
    assert state_of("certificate")["state"] == "warn"
    path.write_bytes(b"nu e certificat")
    assert state_of("certificate")["state"] == "warn" and "citit" in state_of("certificate")["text"]


def test_task_result_is_remembered(db, monkeypatch):
    monkeypatch.setitem(tasks.TASKS, "bnm", ("Cursul oficial BNM", "din oră în oră", lambda: "2 zile noi"))
    assert tasks.run("bnm")["ok"] is True
    row = next(row for row in tasks.listing() if row["code"] == "bnm")
    assert (row["ok"], row["message"]) == (True, "2 zile noi") and row["time"]


def test_failed_task_is_noted_not_raised(db, settings, monkeypatch):
    def broken():
        raise BusinessError("Banca nu răspunde.")

    settings.MAIB_CLIENT_ID = settings.MAIB_CLIENT_SECRET = "x"
    monkeypatch.setitem(tasks.TASKS, "maib", ("Extrasele maib", "din oră în oră", broken))
    assert tasks.run("maib") == {"ok": False, "message": "Banca nu răspunde.", "time": tasks.last("maib")["time"]}
    assert state_of("maib")["state"] == "bad" and "Banca nu răspunde." in state_of("maib")["text"]


def test_health_screen_runs_a_task_now(admin, company, monkeypatch):
    monkeypatch.setitem(tasks.TASKS, "bnm", ("Cursul oficial BNM", "din oră în oră", lambda: "1 zile noi"))
    api = api_for(admin)
    answer = api.post("/api/system/health/", {"code": "bnm", "company": company.pk}, format="json")
    assert answer.status_code == 200 and answer.data["result"]["message"] == "1 zile noi"
    assert {"checks", "tasks", "alerts"} <= set(answer.data)
    row = next(row for row in api.get("/api/audit/journal/?kind=change").data["rows"] if row["object"].startswith("Starea sistemului"))
    assert (row["object"], row["text"], row["changes"]) == ("Starea sistemului: Cursul oficial BNM", "A verificat", {"rezultat": ["", "1 zile noi"]})
    assert isinstance(api.get("/api/system/alerts/").data, list)
    assert api_for(user_with_role("ana", "operator")).get("/api/system/health/").status_code == 403


def test_check_now_asks_the_agent(admin, company, settings):
    settings.ONEC_BASE_PATH = COPY
    result = tasks.run("onec_check")
    assert result["ok"] and SyncJob.objects.filter(company=company, action="check", state=SyncJob.QUEUED).exists()


# Perioada inchisa


def test_admin_closes_a_period(admin, company, make_doc, vendor, product):
    api = api_for(admin)
    url = f"/api/system/period/?company={company.pk}"
    assert api.get(url).data == {"locked_until": None}
    assert api.patch(url, {"locked_until": D1.isoformat()}, format="json").data["locked_until"] == D1
    doc = make_doc("receipt", vendor, D1, [(product, 1, 10)])
    answer = api.post(f"/api/documents/{doc.pk}/post/")
    assert answer.status_code == 400 and "închisă" in answer.data["detail"]
    assert ChangeEntry.objects.filter(model="Firmă").latest("id").changes["perioadă închisă până la"] == ["", D1.isoformat()]
    assert api.patch(url, {"locked_until": ""}, format="json").data == {"locked_until": None}


def test_period_cannot_close_in_the_future(admin, company):
    tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
    answer = api_for(admin).patch(f"/api/system/period/?company={company.pk}", {"locked_until": tomorrow}, format="json")
    assert answer.status_code == 400


# Drepturi pe roluri


def test_rights_table_shows_what_each_role_can_do(admin):
    data = api_for(admin).get("/api/roles/rights/").data
    assert [role["code"] for role in data["roles"]] == ["admin", "operator", "storekeeper"]
    rows = {row["title"]: row["values"] for group in data["groups"] for row in group["rows"]}
    assert rows["Administrare: utilizatori, setări, jurnale"] == {"admin": "lucrează", "operator": "—", "storekeeper": "—"}
    assert rows["Produse noi și redactarea lor de pe scaner"]["storekeeper"] == "fără prețuri și TVA"
    assert rows["Documente cu altă dată decât azi"] == {"admin": "da", "operator": "nu", "storekeeper": "—"}
    assert [role["editable"] for role in data["roles"]] == [False, True, True]
    kinds = {row["title"]: row["kind"] for group in data["groups"] for row in group["rows"]}
    assert kinds["Administrare: utilizatori, setări, jurnale"] == "rule" and kinds["Agenți și contracte"] == "area"


def test_admin_gives_and_takes_rights(admin):
    ana = user_with_role("ana", "operator")
    api, hers = api_for(admin), api_for(ana)
    assert hers.get("/api/audit/journal/").status_code == 403 and hers.get("/api/bank/journal/accounts/").status_code == 403
    body = {"role": "operator", "kind": "area", "key": "treasury", "on": True}
    rows = {row["title"]: row["values"] for group in api.patch("/api/roles/rights/", body, format="json").data["groups"] for row in group["rows"]}
    assert rows["Bani: casă, bancă și rapoarte financiare"]["operator"] == "lucrează"
    assert "treasury" in api_for(ana).get("/api/me/").data["areas"]
    assert ChangeEntry.objects.get(model="Drepturi pe roluri").changes == {"drept": ["nu", "da"]}
    # Luat inapoi, dreptul dispare; acelasi raspuns de doua ori nu mai scrie nimic in jurnal.
    api.patch("/api/roles/rights/", {**body, "on": False}, format="json")
    api.patch("/api/roles/rights/", {**body, "on": False}, format="json")
    assert "treasury" not in api_for(ana).get("/api/me/").data["areas"]
    assert ChangeEntry.objects.filter(model="Drepturi pe roluri").count() == 2


def test_document_and_scan_rights_can_change(admin):
    api = api_for(admin)
    api.patch("/api/roles/rights/", {"role": "operator", "kind": "document", "key": "invoice", "on": False}, format="json")
    api.patch("/api/roles/rights/", {"role": "storekeeper", "kind": "scan", "key": "scans", "on": False}, format="json")
    assert "invoice" not in api_for(user_with_role("ana", "operator")).get("/api/me/").data["documents"]
    assert api_for(user_with_role("dan", "storekeeper")).get("/api/me/").data["scans"] is False


def test_admin_rights_and_admin_area_cannot_be_given_away(admin):
    api = api_for(admin)
    assert api.patch("/api/roles/rights/", {"role": "admin", "kind": "area", "key": "products", "on": False}, format="json").status_code == 400
    assert api.patch("/api/roles/rights/", {"role": "operator", "kind": "area", "key": "admin", "on": True}, format="json").status_code == 400
    assert api.patch("/api/roles/rights/", {"role": "operator", "kind": "document", "key": "nu-exista", "on": True}, format="json").status_code == 400
    assert api_for(user_with_role("ana", "operator")).patch("/api/roles/rights/", {}, format="json").status_code == 403


def test_admin_adds_a_base_only_if_it_is_a_real_1c_folder(admin, bases, tmp_path):
    api = api_for(admin)
    empty, real = tmp_path / "gol", tmp_path / "arhiva"
    empty.mkdir()
    real.mkdir()
    (real / "1Cv7.MD").write_bytes(b"x")
    add = lambda path, password=PASSWORD: api.post(  # noqa: E731
        "/api/system/onec-base/", {"action": "add", "name": "Arhivă 2025", "path": str(path), "password": password}, format="json")
    assert "nu există" in add(tmp_path / "lipsa").data["detail"]
    assert "1Cv7.MD" in add(empty).data["detail"]
    assert add(real, "gresita").status_code == 400
    info = add(real).data
    assert [(row["name"], row["custom"]) for row in info["bases"]][-1] == ("Arhivă 2025", True)
    assert add(real).status_code == 400
    assert api.post("/api/system/onec-base/", {"path": str(real), "password": PASSWORD}, format="json").data["name"] == "Arhivă 2025"
    remove = lambda path: api.post("/api/system/onec-base/", {"action": "remove", "path": str(path), "password": PASSWORD}, format="json")  # noqa: E731
    assert "în lucru" in remove(real).data["detail"]
    assert remove(COPY).status_code == 400
    api.post("/api/system/onec-base/", {"path": COPY, "password": PASSWORD}, format="json")
    assert len(remove(real).data["bases"]) == 2


def test_server_certificate_row_follows_the_hourly_check(db, monkeypatch, settings):
    """Starea sistemului nu mai citeste doar autoritatea (valabila ani): certificatul aratat de server vine din sarcina https."""
    from core.exceptions import BusinessError

    settings.ERP_CERT_FILE = "C:/ERP/DM-certificat.crt"
    assert state_of("https")["state"] == "warn"  # nerulata inca
    monkeypatch.setitem(tasks.TASKS, "https", (*tasks.TASKS["https"][:2], lambda: "Certificat valabil până la 21.11 07:48"))
    tasks.run("https")
    assert state_of("https")["state"] == "ok" and "07:48" in state_of("https")["text"]

    def expired():
        raise BusinessError("Certificatul HTTPS al serverului a expirat.")

    monkeypatch.setitem(tasks.TASKS, "https", (*tasks.TASKS["https"][:2], expired))
    tasks.run("https")
    assert state_of("https")["state"] == "bad"


def test_status_page_carries_the_system_checks_for_the_admin(db):
    from core import service

    from .helpers import user_with_role

    assert "system" in service.status(user_with_role("sef", "admin"))
    assert "system" not in service.status(user_with_role("ion", "operator"))


def test_task_that_stopped_running_is_late(db, monkeypatch):
    from datetime import datetime
    from datetime import timezone as tz

    old = datetime(2026, 11, 17, 10, 0, tzinfo=tz.utc).isoformat()
    assert tasks.late("bnm", {"time": old}, now=datetime(2026, 11, 20, 10, 0, tzinfo=tz.utc))
    assert not tasks.late("bnm", {"time": old}, now=datetime(2026, 11, 17, 11, 0, tzinfo=tz.utc))
    assert not tasks.late("bnm", {"time": None})
