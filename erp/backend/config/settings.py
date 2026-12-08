"""Setari. Valorile sensibile vin doar din variabile de mediu."""
import os
from pathlib import Path

import dj_database_url

from .envfile import load_env

BASE_DIR = Path(__file__).resolve().parent.parent
if os.environ.get("ERP_ENV_FILE"):
    load_env(os.environ["ERP_ENV_FILE"])

DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError("Seteaza DJANGO_SECRET_KEY in productie.")
    SECRET_KEY = "doar-pentru-dezvoltare-locala"

ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("DJANGO_CSRF_ORIGINS", "").split(",") if o]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    # Nucleu
    "core",
    "accounts",
    "catalog",
    "partners",
    "documents",
    "stock",
    "settlements",
    # Module de business: un modul nou se adauga aici
    "purchasing",
    "reservations",
    "sales",
    "transfers",
    "inventory",
    "cash",
    "bank",
    "efactura",
    "printing",
    "sync1c",
    "insights",
    "assembly",
    "reconcile",
    "revaluation",
]

# e-Factura: fara aceste valori nu se trimite nimic. Nu exista adresa implicita.
EFACTURA_URL = os.environ.get("EFACTURA_URL", "")
EFACTURA_USERNAME = os.environ.get("EFACTURA_USERNAME", "")
EFACTURA_PASSWORD = os.environ.get("EFACTURA_PASSWORD", "")

# maib business: doar citire (conturi, solduri, extrase). Fara aceste valori nu se cere nimic de la banca.
MAIB_CLIENT_ID = os.environ.get("MAIB_CLIENT_ID", "")
MAIB_CLIENT_SECRET = os.environ.get("MAIB_CLIENT_SECRET", "")
MAIB_TEST = os.environ.get("MAIB_TEST", "0") == "1"

# 1C: fara ONEC_BASE_PATH nu se comanda nimic. Baza se alege explicit.
ONEC_BASE_PATH = os.environ.get("ONEC_BASE_PATH", "")
# Bazele intre care administratorul poate alege din interfata: „Nume|cale;Nume|cale”.
ONEC_BASES = os.environ.get("ONEC_BASES", "")
ONEC_USER = os.environ.get("ONEC_USER", "")
ONEC_PASSWORD = os.environ.get("ONEC_PASSWORD", "")
ONEC_PROGID = os.environ.get("ONEC_PROGID", "V77S.Application")
# La cate minute verifica agentul, doar citind, ce e nou in 1C. 0 = fara verificare automata.
ONEC_CHECK_MINUTES = int(os.environ.get("ONEC_CHECK_MINUTES", "60"))
ONEC_REVENUE_ACCOUNT = os.environ.get("ONEC_REVENUE_ACCOUNT", "")
ONEC_COST_ACCOUNT = os.environ.get("ONEC_COST_ACCOUNT", "")
ONEC_GOODS_ACCOUNT = os.environ.get("ONEC_GOODS_ACCOUNT", "")
# Contul pe care contabilul trece cheltuielile pe intrare (transport, vama) in „Дополнительные расходы”.
ONEC_RECEIPT_COST_ACCOUNT = os.environ.get("ONEC_RECEIPT_COST_ACCOUNT", "539.3")
# Factura in 1C, ca la cele introduse de mana: descrierea livrarii, transportatorul (codul din „Контрагенты”) si cine
# preda marfa (codul din „Сотрудники”). Codurile goale lasa campurile necompletate.
ONEC_SALE_DESCRIPTION = os.environ.get("ONEC_SALE_DESCRIPTION", "Marfa")
ONEC_CARRIER_CODE = os.environ.get("ONEC_CARRIER_CODE", "")
ONEC_HANDED_BY_CODE = os.environ.get("ONEC_HANDED_BY_CODE", "")

# Rezultatul ultimei copii zilnice, scris de deploy/backup.ps1.
ERP_BACKUP_STATUS = os.environ.get("ERP_BACKUP_STATUS", "")
ERP_BACKUP_COPY = os.environ.get("ERP_BACKUP_COPY", "")

# Conturi: sesiunea se inchide dupa ore fara activitate si oricum dupa un numar de zile.
ERP_SESSION_IDLE_HOURS = int(os.environ.get("ERP_SESSION_IDLE_HOURS", "12"))
ERP_SESSION_MAX_DAYS = int(os.environ.get("ERP_SESSION_MAX_DAYS", "30"))
ERP_LOCK_AFTER_FAILURES = int(os.environ.get("ERP_LOCK_AFTER_FAILURES", "5"))
ERP_LOCK_MINUTES = int(os.environ.get("ERP_LOCK_MINUTES", "15"))

# Versiunea si actualizarea din interfata. Pe server codul sta in <radacina>/releases/<versiune>/backend.
_RELEASE_DIR = BASE_DIR.parent
_ROOT = _RELEASE_DIR.parent.parent if _RELEASE_DIR.parent.name == "releases" else None
_VERSION_FILE = _RELEASE_DIR / "version.txt"
ERP_VERSION = _VERSION_FILE.read_text(encoding="ascii").strip() if _VERSION_FILE.is_file() else ""
ERP_UPDATE_DIR = os.environ.get("ERP_UPDATE_DIR", str(_ROOT / "incoming") if _ROOT else "")
ERP_UPDATE_STATUS = os.environ.get("ERP_UPDATE_STATUS", str(_ROOT / "update-status.json") if _ROOT else "")
ERP_RELEASE_PUBLIC_KEY = os.environ.get("ERP_RELEASE_PUBLIC_KEY", "")
# Certificatul autoritatii locale HTTPS (https-setup.ps1 il pune in radacina). Telefoanele il descarca din DM.
ERP_CERT_FILE = os.environ.get("ERP_CERT_FILE", str(_ROOT / "DM-certificat.crt") if _ROOT else "")
# Instalatorul DM pentru calculatoare: publish.ps1 il construieste si il pune in pachet, langa version.txt.
ERP_CLIENT_SETUP = os.environ.get("ERP_CLIENT_SETUP", str(_RELEASE_DIR / "client" / "DM-Setup.exe"))

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "core.middleware.CompressMiddleware",
    "accounts.middleware.TrafficMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [FRONTEND_DIST],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'dev.sqlite3'}", conn_max_age=60
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "accounts.policy.PasswordLength", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "ro"
TIME_ZONE = "Europe/Chisinau"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [FRONTEND_DIST] if FRONTEND_DIST.exists() else []
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Fisierele interfetei: comprimate la instalare; cele cu amprenta in nume raman un an in browser.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
WHITENOISE_IMMUTABLE_FILE_TEST = r"^.+-[0-9A-Za-z_-]{8,}\.\w+$"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["accounts.sessions.DeviceSessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["api.access.HasRole"],
    "DEFAULT_THROTTLE_RATES": {"login": "20/min", "login-user": "10/min", "deploy": "30/min"},
    "EXCEPTION_HANDLER": "core.api.exception_handler",
}

if not DEBUG:
    SECURE_SSL_REDIRECT = os.environ.get("DJANGO_SSL_REDIRECT", "1") == "1"
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = SECURE_SSL_REDIRECT
    CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT
    # Prin Caddy raspunsurile sunt HTTPS: browserul tine minte sa nu mai incerce HTTP. Portul 8000 ramane doar local.
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "31536000"))
