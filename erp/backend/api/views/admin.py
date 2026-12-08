"""Panoul de administrare: dispozitive conectate, jurnale, trafic, starea serverului."""
import json
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

import django
from django.conf import settings
from django.db import connection
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts import policy
from accounts.audit import record
from accounts.middleware import flush
from accounts.models import AccountSecurity, ChangeEntry, DeviceSession, LoginEvent, SecuritySetting, TrafficDay
from accounts.sessions import idle_limit, name_device
from core.exceptions import BusinessError

from ..access import needs

ADMIN = needs("admin", read="write")
LIMIT = 500


def _limit(request, default=200):
    value = request.query_params.get("limit", "")
    return min(int(value), LIMIT) if value.isdigit() else default


def _session_row(session, current=None):
    return {
        "id": session.pk,
        "user": session.user.username,
        "name": session.user.first_name,
        "created_at": session.created_at,
        "last_seen": session.last_seen,
        "ip": session.ip,
        "user_agent": session.user_agent,
        "device_name": session.name,
        "current": current is not None and session.pk == current.pk,
    }


def _live(sessions):
    return sessions.filter(last_seen__gte=timezone.now() - idle_limit()).select_related("user")


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_sessions(request):
    return Response([_session_row(s, request.auth) for s in _live(DeviceSession.objects.filter(user=request.user))])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def close_my_other_sessions(request):
    """Lasa conectat doar dispozitivul de pe care vine cererea."""
    from accounts.sessions import close_sessions

    closed = close_sessions(request.user, keep=request.auth if isinstance(request.auth, DeviceSession) else None)
    if closed:
        record("logout", "Utilizator", request.user.pk, request.user.username, {"alte dispozitive": ["conectate", f"{closed} deconectate"]})
    return Response({"closed": closed})


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def my_session_detail(request, pk):
    get_object_or_404(DeviceSession, pk=pk, user=request.user).delete()
    return Response(status=204)


@api_view(["GET"])
@permission_classes([ADMIN])
def sessions(request):
    return Response([_session_row(s, request.auth) for s in _live(DeviceSession.objects.all())])


@api_view(["PATCH", "DELETE"])
@permission_classes([ADMIN])
def session_detail(request, pk):
    session = get_object_or_404(DeviceSession.objects.select_related("user"), pk=pk)
    if request.method == "PATCH":
        before = session.name
        name_device(session, request.data.get("device_name"))
        if session.name != before:
            record("update", "Dispozitiv", session.pk, session.name or session.user_agent[:80], {"denumire": [before, session.name]})
        return Response(_session_row(session, request.auth))
    closed = {"sesiune": [session.user_agent[:80], "deconectată de administrator"]}
    record("logout", "Dispozitiv", session.pk, session.user.username, closed)
    session.delete()
    return Response(status=204)


@api_view(["GET", "PATCH"])
@permission_classes([ADMIN])
def security_settings(request):
    if request.method == "PATCH" and "require_2fa_admins" in request.data:
        wanted = bool(request.data["require_2fa_admins"])
        if wanted and not AccountSecurity.objects.filter(user=request.user, totp_enabled=True).exists():
            raise BusinessError("Pornește întâi verificarea în doi pași pe contul tău, ca să nu rămâi fără acces.")
        SecuritySetting.put("require_2fa_admins", wanted)
        change = {"obligatorie pentru administratori": ["", "da" if wanted else "nu"]}
        record("update", "Setări de securitate", "", "Verificare în doi pași", change)
    if request.method == "PATCH":
        changed = policy.save(request.data)
        if changed:
            record("update", "Setări de securitate", "", "Reguli de securitate", changed)
    return Response({
        "require_2fa_admins": bool(SecuritySetting.get("require_2fa_admins", False)),
        **policy.current(),
        "limits": policy.limits(),
    })


def _period(request, rows, field="created_at"):
    params = request.query_params
    if params.get("date_from"):
        rows = rows.filter(**{f"{field}__date__gte": params["date_from"]})
    if params.get("date_to"):
        rows = rows.filter(**{f"{field}__date__lte": params["date_to"]})
    if params.get("user"):
        rows = rows.filter(user__username=params["user"])
    return rows


@api_view(["GET"])
@permission_classes([ADMIN])
def changes(request):
    rows = _period(request, ChangeEntry.objects.select_related("user"))
    if request.query_params.get("model"):
        rows = rows.filter(model=request.query_params["model"])
    if request.query_params.get("q"):
        text = request.query_params["q"]
        rows = rows.filter(Q(title__icontains=text) | Q(object_id=text))
    return Response([
        {"id": r.pk, "time": r.created_at, "user": r.user.username if r.user else "", "action": r.action, "model": r.model,
         "object_id": r.object_id, "title": r.title, "changes": r.changes, "ip": r.ip}
        for r in rows[: _limit(request)]
    ])


@api_view(["GET"])
@permission_classes([ADMIN])
def logins(request):
    rows = _period(request, LoginEvent.objects.all())
    if request.query_params.get("failed") == "1":
        rows = rows.filter(ok=False)
    return Response([
        {"id": r.pk, "time": r.created_at, "username": r.username, "ok": r.ok, "reason": r.reason, "ip": r.ip, "user_agent": r.user_agent}
        for r in rows[: _limit(request)]
    ])


@api_view(["GET"])
@permission_classes([ADMIN])
def traffic(request):
    flush()
    days = int(request.query_params.get("days", "14")) if request.query_params.get("days", "").isdigit() else 14
    since = timezone.localdate() - timedelta(days=min(days, 90) - 1)
    rows = TrafficDay.objects.filter(day__gte=since)
    sums = {"requests": Sum("requests"), "errors": Sum("errors"), "total_ms": Sum("total_ms")}
    by_day = rows.values("day").annotate(**sums).order_by("day")
    by_user = rows.values("username").annotate(**sums).order_by("-requests")

    def row(r, **label):
        average = round(r["total_ms"] / r["requests"]) if r["requests"] else 0
        return {**label, "requests": r["requests"], "errors": r["errors"], "avg_ms": average}

    return Response({
        "days": [row(r, day=r["day"]) for r in by_day],
        "users": [row(r, user=r["username"] or "fără cont") for r in by_user],
    })


def backup_info():
    path = Path(settings.ERP_BACKUP_STATUS) if settings.ERP_BACKUP_STATUS else None
    if path is None or not path.is_file():
        return {"ok": False, "time": None, "stale": True, "message": "Nu există încă nicio copie de siguranță."}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        age = datetime.now() - datetime.fromisoformat(data["time"])
    except (ValueError, KeyError, TypeError):
        return {"ok": False, "time": None, "stale": True, "message": "Starea ultimei copii nu poate fi citită."}
    return {**data, "stale": age > timedelta(hours=48)}


@api_view(["GET"])
@permission_classes([ADMIN])
def backup_status(request):
    return Response(backup_info())


def _disk(path):
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    return {"path": str(path), "total": usage.total, "free": usage.free}


def _database_size():
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_database_size(current_database())")
            return cursor.fetchone()[0]
    name = Path(str(connection.settings_dict.get("NAME", "")))
    return name.stat().st_size if name.is_file() else None


@api_view(["GET"])
@permission_classes([ADMIN])
def system_status(request):
    from .system import update_state

    disks = [_disk(settings.BASE_DIR)]
    if settings.ERP_BACKUP_COPY:
        disks.append(_disk(settings.ERP_BACKUP_COPY))
    return Response({
        "version": settings.ERP_VERSION,
        "python": sys.version.split()[0],
        "django": django.get_version(),
        "database": connection.vendor,
        "database_size": _database_size(),
        "disks": [d for d in disks if d],
        "backup": backup_info(),
        "sessions": _live(DeviceSession.objects.all()).count(),
        "failed_logins_24h": LoginEvent.objects.filter(ok=False, created_at__gte=timezone.now() - timedelta(hours=24)).count(),
        "update": update_state(),
    })


@api_view(["GET"])
@permission_classes([ADMIN])
def journal(request):
    """Jurnalul unic, cu filtre pe sursa, utilizator, perioada si text."""
    from core import journal as source

    params = request.query_params
    rows = source.entries(
        params.get("kind", ""), params.get("user", ""), params.get("date_from", ""), params.get("date_to", ""),
        params.get("q", ""), _limit(request, 300),
    )
    return Response({"sources": [{"code": code, "title": title} for code, title in source.SOURCES.items()], "rows": rows})


@api_view(["GET", "POST"])
@permission_classes([ADMIN])
def health(request):
    """Starea legaturilor si sarcinile automate. POST {code}: verifica acum sau ruleaza sarcina."""
    from core import health as state
    from core import tasks

    from .common import company_from

    result = None
    if request.method == "POST":
        code = str(request.data.get("code") or "")
        result = state.verify(code, company_from(request))
        record("check", "Starea sistemului", "", state.title_of(code), {"rezultat": ["", result["message"]]})
    rows = state.checks()
    return Response({"checks": rows, "alerts": len(state.alerts(rows)), "tasks": tasks.listing(), "result": result})


@api_view(["GET"])
@permission_classes([ADMIN])
def alerts(request):
    """Doar avertizarile, pentru bara de stare a administratorului."""
    from core import health as state

    return Response(state.alerts())


@api_view(["GET", "POST"])
@permission_classes([ADMIN])
def onec_base(request):
    """Baza 1C cu care lucreaza agentul. POST {path, password} trece pe alta baza dintre cele permise."""
    from sync1c import base

    if request.method == "POST":
        data = request.data
        if data.get("action") == "add":
            return Response(base.add(data.get("name"), data.get("path"), request.user, data.get("password")))
        if data.get("action") == "remove":
            return Response(base.remove(data.get("path"), request.user, data.get("password")))
        return Response(base.choose(data.get("path"), request.user, data.get("password")))
    return Response(base.info())


@api_view(["GET", "PATCH"])
@permission_classes([ADMIN])
def closed_period(request):
    """Data pana la care documentele nu se mai inregistreaza si nu se mai anuleaza."""
    from datetime import date

    from .common import company_from

    company = company_from(request)
    if request.method == "PATCH":
        value = request.data.get("locked_until") or None
        try:
            day = date.fromisoformat(value) if value else None
        except ValueError:
            raise BusinessError("Data nu este validă.") from None
        if day and day > timezone.localdate():
            raise BusinessError("Perioada se închide cel mult până azi.")
        company.locked_until = day
        company.save(update_fields=["locked_until"])
    return Response({"locked_until": company.locked_until})


@api_view(["GET", "PATCH"])
@permission_classes([ADMIN])
def rights(request):
    """Tabelul de drepturi. PATCH {role, kind, key, on}: da sau ia un drept operatorului ori depozitarului."""
    from ..access import rights as table
    from ..access import set_right

    if request.method == "PATCH":
        data = request.data
        changed = set_right(data.get("role"), data.get("kind"), data.get("key"), bool(data.get("on")))
        if changed:
            what, before, after = changed
            record("update", "Drepturi pe roluri", "", what, {"drept": [before, after]})
    return Response(table())
