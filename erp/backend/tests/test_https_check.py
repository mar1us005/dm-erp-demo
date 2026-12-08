"""Verificarea din ora in ora a certificatului HTTPS al serverului: Caddy face certificate de 12 ore si le reinnoieste
singur; daca nu poate (cum s-a intamplat pe 20.11.2026), administratorul afla inainte de expirare."""
from datetime import datetime, timedelta, timezone

import pytest

from core import certcheck, tasks
from core.exceptions import BusinessError
from core.notices import for_user

from .helpers import user_with_role

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)


def test_fresh_certificate_is_fine():
    assert "încă 10 ore" in certcheck.evaluate(NOW + timedelta(hours=10), NOW)


def test_certificate_not_renewed_in_time_warns():
    with pytest.raises(BusinessError, match="nu a fost reînnoit"):
        certcheck.evaluate(NOW + timedelta(minutes=90), NOW)


def test_expired_certificate_is_an_error():
    with pytest.raises(BusinessError, match="a expirat"):
        certcheck.evaluate(NOW - timedelta(minutes=5), NOW)


def test_address_comes_from_the_https_origin(settings):
    settings.CSRF_TRUSTED_ORIGINS = ["https://192.168.154.10"]
    assert certcheck.address() == ("192.168.154.10", 443)
    settings.CSRF_TRUSTED_ORIGINS = ["https://dm.local:8443"]
    assert certcheck.address() == ("dm.local", 8443)
    settings.CSRF_TRUSTED_ORIGINS = []
    assert certcheck.address() is None


def test_without_https_there_is_nothing_to_check(settings):
    settings.CSRF_TRUSTED_ORIGINS = []
    assert "nu este pornit" in certcheck.check()


def test_unreachable_server_is_an_error(settings, monkeypatch):
    settings.CSRF_TRUSTED_ORIGINS = ["https://192.168.154.10"]

    def refuse(_host, _port):
        raise OSError("tlsv1 alert internal error")

    monkeypatch.setattr(certcheck, "peer_expiry", refuse)
    with pytest.raises(BusinessError, match="nu răspunde"):
        certcheck.check()


def test_task_is_listed_and_runs_hourly():
    assert tasks.TASKS["https"][1] == "din oră în oră"


def test_failed_check_rings_the_bell_for_the_admin(db, monkeypatch):
    def broken():
        raise BusinessError("Certificatul HTTPS al serverului a expirat.")

    monkeypatch.setitem(tasks.TASKS, "https", (*tasks.TASKS["https"][:2], broken))
    tasks.run("https")
    admin = user_with_role("sef", "admin")
    seller = user_with_role("vanzator", "operator")
    assert any(item["kind"] == "https" for item in for_user(admin))
    assert not any(item["kind"] == "https" for item in for_user(seller))


def test_good_check_is_silent(db, monkeypatch):
    monkeypatch.setitem(tasks.TASKS, "https", (*tasks.TASKS["https"][:2], lambda: "Certificat valabil"))
    tasks.run("https")
    assert not any(item["kind"] == "https" for item in for_user(user_with_role("sef", "admin")))
