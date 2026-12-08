from django.contrib.auth import password_validation
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts import policy, totp
from accounts.audit import record
from accounts.models import AccountSecurity, ChangeEntry, DeviceSession, SecuritySetting
from accounts.services import log_in, security_of
from accounts.sessions import close_sessions, must_set_up_two_factor
from core.exceptions import BusinessError
from core.models import AuditEntry

from ..access import ASSIGNABLE, ROLES, access_of, assign_role, needs, role_code


class UsernameRateThrottle(ScopedRateThrottle):
    """Limita pe nume de utilizator: nu depinde de adresa, deci nu se ocoleste cu X-Forwarded-For."""

    scope_attr = "throttle_user_scope"

    def get_cache_key(self, request, view):
        username = str(request.data.get("username", "")).strip().lower()
        return self.cache_format % {"scope": self.scope, "ident": username} if username else None


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle, UsernameRateThrottle]
    throttle_scope = "login"
    throttle_user_scope = "login-user"

    def post(self, request):
        data = request.data
        return Response(log_in(request, data.get("username"), data.get("password"), data.get("code"), data.get("device")))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout(request):
    if isinstance(request.auth, DeviceSession):
        request.auth.delete()
    return Response(status=204)


def _checked_password(password, user=None):
    try:
        password_validation.validate_password(password or "", user)
    except ValidationError as error:
        raise BusinessError(" ".join(error.messages)) from None
    return password


def _checked_role(code, current=None):
    """Se atribuie doar cele trei roluri; un cont vechi isi poate pastra rolul pe care il are deja."""
    if code not in ASSIGNABLE and not (code in ROLES and code == current):
        raise BusinessError("Alege un rol: administrator, operator sau depozitar.")
    return code


def _row(user, sessions=None, protected=None):
    security = getattr(user, "security", None) if hasattr(user, "security") else None
    return {
        "id": user.id,
        "username": user.username,
        "name": user.first_name,
        "role": role_code(user),
        "active": user.is_active,
        "last_login": user.last_login,
        "two_factor": bool(security and security.totp_enabled),
        "locked_until": security.locked_until if security else None,
        "sessions": (sessions or {}).get(user.id, 0),
    }


def _set_password(user, password, keep=None):
    """Parola noua inchide celelalte sesiuni ale contului."""
    user.set_password(_checked_password(password, user))
    user.save(update_fields=["password"])
    close_sessions(user, keep=keep)


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def me(request):
    """Datele contului curent. PATCH {name}: omul isi schimba singur numele afisat."""
    if request.method == "PATCH" and "name" in request.data:
        name = str(request.data.get("name") or "").strip()[:150]
        if name != request.user.first_name:
            record("update", "Utilizator", request.user.pk, request.user.username, {"nume": [request.user.first_name, name]})
            request.user.first_name = name
            request.user.save(update_fields=["first_name"])
    security = AccountSecurity.objects.filter(user=request.user).first()
    return Response({
        "username": request.user.username,
        "name": request.user.first_name,
        **access_of(request.user),
        "two_factor": bool(security and security.totp_enabled),
        "must_set_up_two_factor": must_set_up_two_factor(request.user),
        "session": request.auth.pk if isinstance(request.auth, DeviceSession) else None,
        "locked": bool(isinstance(request.auth, DeviceSession) and request.auth.locked),
        "device_name": request.auth.name if isinstance(request.auth, DeviceSession) else "",
        "lock_idle_minutes": policy.value("lock_idle_minutes"),
        "print_lang": SecuritySetting.get("print_lang", "ro"),
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_logins(request):
    """Ultimele intrari in contul meu, reusite sau nu, ca omul sa vada daca a incercat altcineva."""
    from django.db.models import Q

    from accounts.models import LoginEvent

    # Dupa cont, nu dupa nume: un nume refolosit nu arata intrarile celui care l-a avut inainte. Incercarile fara cont
    # (nume scris gresit ca litere mari sau mici) se arata doar de cand exista acest cont.
    user = request.user
    orphan = Q(user__isnull=True, username__iexact=user.username, created_at__gte=user.date_joined)
    rows = LoginEvent.objects.filter(Q(user=user) | orphan)[:20]
    return Response([
        {"id": r.pk, "time": r.created_at, "ok": r.ok, "reason": r.reason, "ip": r.ip, "user_agent": r.user_agent, "device": r.device}
        for r in rows
    ])


@api_view(["GET", "PUT"])
@permission_classes([IsAuthenticated])
def desk_settings(request):
    """Bara rapida, ferestrele de la pornire si documentele recente ale utilizatorului, tinute pe cont."""
    from accounts import desk

    if request.method == "PUT":
        return Response(desk.save(request.user, request.data))
    return Response(desk.load(request.user))


@api_view(["GET", "PUT"])
@permission_classes([IsAuthenticated])
def display_settings(request):
    """Setarile de afisare ale utilizatorului curent; fiecare om le alege pe ale lui."""
    from accounts.display import FIRM_DEFAULT, clean, firm_defaults
    from accounts.models import DisplayPreference

    item, _ = DisplayPreference.objects.get_or_create(user=request.user, defaults={"data": firm_defaults()})
    if request.method == "PUT":
        item.data = clean(request.data)
        item.save(update_fields=["data", "updated_at"])
        # Administratorul poate face din setarile lui punctul de pornire al conturilor noi. Coloanele proprii raman ale lui.
        if request.query_params.get("as_default") == "1" and role_code(request.user) == "admin":
            SecuritySetting.put(FIRM_DEFAULT, {**item.data, "columns": []})
            record("update", "Setări de afișare", "", "Implicite pentru conturile noi")
    return Response(clean(item.data))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def change_password(request):
    if not request.user.check_password(request.data.get("current") or ""):
        raise BusinessError("Parola actuală nu este corectă.")
    _set_password(request.user, request.data.get("new"), keep=request.auth if isinstance(request.auth, DeviceSession) else None)
    record("password", "Utilizator", request.user.pk, request.user.username, {"parolă": ["", "schimbată de titular"]})
    return Response({"ok": True})


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def two_factor(request):
    """Configurare: start (cheie noua si cod QR), confirm (primul cod), disable (parola si un cod)."""
    security = security_of(request.user)
    if request.method == "GET":
        return Response({"enabled": security.totp_enabled, "required": bool(SecuritySetting.get("require_2fa_admins", False))})
    step = request.data.get("step")
    if step == "start":
        if security.totp_enabled:
            raise BusinessError("Verificarea în doi pași este deja pornită.")
        security.totp_secret = totp.new_secret()
        security.save(update_fields=["totp_secret"])
        link = totp.uri(security.totp_secret, request.user.username)
        return Response({"secret": security.totp_secret, "uri": link, "qr": totp.qr_svg(link)})
    if step == "confirm":
        used = totp.verify(security.totp_secret, request.data.get("code"), security.totp_last_step)
        if used is None:
            raise BusinessError("Codul nu este corect. Verifică ora telefonului și încearcă din nou.")
        security.totp_enabled, security.totp_last_step = True, used
        security.save(update_fields=["totp_enabled", "totp_last_step"])
        close_sessions(request.user, keep=request.auth if isinstance(request.auth, DeviceSession) else None)
        record("2fa", "Utilizator", request.user.pk, request.user.username, {"verificare în doi pași": ["oprită", "pornită"]})
        return Response({"enabled": True})
    if step == "disable":
        if not request.user.check_password(request.data.get("password") or ""):
            raise BusinessError("Parola nu este corectă.")
        if totp.verify(security.totp_secret, request.data.get("code"), security.totp_last_step) is None:
            raise BusinessError("Codul din telefon nu este corect.")
        security.totp_enabled, security.totp_secret = False, ""
        security.save(update_fields=["totp_enabled", "totp_secret"])
        record("2fa", "Utilizator", request.user.pk, request.user.username, {"verificare în doi pași": ["pornită", "oprită"]})
        return Response({"enabled": False})
    raise BusinessError("Pas necunoscut.")


@api_view(["GET"])
@permission_classes([needs("admin", read="write")])
def roles(request):
    return Response([{"code": code, "title": ROLES[code].title} for code in ASSIGNABLE])


def _session_counts():
    from django.db.models import Count
    from django.utils import timezone

    from accounts.sessions import idle_limit

    # Doar sesiunile inca valabile, ca numarul sa fie acelasi cu lista din „Dispozitive”.
    live = DeviceSession.objects.filter(last_seen__gte=timezone.now() - idle_limit())
    return dict(live.values("user").annotate(n=Count("id")).values_list("user", "n"))


@api_view(["GET", "POST"])
@permission_classes([needs("admin", read="write")])
def users(request):
    if request.method == "GET":
        counts = _session_counts()
        return Response([_row(user, counts) for user in User.objects.select_related("security").order_by("username")])
    username = (request.data.get("username") or "").strip()
    if not username:
        raise BusinessError("Completează numele de utilizator.")
    if User.objects.filter(username__iexact=username).exists():
        raise BusinessError("Acest nume de utilizator există deja.")
    code = _checked_role(request.data.get("role"))
    candidate = User(username=username, first_name=(request.data.get("name") or "").strip())
    password = _checked_password(request.data.get("password"), candidate)
    with transaction.atomic():
        user = User.objects.create_user(username, password=password, first_name=candidate.first_name)
        assign_role(user, code)
        record("create", "Utilizator", user.pk, username, {"rol": ["", ROLES[code].title]})
    return Response(_row(user), status=201)


def _has_history(user):
    return ChangeEntry.objects.filter(user=user).exists() or AuditEntry.objects.filter(user=user).exists()


@api_view(["PATCH", "DELETE"])
@permission_classes([needs("admin", read="write")])
def user_detail(request, pk):
    user = get_object_or_404(User, pk=pk)
    if request.method == "DELETE":
        if user == request.user:
            raise BusinessError("Nu îți poți șterge propriul cont.")
        if _has_history(user):
            raise BusinessError("Contul are istoric de lucru și nu poate fi șters. Blochează-l: istoricul rămâne.")
        record("delete", "Utilizator", user.pk, user.username)
        user.delete()
        return Response(status=204)
    data = request.data
    code = _checked_role(data["role"], role_code(user)) if "role" in data else None
    if user == request.user and ((code and code != "admin") or data.get("active") is False):
        raise BusinessError("Nu îți poți scoate singur accesul de administrator.")
    changes = {}
    with transaction.atomic():
        if "username" in data and (data["username"] or "").strip() != user.username:
            username = (data["username"] or "").strip()
            if not username:
                raise BusinessError("Completează numele de utilizator.")
            if User.objects.filter(username__iexact=username).exclude(pk=user.pk).exists():
                raise BusinessError("Acest nume de utilizator există deja.")
            changes["utilizator"] = [user.username, username]
            user.username = username
        if "name" in data and (data["name"] or "").strip() != user.first_name:
            changes["nume"] = [user.first_name, (data["name"] or "").strip()]
            user.first_name = (data["name"] or "").strip()
        if "active" in data and bool(data["active"]) != user.is_active:
            changes["acces"] = ["activ" if user.is_active else "blocat", "activ" if data["active"] else "blocat"]
            user.is_active = bool(data["active"])
            if not user.is_active:
                close_sessions(user)
        user.save(update_fields=["username", "first_name", "is_active"])
        if code and code != role_code(user):
            changes["rol"] = [ROLES[role_code(user)].title if role_code(user) else "", ROLES[code].title]
            assign_role(user, code)
        if data.get("password"):
            _set_password(user, data["password"])
            changes["parolă"] = ["", "resetată de administrator"]
        security = security_of(user)
        if data.get("reset_2fa") and security.totp_enabled:
            security.totp_enabled, security.totp_secret = False, ""
            security.save(update_fields=["totp_enabled", "totp_secret"])
            close_sessions(user)
            changes["verificare în doi pași"] = ["pornită", "resetată de administrator"]
        if data.get("unlock") and security.locked_until:
            security.locked_until, security.failed_logins = None, 0
            security.save(update_fields=["locked_until", "failed_logins"])
            changes["blocare temporară"] = ["activă", "ridicată"]
        if changes:
            record("update", "Utilizator", user.pk, user.username, changes)
    user.refresh_from_db()
    return Response(_row(User.objects.select_related("security").get(pk=user.pk), _session_counts()))
