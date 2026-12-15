"""Akfa ERP — Django sozlamalari.

Barcha maxfiy qiymatlar .env faylidan o'qiladi (namuna: .env.example).
"""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env(key, default=None):
    return os.environ.get(key, default)


def env_bool(key, default=False):
    return str(env(key, default)).lower() in ("1", "true", "yes", "on")


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-me-0123456789abcdef")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # 3rd party
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    "django_filters",
    # local
    "apps.core",
    "apps.accounts",
    "apps.crm",
    "apps.production",
    "apps.warehouse",
    "apps.orders",
    "apps.sales",
    "apps.finance",
    "apps.hr",
    "apps.dashboard",
    "apps.billing",
    "apps.ai",
]

MIDDLEWARE = [
    "apps.core.compression.CompressMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",  # Accept-Language: tizim xabarlari tanlangan tilda (uz / ru)
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.core.tenancy.TenantMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --- Ma'lumotlar bazasi: PostgreSQL (asosiy) | MySQL (PythonAnywhere bepul tarifi) | SQLite (testlar) ---
DB_ENGINE = env("DB_ENGINE", "postgres")
if DB_ENGINE == "sqlite":
    DATABASES = {
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3",
                    # yozadigan so'rovlar navbat bilan kutadi ("database is locked" xatosi o'rniga)
                    "OPTIONS": {"timeout": 20, "transaction_mode": "IMMEDIATE"}}
    }
elif DB_ENGINE == "mysql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": env("DB_NAME"),
            "USER": env("DB_USER"),
            "PASSWORD": env("DB_PASSWORD", ""),
            "HOST": env("DB_HOST"),
            "PORT": env("DB_PORT", "3306"),
            "OPTIONS": {"charset": "utf8mb4", "init_command": "SET sql_mode='STRICT_TRANS_TABLES'"},
            "CONN_MAX_AGE": 60,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("DB_NAME", "akfa_erp"),
            "USER": env("DB_USER", "postgres"),
            "PASSWORD": env("DB_PASSWORD", ""),
            "HOST": env("DB_HOST", "localhost"),
            "PORT": env("DB_PORT", "5432"),
            "CONN_MAX_AGE": 60,
        }
    }

AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = ["apps.accounts.limits.LimitedBackend"]  # parolni terib ko'rishdan himoya

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
]

LANGUAGE_CODE = "uz"
LANGUAGES = [("uz", "O'zbek"), ("ru", "Русский")]
TIME_ZONE = "Asia/Tashkent"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# React build (frontend/dist) — production'da Django o'zi beradi (bitta domen, CORS kerak emas)
FRONTEND_DIST = Path(env("FRONTEND_DIST", BASE_DIR.parent / "frontend" / "dist"))
DOWNLOADS_DIR = Path(env("DOWNLOADS_DIR", BASE_DIR / "downloads"))
MOBILE_CONFIG = BASE_DIR.parent / "mobile-config.json"  # ilova versiyasi va server manzili (repoda)  # mobil ilova APK fayllari

# HTTPS orqasida (PythonAnywhere, nginx) ishlash
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
    if SECRET_KEY.startswith("dev-only"):
        raise RuntimeError("Production'da DJANGO_SECRET_KEY ni .env da o'rnating")
# Yuklangan fayllar faqat muddatli imzoli havola bilan ochiladi (apps/core/files.py)
STORAGES = {
    "default": {"BACKEND": "apps.core.files.SignedMediaStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["apps.accounts.permissions.ModulePermission"],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": None,
    "COERCE_DECIMAL_TO_STRING": True,
    "EXCEPTION_HANDLER": "apps.core.exceptions.erp_exception_handler",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=8),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=14),
    "ROTATE_REFRESH_TOKENS": True,
    "UPDATE_LAST_LOGIN": True,
}

CORS_ALLOWED_ORIGINS = [o.strip() for o in env("CORS_ALLOWED_ORIGINS", "http://localhost:5173").split(",") if o.strip()]


# Obuna to'lovlari (Payme / Click) — kalitlar bo'lmasa "hali ulanmagan", mijoz bank o'tkazmasi bilan to'laydi
PAYME_MERCHANT_ID = env("PAYME_MERCHANT_ID", "")
PAYME_KEY = env("PAYME_KEY", "")
CLICK_SERVICE_ID = env("CLICK_SERVICE_ID", "")
CLICK_MERCHANT_ID = env("CLICK_MERCHANT_ID", "")
CLICK_SECRET_KEY = env("CLICK_SECRET_KEY", "")
# Bank o'tkazmasi uchun rekvizitlar (kompaniya "Kompaniya tarifi" bo'limida ko'radi). Qatorlar orasida \n: "MCHJ ...\nH/r ...\nMFO ..."
BILLING_BANK_DETAILS = env("BILLING_BANK_DETAILS", "").replace(r"\n", chr(10))

# AI yordamchi: har kompaniya o'z Claude kalitini ulaydi (AI → Sarf va sozlamalar). Platforma kaliti yo'q.
AI_MAX_TOOL_CALLS = int(env("AI_MAX_TOOL_CALLS", "8"))  # bitta javobda vositalar chaqiruvi
AI_TIMEOUT = float(env("AI_TIMEOUT", "60"))  # bitta model chaqiruvi, soniya
AI_EFFORT = env("AI_EFFORT", "low")  # low — tez va arzon; murakkab hisobotlar uchun medium
AI_CLIENT_FACTORY = env("AI_CLIENT_FACTORY", "")  # testlar va QA uchun soxta mijoz (modul.funksiya)
