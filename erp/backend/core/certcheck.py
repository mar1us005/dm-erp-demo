"""Certificatul HTTPS al serverului, verificat din ora in ora. Caddy face certificate de 12 ore si le reinnoieste singur
cu cateva ore inainte de expirare. Daca nu poate (pe 20.11.2026 fisierele lui ramasesera fara drepturi), certificatul
ajunge aproape de expirare: atunci administratorul afla la clopotel, nu din telefonul care nu mai deschide DM."""
import socket
import ssl
from datetime import datetime, timezone
from urllib.parse import urlsplit

from django.conf import settings

from core.exceptions import BusinessError

# Caddy reinnoieste cand mai raman cam 4 ore; sub 2 ore inseamna ca reinnoirea nu merge.
WARN_HOURS = 2


def address():
    """(adresa, port) din originea HTTPS a DM (DJANGO_CSRF_ORIGINS); None daca HTTPS nu e pornit."""
    for origin in settings.CSRF_TRUSTED_ORIGINS:
        parts = urlsplit(origin)
        if parts.scheme == "https" and parts.hostname:
            return parts.hostname, parts.port or 443
    return None


def peer_expiry(host, port):
    """Data expirarii certificatului pe care il arata serverul acum. Nu verifica lantul: aici conteaza doar data."""
    from cryptography import x509

    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    with socket.create_connection((host, port), timeout=10) as raw, context.wrap_socket(raw, server_hostname=host) as tls:
        der = tls.getpeercert(binary_form=True)
    return x509.load_der_x509_certificate(der).not_valid_after_utc


def evaluate(not_after, now=None):
    now = now or datetime.now(timezone.utc)
    left = (not_after - now).total_seconds() / 3600
    local = not_after.astimezone().strftime("%d.%m %H:%M")
    if left <= 0:
        raise BusinessError(f"Certificatul HTTPS al serverului a expirat ({local}). Telefoanele și browserele nu mai deschid DM: "
                            "verifică sarcina ERP-HTTPS (Caddy) pe server.")
    if left < WARN_HOURS:
        raise BusinessError(f"Certificatul HTTPS expiră la {local} și nu a fost reînnoit la timp: Caddy (sarcina ERP-HTTPS) "
                            "nu își poate face certificat nou. Verifică-l pe server.")
    return f"Certificat valabil până la {local} (încă {int(left)} ore)"


def check():
    target = address()
    if target is None:
        return "HTTPS nu este pornit pe acest server"
    try:
        not_after = peer_expiry(*target)
    except (OSError, ValueError) as error:
        raise BusinessError(f"Serverul HTTPS nu răspunde ({error}). DM nu se deschide prin https://{target[0]}.") from error
    return evaluate(not_after)
