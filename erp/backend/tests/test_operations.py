"""Comenzi si rapoarte pentru exploatarea serverului."""
import json

import pytest
from django.core.management import call_command

from catalog.models import Product

from .helpers import api_for, user_with_role


def test_db_counts_writes_rows_per_table(db, tmp_path, product):
    target = tmp_path / "randuri.json"
    call_command("db_counts", "--output", str(target))
    counts = json.loads(target.read_text(encoding="utf-8"))
    assert counts["catalog.product"] == Product.objects.count()
    assert "contenttypes.contenttype" not in counts


@pytest.fixture
def status_file(tmp_path, settings):
    settings.ERP_BACKUP_STATUS = str(tmp_path / "backup-status.json")
    return tmp_path / "backup-status.json"


def admin_api():
    return api_for(user_with_role("sef", "admin"))


def test_backup_status_is_only_for_administrator(db, status_file):
    assert api_for(user_with_role("ana", "accountant")).get("/api/backup-status/").status_code == 403


def test_backup_status_reads_the_last_result(db, status_file):
    status_file.write_text('﻿{"time": "2020-01-01T02:00:01", "ok": true, "file": "x.dump", "size": 1000}', encoding="utf-8")
    data = admin_api().get("/api/backup-status/").data
    assert data["ok"] is True and data["file"] == "x.dump"
    assert data["stale"] is True


def test_recent_backup_is_not_stale(db, status_file):
    from django.utils import timezone

    now = timezone.localtime().replace(tzinfo=None).isoformat(timespec="seconds")
    status_file.write_text(json.dumps({"time": now, "ok": True}), encoding="utf-8")
    assert admin_api().get("/api/backup-status/").data["stale"] is False


def test_missing_backup_is_reported_not_hidden(db, status_file):
    data = admin_api().get("/api/backup-status/").data
    assert data["ok"] is False
    assert data["message"]


def test_broken_status_file_is_reported(db, status_file):
    status_file.write_text("nu e json", encoding="utf-8")
    assert admin_api().get("/api/backup-status/").data["ok"] is False
