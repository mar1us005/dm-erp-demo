"""Antetele de securitate: politica de continut si HTTPS strict."""
import base64
import hashlib

import pytest
from django.test import Client, override_settings

from core.middleware import content_policy, inline_script_hashes

PAGE = """<html><head><title>DM</title></head><body><div id="root"></div>
<script>
  console.log("pornire");
</script>
<script type="module" crossorigin src="/static/assets/index-abc12345.js"></script>
</body></html>"""


def _hash(text):
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


def test_inline_script_is_allowed_only_by_its_exact_hash():
    hashes = inline_script_hashes(PAGE)
    assert hashes == [_hash('\n  console.log("pornire");\n')]


def test_policy_allows_only_own_scripts_and_no_framing():
    policy = content_policy(["'sha256-x'"])
    assert "script-src 'self' 'sha256-x'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "object-src 'none'" in policy
    assert "connect-src 'self'" in policy
    assert "unsafe-eval" not in policy
    # Tiparirile din fereastra si previzualizarile au stiluri in pagina; scripturile din pagina raman oprite.
    assert "style-src 'self' 'unsafe-inline'" in policy
    assert "img-src 'self' data: blob:" in policy


@pytest.mark.django_db
def test_every_response_carries_the_policy():
    response = Client().get("/api/me/")
    assert "Content-Security-Policy" in response
    assert "frame-ancestors 'none'" in response["Content-Security-Policy"]


@pytest.mark.django_db
@override_settings(SECURE_HSTS_SECONDS=31536000, SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"))
def test_https_responses_are_strict():
    response = Client().get("/api/me/", HTTP_X_FORWARDED_PROTO="https")
    assert response["Strict-Transport-Security"].startswith("max-age=31536000")
