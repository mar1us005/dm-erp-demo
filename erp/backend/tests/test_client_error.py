import logging

import pytest

from .helpers import api_for, user_with_role

pytestmark = pytest.mark.django_db


def test_interface_error_reaches_server_log(caplog):
    api = api_for(user_with_role("ana", "seller"))
    with caplog.at_level(logging.WARNING, logger="dm.client"):
        response = api.post("/api/client-error/", {"message": "x is undefined", "where": "Produse", "stack": "at Directory"}, format="json")
    assert response.status_code == 204
    assert "x is undefined" in caplog.text and "ana" in caplog.text


def test_anonymous_cannot_write_to_log(client):
    from rest_framework.test import APIClient

    assert APIClient().post("/api/client-error/", {"message": "x"}, format="json").status_code == 401


def test_newlines_cannot_forge_log_lines(caplog):
    api = api_for(user_with_role("ana", "seller"))
    with caplog.at_level(logging.WARNING, logger="dm.client"):
        api.post("/api/client-error/", {"message": "rau\n2026-11-09 INFO Fals"}, format="json")
    assert "\n2026-11-09 INFO Fals" not in caplog.text


def test_unicode_line_separators_are_escaped(caplog):
    api = api_for(user_with_role("ana", "seller"))
    with caplog.at_level(logging.WARNING, logger="dm.client"):
        api.post("/api/client-error/", {"message": "a b\x85c d"}, format="json")
    record = caplog.records[-1].getMessage()
    assert len(record.splitlines()) == 1
