"""Starea sistemului: fiecare legatura si fiecare lucru de care depinde munca, cu un verdict scurt.

Starile: ok, warn (de vazut), bad (nu merge), off (nefolosit). Avertizarile administratorului sunt randurile warn si bad.
"""
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from accounts.models import LoginEvent, SecuritySetting

from . import tasks

WORKER_SILENCE = timedelta(minutes=5)
MANY_FAILED_LOGINS = 20


def _item(code, title, state, text, action=""):
    return {"code": code, "title": title, "state": state, "text": text, "action": action}


def _hour(value):
    return timezone.localtime(value).strftime("%d.%m %H:%M")


def _task_problem(code):
    state = tasks.last(code)
    return state["message"] if state["ok"] is False else ""


def _maib():
    from bank import maib

    if not maib.is_configured():
        return _item("maib", "maib business", "off", "Accesul nu este configurat.")
    problem = _task_problem("maib")
    if problem:
        return _item("maib", "maib business", "bad", f"Ultima citire a extraselor a eșuat: {problem}", "maib")
    return _item("maib", "maib business", "ok", "Acces configurat" + (", mediu de test." if settings.MAIB_TEST else "."), "maib")


def _efactura():
    from efactura import services

    if not services.is_configured():
        return _item("efactura", "e-Factura (SFS)", "off", "Accesul nu este configurat.")
    return _item("efactura", "e-Factura (SFS)", "ok", "Acces configurat.", "efactura")


def _onec():
    from sync1c import base
    from sync1c.models import SyncJob

    if not base.current():
        return _item("onec", "Agentul 1C", "off", "Legătura cu 1C nu este configurată.")
    seen = SecuritySetting.get(tasks.HEARTBEAT)
    seen = datetime.fromisoformat(seen) if seen else None
    where = f"Baza: {base.name()}."
    if seen is None or timezone.now() - seen > WORKER_SILENCE:
        since = f" din {_hour(seen)}" if seen else ""
        return _item("onec", "Agentul 1C", "bad", f"Agentul nu răspunde{since}. {where}")
    job = SyncJob.objects.exclude(state__in=(SyncJob.QUEUED, SyncJob.RUNNING)).first()
    if job and job.state == SyncJob.ERROR:
        return _item("onec", "Agentul 1C", "warn", f"Ultima cerere a eșuat: {job.message} {where}", "onec_check")
    return _item("onec", "Agentul 1C", "ok", f"Agentul lucrează. {where}", "onec_check")


def _rates():
    from insights.models import CurrencyRate

    latest = CurrencyRate.objects.order_by("-date").values_list("date", flat=True).first()
    if latest is None:
        return _item("rates", "Cursul BNM", "warn", "Nu există niciun curs adus.", "bnm")
    age = (timezone.localdate() - latest).days
    text = f"Ultimul curs: {latest:%d.%m.%Y}."
    return _item("rates", "Cursul BNM", "warn" if age > 3 else "ok", text, "bnm")


def _backup():
    from api.views.admin import backup_info

    info = backup_info()
    if info.get("ok") and not info.get("stale"):
        made = datetime.fromisoformat(info["time"])
        return _item("backup", "Copia de siguranță", "ok", f"Ultima copie: {made:%d.%m %H:%M}.")
    return _item("backup", "Copia de siguranță", "bad", info.get("message") or "Ultima copie este mai veche de două zile.")


def _disks():
    from api.views.admin import _disk

    rows = []
    for path in filter(None, [settings.BASE_DIR, settings.ERP_BACKUP_COPY]):
        disk = _disk(path)
        if not disk:
            continue
        free = disk["free"] / disk["total"]
        state = "bad" if free < 0.03 else "warn" if free < 0.10 else "ok"
        rows.append(_item(f"disk:{path}", f"Disc {Path(str(path)).anchor or path}", state, f"{round(free * 100)}% liber."))
    return rows


def certificate_end(path):
    """Data la care expira certificatul din fisier; None daca nu poate fi citit."""
    from cryptography import x509

    try:
        data = Path(path).read_bytes()
        loader = x509.load_pem_x509_certificate if b"-----BEGIN" in data else x509.load_der_x509_certificate
        return loader(data).not_valid_after_utc
    except (OSError, ValueError):
        return None


CA_TITLE = "Autoritatea DM (certificatul pentru telefoane)"


def _server_certificate():
    """Certificatul pe care il arata serverul acum (Caddy, 12 ore), din verificarea orara: aici se vede cand HTTPS cade."""
    title = "Certificatul HTTPS al serverului"
    if not settings.ERP_CERT_FILE:
        return _item("https", title, "off", "HTTPS nu este pornit pe acest server.")
    state = tasks.last("https")
    if state["ok"] is None:
        return _item("https", title, "warn", "Încă neverificat; verificarea rulează din oră în oră.", "https")
    if state["ok"] is False:
        return _item("https", title, "bad", state["message"], "https")
    if tasks.late("https", state):
        return _item("https", title, "warn", f"Ultima verificare e veche ({state['message']}).", "https")
    return _item("https", title, "ok", state["message"] + ".", "https")


def _certificate():
    path = settings.ERP_CERT_FILE
    if not path or not Path(path).is_file():
        return _item("certificate", CA_TITLE, "off", "HTTPS nu este pornit pe acest server.")
    end = certificate_end(path)
    if end is None:
        return _item("certificate", CA_TITLE, "warn", "Certificatul nu poate fi citit.")
    days = (end - timezone.now()).days
    state = "bad" if days < 0 else "warn" if days < 30 else "ok"
    text = "A expirat." if days < 0 else f"Expiră la {end:%d.%m.%Y}" + (f", peste {days} zile." if days < 30 else ".")
    return _item("certificate", CA_TITLE, state, text)


def _logins():
    failed = LoginEvent.objects.filter(ok=False, created_at__gte=timezone.now() - timedelta(hours=24)).count()
    state = "warn" if failed >= MANY_FAILED_LOGINS else "ok"
    return _item("logins", "Conectări greșite", state, f"{failed} în ultimele 24 de ore.")


def _update():
    from api.views.system import update_state

    state = update_state()
    if state.get("state") == "failed":
        return _item("update", "Actualizarea", "warn", state.get("message") or "Ultima actualizare nu a reușit.")
    return _item("update", "Actualizarea", "ok", f"Versiunea {state.get('current') or 'de dezvoltare'}.")


def checks():
    return [_maib(), _efactura(), _onec(), _rates(), _backup(), *_disks(), _server_certificate(), _certificate(), _logins(), _update()]


def alerts(rows=None):
    return [row for row in (rows if rows is not None else checks()) if row["state"] in ("warn", "bad")]


def title_of(code):
    """Cum se numeste verificarea in jurnal."""
    return tasks.TASKS[code][0] if code in tasks.TASKS else {"efactura": "e-Factura (SFS)"}.get(code, code)


def verify(code, company):
    """„Verifică acum”: incearca legatura pe loc. Intoarce mesajul rezultatului."""
    if code == "efactura":
        from efactura import services

        services.check_connection(company)
        return {"ok": True, "message": "SFS răspunde și recunoaște codul fiscal al firmei."}
    if code in tasks.TASKS:
        return tasks.run(code)
    return {"ok": False, "message": "Această verificare nu se poate porni de aici."}
