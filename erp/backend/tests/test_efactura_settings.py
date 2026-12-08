"""Accesul e-Factura se configureaza din aplicatie, doar de administrator."""
import io
import urllib.error

import pytest
from rest_framework.test import APIClient

from config.envfile import load_env
from efactura import client as client_module
from efactura.client import EFacturaClient, EFacturaError

from .helpers import session_key, user_with_role


def token_client(user):
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Token {session_key(user)}")
    return api


@pytest.fixture
def admin(db):
    return token_client(user_with_role("sef", "admin"))


@pytest.fixture
def operator(db):
    return token_client(user_with_role("operator", "accountant"))


@pytest.fixture
def env_file(tmp_path, monkeypatch, settings):
    path = tmp_path / ".env"
    path.write_text("SECRET_KEY=pastrat\nEFACTURA_URL=\nEFACTURA_USERNAME=vechi\nEFACTURA_PASSWORD=parola-veche\n", encoding="utf-8")
    monkeypatch.setenv("ERP_ENV_FILE", str(path))
    settings.EFACTURA_URL = ""
    settings.EFACTURA_USERNAME = "vechi"
    settings.EFACTURA_PASSWORD = "parola-veche"
    return path


def read_env(path, monkeypatch):
    for name in ("SECRET_KEY", "EFACTURA_URL", "EFACTURA_USERNAME", "EFACTURA_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    load_env(path)
    import os

    return os.environ


def test_operator_cannot_read_or_change_access(operator, env_file):
    assert operator.get("/api/efactura/settings/").status_code == 403
    assert operator.post("/api/efactura/settings/", {"username": "x", "password": "y"}, format="json").status_code == 403
    assert "vechi" in env_file.read_text(encoding="utf-8")


def test_operator_cannot_check_connection(operator, company):
    assert operator.post("/api/efactura/check/", {"company": company.id}, format="json").status_code == 403


def test_settings_never_show_the_password(admin, env_file):
    data = admin.get("/api/efactura/settings/").data
    assert data["username"] == "vechi"
    assert data["has_password"] is True
    assert "parola-veche" not in str(data)


def test_saving_keeps_other_settings_and_works_after_restart(admin, env_file, monkeypatch):
    response = admin.post("/api/efactura/settings/", {"username": "Nou", "password": "p@&Z#=7"}, format="json")
    assert response.status_code == 200
    assert "p@&Z#=7" not in str(response.data)
    env = read_env(env_file, monkeypatch)
    assert env["SECRET_KEY"] == "pastrat"
    assert env["EFACTURA_USERNAME"] == "Nou"
    assert env["EFACTURA_PASSWORD"] == "p@&Z#=7"
    assert env["EFACTURA_URL"] == client_module.SERVICE_URL


def test_saved_access_is_used_without_restart(admin, env_file, settings):
    admin.post("/api/efactura/settings/", {"username": "Nou", "password": "alta"}, format="json")
    assert (settings.EFACTURA_USERNAME, settings.EFACTURA_PASSWORD) == ("Nou", "alta")
    assert settings.EFACTURA_URL == client_module.SERVICE_URL


def test_empty_password_keeps_the_saved_one(admin, env_file, monkeypatch):
    admin.post("/api/efactura/settings/", {"username": "Nou", "password": ""}, format="json")
    assert read_env(env_file, monkeypatch)["EFACTURA_PASSWORD"] == "parola-veche"


def test_existing_service_address_is_kept(admin, env_file, settings, monkeypatch):
    settings.EFACTURA_URL = "https://test.example/Service.svc"
    admin.post("/api/efactura/settings/", {"username": "Nou", "password": ""}, format="json")
    assert read_env(env_file, monkeypatch)["EFACTURA_URL"] == "https://test.example/Service.svc"


@pytest.mark.parametrize("body", [{"username": "", "password": "x"}, {"username": "a\nSECRET_KEY=rau", "password": "x"}, {"username": "a", "password": "x\ny"}])
def test_bad_values_change_nothing(admin, env_file, body):
    before = env_file.read_text(encoding="utf-8")
    assert admin.post("/api/efactura/settings/", body, format="json").status_code == 400
    assert env_file.read_text(encoding="utf-8") == before


def test_saving_without_settings_file_gives_message(admin, monkeypatch, tmp_path):
    monkeypatch.setenv("ERP_ENV_FILE", str(tmp_path / "lipsa.env"))
    assert admin.post("/api/efactura/settings/", {"username": "a", "password": "b"}, format="json").status_code == 400


def test_check_reads_own_company_from_sfs(admin, company, settings, monkeypatch):
    settings.EFACTURA_URL, settings.EFACTURA_USERNAME, settings.EFACTURA_PASSWORD = "https://sfs.test/Service.svc", "u", "p"
    asked = []
    monkeypatch.setattr(EFacturaClient, "taxpayer", lambda self, code: asked.append(code) or {"name": "Firma Test"})
    assert admin.post("/api/efactura/check/", {"company": company.id}, format="json").data["name"] == "Firma Test"
    assert asked == [company.fiscal_code]


def test_check_needs_company_fiscal_code(admin, company, settings):
    settings.EFACTURA_URL, settings.EFACTURA_USERNAME, settings.EFACTURA_PASSWORD = "https://sfs.test/Service.svc", "u", "p"
    company.fiscal_code = ""
    company.save()
    assert admin.post("/api/efactura/check/", {"company": company.id}, format="json").status_code == 400


def test_blocked_connection_is_named_clearly(monkeypatch):
    def blocked(request, timeout):
        raise urllib.error.HTTPError("https://sfs.test", 403, "Forbidden", {}, io.BytesIO(b"error code: 1010\n"))

    monkeypatch.setattr(client_module.urllib.request, "urlopen", blocked)
    with pytest.raises(EFacturaError) as error:
        EFacturaClient("https://sfs.test/Service.svc", "u", "parola-secreta").taxpayer("1")
    assert "403" in str(error.value) and "1010" in str(error.value)
    assert "parola-secreta" not in str(error.value)


def test_html_error_page_is_named_by_its_code(monkeypatch):
    def failed(request, timeout):
        raise urllib.error.HTTPError("https://sfs.test", 500, "Error", {}, io.BytesIO(b"<!DOCTYPE html><html><title>500</title></html>"))

    monkeypatch.setattr(client_module.urllib.request, "urlopen", failed)
    with pytest.raises(EFacturaError) as error:
        EFacturaClient("https://sfs.test/Service.svc", "u", "p").taxpayer("1")
    assert "HTTP 500" in str(error.value)
    assert "html" not in str(error.value).lower()


def test_soap_fault_with_http_error_still_reaches_parser(monkeypatch):
    fault = b'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><s:Fault/></s:Body></s:Envelope>'

    def refused(request, timeout):
        raise urllib.error.HTTPError("https://sfs.test", 500, "Error", {}, io.BytesIO(fault))

    monkeypatch.setattr(client_module.urllib.request, "urlopen", refused)
    with pytest.raises(EFacturaError, match="utilizatorul API"):
        EFacturaClient("https://sfs.test/Service.svc", "u", "p").taxpayer("1")
