"""Certificatul HTTPS al serverului se descarca fara autentificare: e public si fara el telefonul nu poate deschide DM."""
import pytest
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_certificate_downloads_without_login(settings, tmp_path):
    file = tmp_path / "DM-certificat.crt"
    file.write_bytes(b"-----BEGIN CERTIFICATE-----\nabc\n-----END CERTIFICATE-----\n")
    settings.ERP_CERT_FILE = str(file)

    response = APIClient().get("/api/certificate/")

    assert response.status_code == 200
    assert response["Content-Type"] == "application/x-x509-ca-cert"
    assert "DM-certificat.crt" in response["Content-Disposition"]
    assert b"BEGIN CERTIFICATE" in b"".join(response.streaming_content)


def test_certificate_missing_says_so(settings, tmp_path):
    settings.ERP_CERT_FILE = str(tmp_path / "lipsa.crt")

    response = APIClient().get("/api/certificate/")

    assert response.status_code == 404
    assert "HTTPS" in response.data["detail"]


def test_client_setup_downloads_without_login(settings, tmp_path):
    file = tmp_path / "DM-Setup.exe"
    file.write_bytes(b"MZ instalator")
    settings.ERP_CLIENT_SETUP = str(file)

    response = APIClient().get("/api/client/setup/")

    assert response.status_code == 200
    assert response["Content-Type"] == "application/octet-stream"
    assert "DM-Setup.exe" in response["Content-Disposition"]
    assert b"".join(response.streaming_content) == b"MZ instalator"


def test_client_setup_missing_says_so(settings, tmp_path):
    settings.ERP_CLIENT_SETUP = str(tmp_path / "lipsa.exe")

    response = APIClient().get("/api/client/setup/")

    assert response.status_code == 404
    assert "publicare" in response.data["detail"]
