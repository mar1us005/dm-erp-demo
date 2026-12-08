"""Regulile de securitate pe care le alege administratorul. Fara alegere raman valorile din setarile serverului."""
from django.conf import settings
from django.contrib.auth.password_validation import MinimumLengthValidator

from core.exceptions import BusinessError

from .models import SecuritySetting

KEY = "policy"
# nume: (setarea de pe server sau valoarea implicita, minim, maxim, cum se numeste in jurnal)
RULES = {
    "idle_hours": ("ERP_SESSION_IDLE_HOURS", 1, 72, "ore fără activitate"),
    "max_days": ("ERP_SESSION_MAX_DAYS", 1, 90, "durata maximă a sesiunii, zile"),
    "lock_after": ("ERP_LOCK_AFTER_FAILURES", 3, 20, "parole greșite până la blocare"),
    "lock_minutes": ("ERP_LOCK_MINUTES", 1, 240, "minute de blocare"),
    "min_password": (10, 10, 64, "lungimea minimă a parolei"),
    # 0 = ecranul nu se blocheaza singur.
    "lock_idle_minutes": (0, 0, 240, "minute până la blocarea ecranului"),
}


def _default(name):
    setting = RULES[name][0]
    return getattr(settings, setting) if isinstance(setting, str) else setting


def value(name):
    stored = SecuritySetting.get(KEY) or {}
    return int(stored.get(name, _default(name)))


def current():
    return {name: value(name) for name in RULES}


def limits():
    return {name: [low, high] for name, (_setting, low, high, _label) in RULES.items()}


def save(data):
    """Schimba doar regulile trimise. Intoarce {eticheta: [vechi, nou]} pentru jurnal."""
    stored, changes = dict(SecuritySetting.get(KEY) or {}), {}
    for name, (_setting, low, high, label) in RULES.items():
        if name not in data:
            continue
        try:
            number = int(data[name])
        except (TypeError, ValueError):
            raise BusinessError(f"Scrie un număr întreg la „{label}”.") from None
        if not low <= number <= high:
            raise BusinessError(f"„{label}” este între {low} și {high}.")
        if number != value(name):
            changes[label] = [str(value(name)), str(number)]
            stored[name] = number
    if changes:
        SecuritySetting.put(KEY, stored)
    return changes


class PasswordLength(MinimumLengthValidator):
    """Lungimea minima a parolei, dupa regula aleasa de administrator."""

    def validate(self, password, user=None):
        self.min_length = value("min_password")
        return super().validate(password, user)

    def get_help_text(self):
        self.min_length = value("min_password")
        return super().get_help_text()
