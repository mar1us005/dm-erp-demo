r"""Cheia de publicare: PC-ul trimite pachetul semnat direct pe server, fara RDP.

Pe server se pastreaza doar amprenta SHA-256 a cheii; cheia sta pe PC, in %USERPROFILE%\.dm\deploy.key.
Cheia doar lasa pachetul sa intre: instalarea cere in continuare semnatura buna si o versiune mai noua.
"""
import hashlib
import re
import secrets

from accounts.models import SecuritySetting

SETTING = "deploy_key_hash"
HEX = re.compile(r"^[0-9a-f]{64}$")


def stored_hash():
    return SecuritySetting.get(SETTING) or ""


def set_key_hash(value):
    """Amprenta noua sau "" ca sa opreasca publicarea de pe PC."""
    value = (value or "").strip().lower()
    if value and not HEX.match(value):
        raise ValueError("Amprenta trebuie sa aiba 64 de caractere hexazecimale (SHA-256 al cheii).")
    SecuritySetting.put(SETTING, value)


def enabled():
    return bool(stored_hash())


def key_is_valid(key):
    expected = stored_hash()
    if not expected or not key:
        return False
    return secrets.compare_digest(hashlib.sha256(str(key).encode()).hexdigest(), expected)
