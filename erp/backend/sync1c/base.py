"""Baza 1C cu care lucreaza agentul. Administratorul o alege din interfata, dintre bazele permise pe server.

Alegerea se tine in baza de date, ca s-o vada si aplicatia, si agentul. Se citeste direct, fara memorie
intermediara: dupa o schimbare, urmatoarea comanda catre 1C merge sigur pe baza noua.
"""
from django.conf import settings

from accounts.audit import record
from accounts.models import SecuritySetting
from core.exceptions import BusinessError

KEY = "onec_base"
EXTRA = "onec_bases"
CONFIG_FILE = "1cv7.md"  # fisierul de configuratie pe care il are orice baza 1C 7.7


def _clean(path):
    return str(path or "").strip().rstrip("\\/")


def same(first, second):
    return _clean(first).casefold() == _clean(second).casefold()


def allowed():
    """[{name, path}]: bazele din ONEC_BASES („Nume|cale;Nume|cale”), plus cea din ONEC_BASE_PATH."""
    bases = []
    for part in settings.ONEC_BASES.split(";"):
        name, _, path = part.partition("|")
        if _clean(path):
            bases.append({"name": name.strip() or _clean(path), "path": _clean(path)})
    default = _clean(settings.ONEC_BASE_PATH)
    if default and not any(same(base["path"], default) for base in bases):
        bases.append({"name": default, "path": default})
    for extra in _extra():
        if not any(same(base["path"], extra["path"]) for base in bases):
            bases.append({**extra, "custom": True})
    return bases


def _extra():
    """Bazele adaugate de administrator din interfata."""
    row = SecuritySetting.objects.filter(key=EXTRA).first()
    rows = row.value if row and isinstance(row.value, list) else []
    return [{"name": str(item["name"]), "path": _clean(item["path"])} for item in rows if isinstance(item, dict) and item.get("path")]


def _checked(user, password):
    if not user.check_password(password or ""):
        raise BusinessError("Parola nu este corectă.")


def add(name, path, user, password):
    """Adauga o baza in lista de ales. Dosarul trebuie sa existe pe server si sa fie o baza 1C 7.7."""
    from pathlib import Path

    name, path = str(name or "").strip()[:40], _clean(path)
    if not name or not path:
        raise BusinessError("Scrie denumirea și dosarul bazei.")
    _checked(user, password)
    if any(same(base["path"], path) for base in allowed()):
        raise BusinessError("Această bază este deja în listă.")
    folder = Path(path)
    try:
        files = {item.name.lower() for item in folder.iterdir()} if folder.is_dir() else None
    except OSError:
        files = None
    if files is None:
        raise BusinessError("Dosarul nu există pe server sau nu poate fi citit.")
    if CONFIG_FILE not in files:
        raise BusinessError("Dosarul nu este o bază 1C 7.7: lipsește fișierul 1Cv7.MD.")
    SecuritySetting.put(EXTRA, [*_extra(), {"name": name, "path": path}])
    record("create", "Baza 1C", "", name, {"dosar": ["", path]})
    return info()


def remove(path, user, password):
    """Scoate din lista o baza adaugata din interfata. Baza in lucru nu se scoate."""
    _checked(user, password)
    target = next((base for base in _extra() if same(base["path"], path)), None)
    if target is None:
        raise BusinessError("Se pot scoate doar bazele adăugate de aici.")
    if same(target["path"], current()):
        raise BusinessError("Baza este în lucru. Treci întâi pe alta.")
    SecuritySetting.put(EXTRA, [base for base in _extra() if not same(base["path"], path)])
    record("delete", "Baza 1C", "", target["name"], {"dosar": [target["path"], ""]})
    return info()


def current():
    row = SecuritySetting.objects.filter(key=KEY).first()
    return _clean(row.value if row and row.value else settings.ONEC_BASE_PATH)


def name():
    path = current()
    return next((base["name"] for base in allowed() if same(base["path"], path)), path)


def info():
    from .models import SyncJob

    path = current()
    return {
        "current": path,
        "name": name(),
        "bases": [{"custom": False, **base, "current": same(base["path"], path)} for base in allowed()],
        "busy": SyncJob.objects.filter(state__in=(SyncJob.QUEUED, SyncJob.RUNNING)).exists(),
    }


def choose(path, user, password):
    """Trecerea pe alta baza cere parola administratorului si nu se face cat timp agentul are de lucru."""
    from .models import SyncJob

    target = next((base for base in allowed() if same(base["path"], path)), None)
    if target is None:
        raise BusinessError("Baza aleasă nu este printre cele permise pe server.")
    _checked(user, password)
    if SyncJob.objects.filter(state__in=(SyncJob.QUEUED, SyncJob.RUNNING)).exists():
        raise BusinessError("Agentul 1C are o cerere în lucru. Așteaptă să termine, apoi schimbă baza.")
    before = name()
    if not same(target["path"], current()):
        SecuritySetting.put(KEY, target["path"])
        record("update", "Baza 1C", "", target["name"], {"baza 1C": [before, target["name"]]})
    return info()
