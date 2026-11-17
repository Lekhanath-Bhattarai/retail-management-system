"""
Django settings for the Retail Management System.

Secrets and machine-specific values are read from the .env file in the
project root. See .env.example for the list of required variables.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load variables from .env into the environment.
load_dotenv(BASE_DIR / ".env")


def env(name, default=None, required=False):
    """Read a setting from the environment, failing loudly if a required one is missing."""
    value = os.environ.get(name, default)
    if required and not value:
        raise ImproperlyConfigured(f"Missing required environment variable: {name}")
    return value


# --- Security ---------------------------------------------------------------

SECRET_KEY = env("DJANGO_SECRET_KEY", required=True)

# Safe default: DEBUG is off unless .env explicitly turns it on.
DEBUG = env("DJANGO_DEBUG", "False").lower() == "true"

ALLOWED_HOSTS = [
    host.strip()
    for host in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]

# Phones on the shop Wi-Fi (D18). The desktop app sets this when
# "mobile_access" is on in rms_launcher.json; the server then also answers on
# this PC's network addresses.
MOBILE_ACCESS = env("RMS_MOBILE_ACCESS", "0") == "1"
if MOBILE_ACCESS:
    from core.network import lan_addresses, local_name

    ALLOWED_HOSTS += lan_addresses() + [name for name in [local_name()] if name]

# https for phones (D22), set by the launcher: the port (0 = off) and the folder
# holding the shop certificate that phones install once.
HTTPS_PORT = int(env("RMS_HTTPS_PORT", "0") or 0) if MOBILE_ACCESS else 0
HTTP_PORT = int(env("RMS_HTTP_PORT", "0") or 0)
TLS_DIR = env("RMS_TLS_DIR", "")

# Backups page (D32), set by the launcher, which makes every backup and restore:
# its main backup folder, the folder where the page and the launcher exchange
# requests and status, the extra folders the owner chose, and the recovery key
# for encrypted copies. Empty when the server was started without the launcher.
BACKUP_DIR = env("RMS_BACKUP_DIR", "")
BACKUP_CONTROL_DIR = env("RMS_BACKUP_CONTROL_DIR", "")
BACKUP_SETTINGS_FILE = env("RMS_BACKUP_SETTINGS", "")
BACKUP_KEY_FILE = env("RMS_BACKUP_KEY_FILE", "")


# --- Applications -----------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "inventory",
    "sales",
    "barcodes",
    # Keep last: its post_migrate hook syncs roles after all permissions exist.
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Serves /static/ (admin styles) under Waitress, where Django itself does not.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.middleware.AuditContextMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "core.middleware.PopupMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.https",
                "core.context_processors.shop",
                "core.context_processors.backups",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# --- Database (PostgreSQL) --------------------------------------------------

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("DB_NAME", required=True),
        "USER": env("DB_USER", required=True),
        "PASSWORD": env("DB_PASSWORD", required=True),
        "HOST": env("DB_HOST", "localhost"),
        "PORT": env("DB_PORT", "5432"),
        "OPTIONS": {
            "application_name": "rms",
            # A counter waiting more than 10 s for a lock gets a clear error
            # instead of hanging.
            "options": "-c lock_timeout=10000",
        },
    }
}


# --- Passwords --------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# --- Language and time ------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kathmandu"
USE_I18N = True
USE_TZ = True  # Stored in UTC in the database, displayed in Nepal time.


# --- Static files (CSS, JavaScript, images) ---------------------------------

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# static/css/app.css is the offline stylesheet built by scripts/build_css.ps1 (Mac: build_css.sh).
STATICFILES_DIRS = [BASE_DIR / "static"]


# --- Barcodes (barcodes app, see barcodes/conf.py) ---------------------------

# The shop this system is for; .env may override each value. Name: labels, top bar,
# bills, page titles. Address and phone: printed under the name on bills.
SHOP_NAME = env("SHOP_NAME", "Bishal Electronics and Hardware")
SHOP_ADDRESS = env("SHOP_ADDRESS", "Kageshwari, Bistagau")
SHOP_PHONE = env("SHOP_PHONE", "")
# The shop's PAN / VAT registration number. Not printed on the chalan (owner's request, D34).
SHOP_PAN = env("SHOP_PAN", "")
# Paper the bill prints on when a computer has not chosen yet (D46): "a4" (two copies on
# A4), "80" or "58" (one receipt on an 80 mm / 58 mm roll printer). Each counter can switch
# it next to the Print button; that choice is remembered on that computer.
BILL_PAPER = env("BILL_PAPER", "a4") if env("BILL_PAPER", "a4") in ("a4", "80", "58") else "a4"

BARCODES = {
    "PRODUCT_MODEL": "inventory.Product",
    "BARCODE_FIELD": "barcode",
    "CODE_FIELD": "sku",
    "NAME_FIELD": "name",
    "PRICE_FIELD": "selling_price",
    "BRAND_FIELD": "brand",
    "STOCK_FIELD": "current_stock",
    "SEARCH_FIELDS": ["name", "sku", "barcode", "brand", "model_number"],
    "ACTIVE_FILTER": {"is_active": True},
    "DETAIL_URL": "inventory:product_detail",
    "BACK_URL": "inventory:product_list",
    "SHOP_NAME": SHOP_NAME,
    "CURRENCY": "NPR",
    "CAN_MANAGE": "core.roles.can_manage_barcodes",
    # Former SKUs on printed labels still find their product (D17).
    "EXTRA_LOOKUP": "inventory.services.find_by_old_code",
}


# --- Sessions ---------------------------------------------------------------

# Counter PCs are shared: log out when the browser closes, and after 12 hours.
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_AGE = 12 * 60 * 60
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True

# `check --deploy` asks for https everywhere. Not here: the shop PC's own window and
# phones without the certificate use http on the shop LAN (D18), phones with it use
# https (D22). Secure-only cookies, an https redirect or HSTS would lock those out.
SILENCED_SYSTEM_CHECKS = ["security.W004", "security.W008", "security.W012", "security.W016"]


# --- Logging ----------------------------------------------------------------

LOG_DIR = Path(env("RMS_LOG_DIR", str(BASE_DIR / "logs")))
LOG_DIR.mkdir(parents=True, exist_ok=True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_DIR / "rms.log"),
            "maxBytes": 5 * 1024 * 1024,
            "backupCount": 5,  # at most about 30 MB, like the launcher logs
            "encoding": "utf-8",
            "formatter": "standard",
        },
    },
    "root": {"handlers": ["console", "file"], "level": "INFO"},
    "loggers": {
        "django.db.backends": {"level": "WARNING"},
    },
}


# --- Authentication Redirects -----------------------------------------------

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "inventory:dashboard"
LOGOUT_REDIRECT_URL = "login"


DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"