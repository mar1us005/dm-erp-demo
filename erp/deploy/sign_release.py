"""Semnarea pachetelor DM. Cheia privata sta doar pe calculatorul care publica, in afara proiectului.

  python sign_release.py keygen        o singura data: creeaza cheia si scrie cheia publica in backend/config
  python sign_release.py sign PACHET   scrie PACHET.sig langa pachet
"""
import base64
import os
import subprocess
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

KEY = Path(os.environ.get("DM_SIGNING_KEY", Path.home() / ".dm" / "release-signing.key"))
PUBLIC = Path(__file__).resolve().parent.parent / "backend" / "config" / "release_key.pub"


def keygen():
    if KEY.exists():
        sys.exit(f"Cheia exista deja: {KEY}. Nu o suprascriu.")
    KEY.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    private = Ed25519PrivateKey.generate()
    descriptor = os.open(KEY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as out:
        out.write(private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    if sys.platform == "win32":
        # Doar contul care publica poate citi cheia.
        user = os.environ.get("USERNAME", "")
        subprocess.run(["icacls", str(KEY), "/inheritance:r", "/grant:r", f"{user}:(R,W)"], check=True, capture_output=True)
    raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    PUBLIC.write_text(base64.b64encode(raw).decode() + "\n", encoding="ascii")
    print(f"Cheia privata: {KEY}\nCheia publica: {PUBLIC}")


def sign(package):
    if not KEY.exists():
        sys.exit(f"Lipseste cheia de semnare {KEY}. Ruleaza intai: python sign_release.py keygen")
    private = serialization.load_pem_private_key(KEY.read_bytes(), password=None)
    signature = base64.b64encode(private.sign(Path(package).read_bytes())).decode()
    Path(f"{package}.sig").write_text(signature + "\n", encoding="ascii")
    print(f"Semnat: {package}.sig")


if __name__ == "__main__":
    if sys.argv[1:2] == ["keygen"]:
        keygen()
    elif sys.argv[1:2] == ["sign"] and len(sys.argv) == 3:
        sign(sys.argv[2])
    else:
        sys.exit(__doc__)
