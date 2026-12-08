"""Comenzile din meniul Fisier care nu tin de un nomenclator: despre program, blocarea ecranului, numerotarea si
tiparirea documentelor, exportul, importul si notificarile."""
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.audit import record
from accounts.models import DeviceSession, SecuritySetting
from core import about as about_info
from core import exchange, notices
from core.exceptions import BusinessError
from documents import numbering

from ..access import can_view, needs, role_of, writable_documents
from .common import company_from

ADMIN = needs("admin", read="write")
PRINT_LANGUAGES = ("ro", "ru", "en")
UNLOCK_TRIES = 5


def print_language():
    return SecuritySetting.get("print_lang", "ro")


@api_view(["GET"])
def about(request):
    """Versiunea si noutatile, pentru orice rol: omul trebuie sa poata spune ce versiune are."""
    from sync1c import base

    data = about_info.info()
    data["server"] = request.get_host()
    data["onec_base"] = base.name() if can_view(request.user, "sync1c") else ""
    return Response(data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def lock(request):
    """Blocheaza ecranul: pana la parola, sesiunea nu mai primeste nimic in afara de deblocare si iesire."""
    if isinstance(request.auth, DeviceSession):
        DeviceSession.objects.filter(pk=request.auth.pk).update(locked=True, lock_failures=0)
    return Response({"locked": True})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def unlock(request):
    session = request.auth if isinstance(request.auth, DeviceSession) else None
    if request.user.check_password(request.data.get("password") or ""):
        if session:
            DeviceSession.objects.filter(pk=session.pk).update(locked=False, lock_failures=0)
        return Response({"locked": False})
    if session:
        # Doua cereri pornite deodata nu trebuie sa castige o incercare in plus: se aduna direct in baza, apoi se reciteste.
        from django.db import transaction
        from django.db.models import F

        with transaction.atomic():
            DeviceSession.objects.filter(pk=session.pk).update(lock_failures=F("lock_failures") + 1)
            failures = DeviceSession.objects.filter(pk=session.pk).values_list("lock_failures", flat=True).first()
        if failures is None or failures >= UNLOCK_TRIES:
            record("logout", "Dispozitiv", session.pk, request.user.username, {"sesiune": ["blocată", "închisă după parole greșite"]})
            session.delete()
            return Response({"detail": "Prea multe parole greșite. Intră din nou în cont."}, status=401)
    raise BusinessError("Parola nu este corectă.")


@api_view(["GET", "PATCH"])
@permission_classes([ADMIN])
def document_settings(request):
    """Numerotarea pe tipuri de document si limba in care se propune tiparirea."""
    company = company_from(request)
    if request.method == "PATCH":
        data = request.data
        if "print_lang" in data:
            if data["print_lang"] not in PRINT_LANGUAGES:
                raise BusinessError("Limba de tipărire este română, rusă sau engleză.")
            before = print_language()
            SecuritySetting.put("print_lang", data["print_lang"])
            if before != data["print_lang"]:
                record("update", "Tipărirea documentelor", "", "Limba propusă", {"limba": [before, data["print_lang"]]})
        if data.get("doc_type"):
            numbering.change(company, data["doc_type"], data.get("prefix"), data.get("next"))
    return Response({"print_lang": print_language(), "numbering": numbering.rows(company)})


@api_view(["GET"])
def export(request):
    """Fisier Excel cu produse, agenti, documente pe perioada sau stoc. Fiecare rol exporta doar ce are voie sa vada."""
    params = request.query_params
    kind = params.get("kind", "")
    if kind not in exchange.EXPORTS:
        raise BusinessError("Alege ce exporți: produse, agenți, documente sau stoc.")
    title, area, _read = exchange.EXPORTS[kind]
    if area and not can_view(request.user, area):
        return Response({"detail": "Rolul tău nu permite acest export."}, status=403)
    filters = {}
    if kind == "documents":
        filters = {
            "company": company_from(request), "date_from": params.get("date_from", ""), "date_to": params.get("date_to", ""),
            "doc_types": None if role_of(request.user).sees_all else writable_documents(request.user),
        }
    content, title = exchange.export(kind, **filters)
    record("export", "Export în fișier", "", title)
    response = HttpResponse(content, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="{kind}-{timezone.localdate():%Y%m%d}.xlsx"'
    return response


@api_view(["POST"])
@permission_classes([ADMIN])
@parser_classes([MultiPartParser])
def import_file(request):
    """Importul de produse sau agenti. Fara `apply` doar arata ce s-ar intampla; cu `apply=1` scrie, totul sau nimic."""
    upload = request.FILES.get("file")
    if upload is None:
        raise BusinessError("Alege fișierul Excel.")
    kind = request.data.get("kind", "")
    rows = exchange.read_sheet(upload)
    if request.data.get("apply") == "1":
        return Response({"applied": exchange.apply(kind, rows, request)})
    lines = exchange.plan(kind, rows, request)
    shown = [{key: line[key] for key in ("line", "name", "status", "message", "changes")} for line in lines]
    return Response({"summary": exchange.summary(lines), "rows": shown[:500], "total": len(lines)})


@api_view(["GET"])
def notifications(request):
    return Response(notices.for_user(request.user))
