from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from core.exceptions import BusinessError


def exception_handler(exc, context):
    if isinstance(exc, BusinessError):
        return Response({"detail": str(exc)}, status=400)
    return drf_exception_handler(exc, context)
