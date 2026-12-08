"""Cine face cererea curenta: il folosesc jurnalul de schimbari si traficul."""
import threading

_local = threading.local()
TRUSTED_PROXIES = {"127.0.0.1", "::1"}


def client_ip(request):
    """Adresa reala: din X-Forwarded-For doar cand cererea vine prin Caddy, de pe acelasi server."""
    remote = request.META.get("REMOTE_ADDR") or None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if remote in TRUSTED_PROXIES and forwarded:
        return forwarded.split(",")[-1].strip() or remote
    return remote


def user_agent(request):
    return (request.META.get("HTTP_USER_AGENT") or "")[:300]


def set_actor(user, ip, device=""):
    _local.user, _local.ip, _local.device = user, ip, device or ""


def actor():
    return getattr(_local, "user", None), getattr(_local, "ip", None)


def device():
    """Denumirea data de administrator aparatului de pe care vine cererea; goala daca nu are."""
    return getattr(_local, "device", "") or ""


def clear():
    _local.user = _local.ip = None
    _local.device = ""
