"""Sarcinile care ruleaza singure pe server: ce fac, cand au rulat ultima data si cu ce rezultat."""
import logging
import subprocess
import sys
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from accounts.models import SecuritySetting
from core.exceptions import BusinessError

HEARTBEAT = "worker_seen"
LOG = "task_log"
LOG_SIZE = 80
OFF = "tasks_off"
# Sarcinile din ora in ora pot fi oprite de administrator; copia de siguranta si verificarea 1C au regulile lor.
SWITCHABLE = ("bnm", "bank_rates", "maib", "competitors")


def _bnm():
    from insights.bnm import refresh

    return f"{refresh(days=5)} zile noi"


def _bank_rates():
    from insights import cursmd

    return f"{cursmd.refresh()} rânduri"


def _maib():
    from bank import maib
    from bank.journal import pull_all

    if not maib.is_configured():
        return "maib nu este configurat"
    items = pull_all(days=3)
    failed = [f"{item['name']}: {item['error']}" for item in items if item.get("error")]
    if failed:
        raise BusinessError("; ".join(failed)[:300])
    return f"{sum(item['new'] for item in items)} rânduri noi din {len(items)} conturi"


def _onec_check():
    from core.models import Company
    from sync1c import direct

    for company in Company.objects.all():
        direct.request_job(company, "check")
    return "Cerere trimisă agentului 1C"


def _backup():
    if sys.platform != "win32" or not settings.ERP_BACKUP_STATUS:
        raise BusinessError("Copia de siguranță se pornește doar pe serverul instalat.")
    result = subprocess.run(["schtasks", "/Run", "/TN", "ERP-Backup"], capture_output=True, timeout=30, check=False)
    if result.returncode != 0:
        raise BusinessError("Sarcina ERP-Backup nu a pornit.")
    return "Copia a pornit; rezultatul apare în câteva minute"


def _https():
    from core import certcheck

    return certcheck.check()


def _competitors():
    from insights import competitors

    return competitors.start()


# cod: (denumire, cand ruleaza, ce face)
TASKS = {
    "bnm": ("Cursul oficial BNM", "din oră în oră", _bnm),
    "bank_rates": ("Cursurile băncilor și ale caselor de schimb", "din oră în oră", _bank_rates),
    "maib": ("Extrasele maib", "din oră în oră", _maib),
    "competitors": ("Prețurile concurenților", "zilnic, noaptea", _competitors),
    "https": ("Certificatul HTTPS al serverului", "din oră în oră", _https),
    "onec_check": ("Verificarea noutăților din 1C", "", _onec_check),
    "backup": ("Copia de siguranță", "zilnic, la 02:00", _backup),
}


def _key(code):
    return f"task:{code}"


def run(code):
    """Ruleaza sarcina si tine minte rezultatul. O eroare se noteaza, nu se arunca mai departe."""
    if code not in TASKS:
        raise BusinessError("Sarcină necunoscută.")
    try:
        result = {"ok": True, "message": str(TASKS[code][2]())[:300]}
    except Exception as error:  # Orice eroare trebuie sa ajunga in ecranul administratorului.
        logging.exception("Sarcina %s a eșuat.", code)
        result = {"ok": False, "message": str(error)[:300] or error.__class__.__name__}
    result["time"] = timezone.now().isoformat()
    SecuritySetting.put(_key(code), result)
    # Istoricul rularilor: cele mai noi intai, cat sa se vada cateva zile.
    entry = {"code": code, "title": TASKS[code][0], **result}
    SecuritySetting.put(LOG, [entry, *(SecuritySetting.get(LOG) or [])][:LOG_SIZE])
    return result


def note(code, ok, message):
    """Rezultatul unei sarcini care a lucrat in fundal si s-a terminat mai tarziu."""
    result = {"ok": bool(ok), "message": str(message)[:300], "time": timezone.now().isoformat()}
    SecuritySetting.put(_key(code), result)
    SecuritySetting.put(LOG, [{"code": code, "title": TASKS[code][0], **result}, *(SecuritySetting.get(LOG) or [])][:LOG_SIZE])
    return result


def history():
    return SecuritySetting.get(LOG) or []


def enabled(code):
    return code not in (SecuritySetting.get(OFF) or [])


def switch(code, on):
    """Administratorul opreste sau porneste o sarcina care ruleaza din ora in ora."""
    if code not in SWITCHABLE:
        raise BusinessError("Această sarcină nu se poate opri de aici.")
    off = [item for item in (SecuritySetting.get(OFF) or []) if item != code]
    SecuritySetting.put(OFF, off if on else [*off, code])
    return enabled(code)


def last(code):
    return SecuritySetting.get(_key(code)) or {"ok": None, "message": "", "time": None}


def beat():
    """Agentul spune ca e in viata."""
    SecuritySetting.put(HEARTBEAT, timezone.now().isoformat())


# Cat poate trece de la ultima rulare pana cand sarcina e „întârziată”: orele de mai mult decat programul ei.
LATE_HOURS = {"bnm": 3, "bank_rates": 3, "maib": 3, "https": 3, "competitors": 30}


def _moment(value):
    if not value:
        return None
    if isinstance(value, str):
        from django.utils.dateparse import parse_datetime

        value = parse_datetime(value)
    if value is not None and timezone.is_naive(value):
        value = timezone.make_aware(value)
    return value


def late(code, state, now=None):
    """Sarcina n-a mai rulat de mult peste programul ei (agentul oprit, sarcina blocata). Una nerulata inca nu e intarziata."""
    hours = LATE_HOURS.get(code)
    if code == "onec_check" and settings.ONEC_CHECK_MINUTES > 0:
        hours = max(settings.ONEC_CHECK_MINUTES * 3, 60) / 60
    moment = _moment(state.get("time"))
    if not hours or moment is None:
        return False
    return (now or timezone.now()) - moment > timedelta(hours=hours)


def listing():
    from api.views.admin import backup_info
    from sync1c.models import SyncJob

    rows = []
    for code, (title, schedule, _work) in TASKS.items():
        state = last(code)
        if code == "onec_check":
            minutes = settings.ONEC_CHECK_MINUTES
            schedule = f"la {minutes} minute" if minutes > 0 else "oprită"
            job = SyncJob.objects.filter(action="check").exclude(state__in=(SyncJob.QUEUED, SyncJob.RUNNING)).first()
            if job:
                found = sum(job.result.values()) if isinstance(job.result, dict) and job.state == SyncJob.DONE else 0
                state = {"ok": job.state == SyncJob.DONE, "time": job.finished_at,
                         "message": job.message or (f"{found} noutăți" if found else "Nimic nou")}
        if code == "backup":
            info = backup_info()
            state = {"ok": bool(info.get("ok")) and not info.get("stale"), "time": info.get("time"),
                     "message": info.get("message") or ("Copie în regulă" if info.get("ok") else "")}
        on = enabled(code)
        rows.append({
            "code": code, "title": title, "schedule": schedule if on else "oprită", **state,
            "enabled": on, "switchable": code in SWITCHABLE, "late": on and code != "backup" and late(code, state),
        })
    return rows
