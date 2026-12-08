"""Publicarea de pe PC: pachetul semnat ajunge pe server cu o cheie de publicare, fara RDP si fara cont de utilizator."""
import base64
import hashlib

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from rest_framework.test import APIClient

from accounts.models import ChangeEntry
from core import deploy

KEY = "cheie-de-publicare-de-proba-0123456789abcdef"
URL = "/api/system/deploy/"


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


@pytest.fixture
def key_on(db):
    deploy.set_key_hash(hashlib.sha256(KEY.encode()).hexdigest())


def push(key, content, signature, name="erp-20261109-120000.zip"):
    api = APIClient()
    if key is not None:
        api.credentials(HTTP_X_DEPLOY_KEY=key)
    return api.post(URL, {
        "package": SimpleUploadedFile(name, content), "signature": SimpleUploadedFile(f"{name}.sig", signature),
    }, format="multipart")


def test_package_with_the_key_is_queued_and_written_in_the_journal(signing, key_on, tmp_path):
    content = b"pachet"
    response = push(KEY, content, base64.b64encode(signing.sign(content)))
    assert response.status_code == 202, response.data
    assert (tmp_path / "incoming" / "erp-20261109-120000.zip").read_bytes() == content
    assert ChangeEntry.objects.filter(action="update").exists()


def test_state_can_be_followed_with_the_key(signing, key_on):
    content = b"pachet"
    push(KEY, content, base64.b64encode(signing.sign(content)))
    api = APIClient()
    api.credentials(HTTP_X_DEPLOY_KEY=KEY)
    response = api.get(URL)
    assert response.status_code == 200
    assert response.data["state"] == "queued" and response.data["current"] == "erp-20261101-000000"


def test_wrong_or_missing_key_is_refused(signing, key_on, tmp_path):
    content = b"pachet"
    signature = base64.b64encode(signing.sign(content))
    assert push("alta-cheie", content, signature).status_code == 403
    assert push(None, content, signature).status_code == 403
    assert APIClient().get(URL).status_code == 403
    assert not (tmp_path / "incoming").exists()


def test_without_a_key_on_the_server_publishing_is_off(signing, db):
    content = b"pachet"
    response = push(KEY, content, base64.b64encode(signing.sign(content)))
    assert response.status_code == 403 and "nu este pornită" in response.data["detail"]


def test_the_key_does_not_replace_the_signature(signing, key_on, tmp_path):
    response = push(KEY, b"modificat", base64.b64encode(signing.sign(b"original")))
    assert response.status_code == 400 and "Semnătura" in response.data["detail"]
    assert not list((tmp_path / "incoming").iterdir())


def test_server_command_stores_only_the_hash_and_can_turn_it_off(db):
    digest = hashlib.sha256(KEY.encode()).hexdigest()
    call_command("deploy_key", "--hash", digest)
    assert deploy.key_is_valid(KEY)
    assert KEY not in str(deploy.stored_hash())
    call_command("deploy_key", "--off")
    assert not deploy.key_is_valid(KEY)


def test_server_command_refuses_something_that_is_not_a_hash(db):
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("deploy_key", "--hash", "parola-in-clar")
