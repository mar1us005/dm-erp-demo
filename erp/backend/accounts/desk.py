"""Alegerile omului care il urmeaza pe orice calculator: comenzile din bara rapida, ferestrele de la pornire,
documentele recente si ultima versiune ale carei noutati le-a vazut."""
import json

from .models import SecuritySetting

LIMIT = 8
MAX_VIEW = 600  # caractere; o fereastra tinuta minte e un nume si cativa parametri, nu date
MAX_LIST = 1500  # caractere pentru alegerile unei liste (sortare, filtre, coloane)
MAX_LISTS = 60


def _key(user):
    return f"desk:{user.pk}"


def _text(value, size):
    return str(value or "").strip()[:size]


def _commands(rows):
    seen = []
    for row in rows if isinstance(rows, list) else []:
        title = _text(row, 80)
        if title and title not in seen:
            seen.append(title)
    return seen[-LIMIT:]


def _windows(rows):
    result = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("view"), dict):
            continue
        key, kind = _text(row.get("key"), 60), _text(row["view"].get("kind"), 40)
        if not key or not kind or key.startswith("new-") or len(json.dumps(row["view"])) > MAX_VIEW:
            continue
        if not any(item["key"] == key for item in result):
            result.append({"key": key, "title": _text(row.get("title"), 80), "view": row["view"]})
    return result[-LIMIT:]


def _recent(rows):
    result = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        try:
            doc = int(row.get("docId"))
        except (TypeError, ValueError):
            continue
        doc_type = _text(row.get("docType"), 30)
        if doc_type and not any(item["docId"] == doc for item in result):
            result.append({"docId": doc, "docType": doc_type, "title": _text(row.get("title"), 80)})
    return result[:LIMIT]


def _lists(data):
    """Sortarea si filtrele alese in liste: nume scurte, valori mici."""
    result = {}
    for name, value in (data if isinstance(data, dict) else {}).items():
        if isinstance(value, dict) and len(str(name)) <= 40 and len(json.dumps(value)) <= MAX_LIST and len(result) < MAX_LISTS:
            result[str(name)] = value
    return result


def clean(data):
    """Doar forma cunoscuta, cu limite: ce vine din browser nu se pastreaza ca atare."""
    data = data if isinstance(data, dict) else {}
    return {
        "commands": _commands(data.get("commands")),
        "windows": _windows(data.get("windows")),
        "recent": _recent(data.get("recent")),
        "seen_version": _text(data.get("seen_version"), 40),
        "lists": _lists(data.get("lists")),
    }


def load(user):
    return clean(SecuritySetting.get(_key(user)) or {})


def save(user, data):
    """Schimba doar partile trimise; restul raman cum erau."""
    stored = load(user)
    merged = clean({**stored, **{name: value for name, value in (data or {}).items() if name in stored}})
    SecuritySetting.put(_key(user), merged)
    return merged
