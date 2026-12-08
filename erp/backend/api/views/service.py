"""Meniul Service: starea legaturilor si sarcinile automate, la indemana celui care lucreaza cu ele."""
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.audit import record
from core import service, tasks

from ..access import can


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def service_status(request):
    """GET: ce asteapta, sarcinile si istoricul lor. POST {code}: ruleaza acum; POST {code, enabled}: opreste sau porneste.
    Rularea si oprirea sunt ale administratorului."""
    if request.method == "POST":
        if not can(request.user, "admin"):
            raise PermissionDenied("Sarcinile le pornește și le oprește administratorul.")
        code = str(request.data.get("code") or "")
        if "enabled" in request.data:
            on = tasks.switch(code, bool(request.data["enabled"]))
            record("update", "Sarcină automată", code, tasks.TASKS[code][0], {"pornită": ["nu" if on else "da", "da" if on else "nu"]})
        else:
            result = tasks.run(code)
            record("check", "Sarcină automată", code, tasks.TASKS[code][0], {"rezultat": ["", result["message"]]})
    return Response(service.status(request.user))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def service_waiting(request):
    """Doar numerele, pentru meniu: se cer des si trebuie sa fie ieftine."""
    return Response(service.waiting(request.user))
