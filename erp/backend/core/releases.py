"""Semnatura pachetelor de actualizare (Ed25519). Serverul are doar cheia publica."""
import base64
from pathlib import Path

from django.conf import settings

PUBLIC_KEY_FILE = Path(__file__).resolve().parent.parent / "config" / "release_key.pub"


def public_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    text = settings.ERP_RELEASE_PUBLIC_KEY or (PUBLIC_KEY_FILE.read_text(encoding="ascii") if PUBLIC_KEY_FILE.is_file() else "")
    if not text.strip():
        return None
    return Ed25519PublicKey.from_public_bytes(base64.b64decode(text.strip()))


def signature_is_valid(path, signature_text):
    from cryptography.exceptions import InvalidSignature

    key = public_key()
    if key is None or not signature_text:
        return False
    try:
        key.verify(base64.b64decode(signature_text.strip()), Path(path).read_bytes())
    except (InvalidSignature, ValueError):
        return False
    return True
