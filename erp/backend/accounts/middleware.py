"""Traficul: cereri, erori si timp pe utilizator si zi. Se aduna in memorie si se scrie o data pe minut."""
import threading
import time

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from . import context
from .models import TrafficDay

FLUSH_EVERY = 60
_lock = threading.Lock()
_pending = {}
_last_flush = [time.monotonic()]


def flush():
    with _lock:
        batch = dict(_pending)
        _pending.clear()
        _last_flush[0] = time.monotonic()
    for (day, username), (count, errors, spent) in batch.items():
        with transaction.atomic():
            row, _ = TrafficDay.objects.get_or_create(day=day, username=username)
            TrafficDay.objects.filter(pk=row.pk).update(
                requests=F("requests") + count, errors=F("errors") + errors, total_ms=F("total_ms") + spent,
            )


class TrafficMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        context.clear()
        began = time.perf_counter()
        try:
            response = self.get_response(request)
        finally:
            user = context.actor()[0]
            context.clear()
        if request.path.startswith("/api/"):
            spent = int((time.perf_counter() - began) * 1000)
            key = (timezone.localdate(), user.username if user else "")
            with _lock:
                count, errors, total = _pending.get(key, (0, 0, 0))
                _pending[key] = (count + 1, errors + (response.status_code >= 500), total + spent)
                due = time.monotonic() - _last_flush[0] > FLUSH_EVERY
            if due:
                try:
                    flush()
                except Exception:  # traficul nu are voie sa strice raspunsul
                    pass
        return response
