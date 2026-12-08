"""Intrarea in cont: parola, blocarea temporara, codul din telefon, istoricul."""
from datetime import timedelta

from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.core.cache import cache
from django.utils import timezone

from core.exceptions import BusinessError

from . import context, policy, totp
from .models import AccountSecurity, DeviceName, LoginEvent
from .sessions import device_code, open_session

WRONG = "Utilizator sau parolă greșită."


def security_of(user):
    return AccountSecurity.objects.get_or_create(user=user)[0]


def _event(request, username, user, ok, reason):
    code = device_code(request.data.get("device")) if hasattr(request, "data") else ""
    named = DeviceName.objects.filter(device=code).first() if code else None
    LoginEvent.objects.create(
        username=username[:150], user=user, ok=ok, reason=reason,
        ip=context.client_ip(request), user_agent=context.user_agent(request), device=named.name if named else "",
    )


def claim_step(security, step):
    """Un cod se foloseste o singura data, chiar si la doua cereri simultane."""
    return AccountSecurity.objects.filter(pk=security.pk, totp_last_step__lt=step).update(totp_last_step=step) == 1


def _unknown_key(username):
    return f"dm-unknown-login:{username.lower()}"


def _locked_until(username, security):
    """Un nume inexistent se blocheaza la fel ca unul real, ca blocarea sa nu arate ce conturi exista."""
    if security is not None:
        return security.locked_until
    return (cache.get(_unknown_key(username)) or {}).get("until")


def _failed(request, username, user, security, reason):
    if security is None:
        state = cache.get(_unknown_key(username)) or {"count": 0, "until": None}
        state["count"] += 1
        if state["count"] >= policy.value("lock_after"):
            state = {"count": 0, "until": timezone.now() + timedelta(minutes=policy.value("lock_minutes"))}
        cache.set(_unknown_key(username), state, policy.value("lock_minutes") * 60 * 4)
    if security is not None:
        security.failed_logins += 1
        if security.failed_logins >= policy.value("lock_after"):
            security.failed_logins = 0
            security.locked_until = timezone.now() + timedelta(minutes=policy.value("lock_minutes"))
            reason = f"{reason}; cont blocat {policy.value("lock_minutes")} min"
        security.save(update_fields=["failed_logins", "locked_until"])
    _event(request, username, user, False, reason)


def log_in(request, username, password, code=None, device=""):
    """Intoarce {"token"} sau {"need_code": True}. Mesajul de eroare nu spune daca exista contul."""
    username = (username or "").strip()
    user = User.objects.filter(username=username).first()
    security = security_of(user) if user else None
    locked = _locked_until(username, security)
    if locked and locked > timezone.now():
        _event(request, username, user, False, "cont blocat temporar")
        until = timezone.localtime(locked)
        raise BusinessError(f"Prea multe încercări greșite. Contul este blocat până la {until:%H:%M}.")
    if authenticate(request, username=username, password=password or "") is None:
        _failed(request, username, user, security, "parolă greșită" if user else "utilizator necunoscut")
        raise BusinessError(WRONG)
    if security.totp_enabled:
        if not code:
            return {"need_code": True}
        step = totp.verify(security.totp_secret, code, security.totp_last_step)
        if step is None or not claim_step(security, step):
            _failed(request, username, user, security, "cod greșit")
            raise BusinessError("Codul din aplicația de pe telefon nu este corect.")
    security.failed_logins = 0
    security.locked_until = None
    security.save(update_fields=["failed_logins", "locked_until"])
    user.last_login = timezone.now()
    user.save(update_fields=["last_login"])
    _event(request, username, user, True, "cu cod din telefon" if security.totp_enabled else "")
    return {"token": open_session(user, request, device)}
