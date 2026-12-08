"""Sesiuni pe dispozitiv: o cheie aleatoare in browser, doar amprenta ei in baza de date."""
import hashlib
import re
import secrets
from datetime import timedelta

from django.utils import timezone
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication, get_authorization_header

from . import context, policy
from .models import AccountSecurity, DeviceName, DeviceSession, SecuritySetting

KEYWORD = b"token"
DEVICE_CODE = re.compile(r"^[0-9A-Za-z-]{8,64}$")
TOUCH_EVERY = timedelta(seconds=60)
# Cu verificarea in doi pasi ceruta si neconfigurata, contul poate doar sa si-o configureze.
SETUP_PATHS = ("/api/me/", "/api/me/2fa/", "/api/me/password/", "/api/logout/")
# Cu ecranul blocat merg doar deblocarea, iesirea si aflarea starii.
LOCK_PATHS = ("/api/me/", "/api/me/lock/", "/api/me/unlock/", "/api/logout/")


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def idle_limit():
    return timedelta(hours=policy.value("idle_hours"))


def max_age():
    return timedelta(days=policy.value("max_days"))


def device_code(value):
    """Codul pe care browserul il tine minte pe aparat: doar litere, cifre si liniute."""
    text = str(value or "")
    return text if DEVICE_CODE.match(text) else ""


def open_session(user, request, device=""):
    key = secrets.token_urlsafe(32)
    device = device_code(device)
    named = DeviceName.objects.filter(device=device).first() if device else None
    DeviceSession.objects.create(
        user=user, key_hash=digest(key), last_seen=timezone.now(),
        ip=context.client_ip(request), user_agent=context.user_agent(request),
        device=device, name=named.name if named else "",
    )
    return key


def name_device(session, name):
    """Denumirea ramane a aparatului: o primesc si sesiunile lui viitoare."""
    name = str(name or "").strip()[:60]
    if session.device:
        if name:
            DeviceName.objects.update_or_create(device=session.device, defaults={"name": name})
        else:
            DeviceName.objects.filter(device=session.device).delete()
        DeviceSession.objects.filter(device=session.device).update(name=name)
    else:
        DeviceSession.objects.filter(pk=session.pk).update(name=name)
    session.name = name
    return session


def close_sessions(user, keep=None):
    sessions = DeviceSession.objects.filter(user=user)
    if keep is not None:
        sessions = sessions.exclude(pk=keep.pk)
    return sessions.delete()[0]


def must_set_up_two_factor(user):
    from api.access import role_code

    if not SecuritySetting.get("require_2fa_admins", False) or role_code(user) != "admin":
        return False
    return not AccountSecurity.objects.filter(user=user, totp_enabled=True).exists()


class DeviceSessionAuthentication(BaseAuthentication):
    keyword = "Token"

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if not parts or parts[0].lower() != KEYWORD:
            return None
        if len(parts) != 2:
            raise exceptions.AuthenticationFailed("Cheie de acces invalidă.")
        session = DeviceSession.objects.select_related("user").filter(key_hash=digest(parts[1].decode(errors="ignore"))).first()
        now = timezone.now()
        if session is None or not session.user.is_active:
            raise exceptions.AuthenticationFailed("Sesiunea s-a încheiat. Intră din nou.")
        if session.last_seen < now - idle_limit() or session.created_at < now - max_age():
            session.delete()
            raise exceptions.AuthenticationFailed("Sesiunea a expirat. Intră din nou.")
        if now - session.last_seen > TOUCH_EVERY:
            DeviceSession.objects.filter(pk=session.pk).update(last_seen=now, ip=context.client_ip(request))
        context.set_actor(session.user, context.client_ip(request), session.name)
        if session.locked and request.path not in LOCK_PATHS:
            raise exceptions.PermissionDenied("Ecranul este blocat. Scrie parola ca să continui.")
        if request.path not in SETUP_PATHS and must_set_up_two_factor(session.user):
            raise exceptions.PermissionDenied("Configurează verificarea în doi pași înainte să continui.")
        return session.user, session

    def authenticate_header(self, request):
        return self.keyword
