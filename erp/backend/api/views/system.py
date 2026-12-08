"""Actualizare din interfata: pachetul semnat ajunge in incoming/, iar sarcina ERP-Update il instaleaza."""
import json
import re
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.http import FileResponse
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from accounts.audit import record
from core import deploy
from core.exceptions import BusinessError
from core.releases import signature_is_valid

from ..access import needs


@api_view(["GET"])
@permission_classes([AllowAny])
def certificate(request):
    """Certificatul public al serverului, de instalat pe telefon sau scaner inainte de prima deschidere prin HTTPS."""
    file = Path(settings.ERP_CERT_FILE) if settings.ERP_CERT_FILE else None
    if file is None or not file.is_file():
        return Response({"detail": "Pe acest server HTTPS nu este pornit, deci nu există certificat."}, status=404)
    return FileResponse(file.open("rb"), as_attachment=True, filename="DM-certificat.crt", content_type="application/x-x509-ca-cert")


@api_view(["GET"])
@permission_classes([AllowAny])
def client_setup(request):
    """DM-Setup.exe, instalarea DM pe un calculator din retea. Fara autentificare, ca si certificatul: pe un calculator
    nou omul il ia din browser si il porneste inainte de orice; in el sunt doar adresa, certificatul public si retelele."""
    file = Path(settings.ERP_CLIENT_SETUP) if settings.ERP_CLIENT_SETUP else None
    if file is None or not file.is_file():
        return Response({"detail": "Instalatorul nu este în această versiune a DM. Apare după următoarea publicare."}, status=404)
    return FileResponse(file.open("rb"), as_attachment=True, filename="DM-Setup.exe", content_type="application/octet-stream")


PACKAGE = re.compile(r"^erp-\d{8}-\d{6}\.zip$")
MAX_SIZE = 400 * 1024 * 1024


def update_state():
    enabled = bool(settings.ERP_UPDATE_DIR)
    path = Path(settings.ERP_UPDATE_STATUS) if settings.ERP_UPDATE_STATUS else None
    state = {"state": "idle"}
    if path and path.is_file():
        try:
            state = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError:
            state = {"state": "unknown", "message": "Starea actualizării nu poate fi citită."}
    return {**state, "enabled": enabled, "current": settings.ERP_VERSION}


def _start_updater():
    if sys.platform != "win32":
        return False
    result = subprocess.run(["schtasks", "/Run", "/TN", "ERP-Update"], capture_output=True, timeout=30, check=False)
    return result.returncode == 0


@api_view(["GET", "POST"])
@permission_classes([needs("admin", read="write")])
def update(request):
    if request.method == "GET":
        return Response(update_state())
    return _receive(request, "")


class DeployKey(BasePermission):
    """Publicarea de pe PC: cheia din antetul X-Deploy-Key, comparata cu amprenta tinuta pe server."""

    message = "Cheia de publicare lipsește sau este greșită."

    def has_permission(self, request, view):
        if not deploy.enabled():
            self.message = "Publicarea de pe PC nu este pornită pe server (manage.ps1 deploy_key --hash ...)."
            return False
        return deploy.key_is_valid(request.headers.get("X-Deploy-Key"))


class DeployThrottle(AnonRateThrottle):
    scope = "deploy"


@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([DeployKey])
@throttle_classes([DeployThrottle])
def deploy_from_pc(request):
    """Acelasi drum ca actualizarea din interfata: pachet semnat in incoming/, apoi sarcina ERP-Update il instaleaza."""
    if request.method == "GET":
        return Response(update_state())
    return _receive(request, "de pe PC")


def _receive(request, source):
    if not settings.ERP_UPDATE_DIR:
        raise BusinessError("Actualizarea din interfață merge doar pe serverul instalat.")
    package, signature = request.FILES.get("package"), request.FILES.get("signature")
    if package is None or signature is None:
        raise BusinessError("Alege pachetul .zip și semnătura .sig de lângă el.")
    if not PACKAGE.match(package.name):
        raise BusinessError("Pachetul trebuie să se numească erp-AAAALLZZ-OOMMSS.zip, ca la publicare.")
    release = package.name[:-4]
    if settings.ERP_VERSION and release <= settings.ERP_VERSION:
        raise BusinessError(f"Versiunea {release} nu este mai nouă decât cea activă ({settings.ERP_VERSION}).")
    if package.size > MAX_SIZE:
        raise BusinessError("Pachetul este prea mare.")
    incoming = Path(settings.ERP_UPDATE_DIR)
    incoming.mkdir(parents=True, exist_ok=True)
    partial = incoming / f"{release}.partial"
    with partial.open("wb") as out:
        for chunk in package.chunks():
            out.write(chunk)
    signature_text = signature.read().decode("ascii", errors="ignore").strip()
    if not signature_is_valid(partial, signature_text):
        partial.unlink(missing_ok=True)
        record("update", "Actualizare", release, release, {"pachet": [source, "respins: semnătură invalidă"]})
        raise BusinessError("Semnătura nu se potrivește. Pachetul nu a fost publicat de tine sau a fost modificat.")
    (incoming / f"{release}.zip.sig").write_text(signature_text, encoding="ascii")
    partial.replace(incoming / f"{release}.zip")
    Path(settings.ERP_UPDATE_STATUS).write_text(
        json.dumps({"state": "queued", "release": release, "message": "Pachetul este verificat și așteaptă instalarea."}), encoding="utf-8",
    )
    record("update", "Actualizare", release, f"{release} {source}".strip(), {"pachet": [settings.ERP_VERSION, release]})
    started = _start_updater()
    return Response({**update_state(), "started": started}, status=202)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def client_error(request):
    """Eroarea din interfata ajunge in jurnalul serverului, ca sa poata fi gasita si reparata."""
    import logging

    limits = {"message": 500, "where": 300, "stack": 3000}
    payload = {key: str(request.data.get(key) or "")[:size] for key, size in limits.items()}
    # Un singur camp JSON: randurile noi raman \n si nu pot falsifica alte linii din jurnal.
    logging.getLogger("dm.client").warning("Eroare in interfata (%s): %s", request.user.username, json.dumps(payload))
    return Response(status=204)


@api_view(["GET", "POST"])
@permission_classes([needs("admin", read="write")])
def reset(request):
    """Resetarea: sterge tot ce s-a lucrat in DM si porneste de la soldurile din 1C la ziua aleasa. Doar administratorul,
    cu parola lui si cuvantul RESETEAZA scris de mana. Ce se sterge se salveaza intai pe disc."""
    from datetime import date

    from core import restart

    if request.method == "GET":
        return Response({"counts": restart.counts(), "folder": str(restart.snapshot_folder())})
    if (request.data.get("confirm") or "").strip().upper() != "RESETEAZA":
        raise BusinessError("Scrie RESETEAZA ca să confirmi.")
    if not request.user.check_password(request.data.get("password") or ""):
        raise BusinessError("Parola nu este corectă.")
    try:
        day = date.fromisoformat(request.data.get("day") or "")
    except ValueError:
        raise BusinessError("Alege ziua de pornire.") from None
    source = "bank" if request.data.get("source") == "bank" else "onec"
    result = restart.restart(day, request.user, source)
    changes = {"deleted": result["deleted"], "snapshot": result["snapshot"]}
    record("reset", "system", title=f"Resetare: pornire de la {day:%d.%m.%Y}", changes=changes)
    return Response(result)
