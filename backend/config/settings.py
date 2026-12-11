"""
InternConnect API settings.

Every secret and environment-specific value comes from environment variables
(see backend/.env.example). Nothing sensitive is hard-coded.
"""
from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    CSRF_TRUSTED_ORIGINS=(list, []),
    CORS_ALLOWED_ORIGINS=(list, []),
    FRONTEND_ORIGINS=(list, []),
)
environ.Env.read_env(BASE_DIR / ".env", overwrite=False)

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
TESTING = False  # set by tests/settings override

ALLOWED_HOSTS = env("ALLOWED_HOSTS")
# Render / Railway inject their public hostname; accept it automatically.
for _var in ("RENDER_EXTERNAL_HOSTNAME", "RAILWAY_PUBLIC_DOMAIN"):
    _host = env(_var, default="")
    if _host:
        ALLOWED_HOSTS.append(_host)

# Public URL of the React app (used in emails: verification, password reset, notifications).
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:5173").rstrip("/")
# Browser origins allowed to call the API with credentials (the Vercel domain(s)).
FRONTEND_ORIGINS = env("FRONTEND_ORIGINS") or [FRONTEND_URL]
# The frontend proxies /api through its own domain (Vercel rewrites), and some proxies keep the
# browser's Host header - accept the frontend's own hostnames too.
from urllib.parse import urlparse as _urlparse  # noqa: E402

for _origin in [*FRONTEND_ORIGINS, FRONTEND_URL]:
    _h = _urlparse(_origin).hostname
    if _h and _h not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_h)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    # third party
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "axes",
    # local
    "core",
    "accounts",
    "internships",
    "students",
    "companies",
    "applications",
    "interviews",
    "notifications",
    "adminpanel",
]

MIDDLEWARE = [
    "core.middleware.HealthCheckMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.APISecurityHeadersMiddleware",
    "axes.middleware.AxesMiddleware",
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
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgres://internconnect:internconnect@127.0.0.1:5432/internconnect",
    )
}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
# Not ATOMIC_REQUESTS: DRF rolls back the request transaction on any API error, which
# would also roll back security counters (failed-login records, OTP attempt counts).
# Multi-step writes use explicit transaction.atomic() blocks in the service layer.
DATABASES["default"]["ATOMIC_REQUESTS"] = False
if env.bool("DB_SSL_REQUIRE", default=False):
    DATABASES["default"].setdefault("OPTIONS", {})["sslmode"] = "require"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------- static & uploaded files
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"  # Django admin assets, served by WhiteNoise
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", default=str(BASE_DIR / "media")))
PRIVATE_MEDIA_ROOT = Path(env("PRIVATE_MEDIA_ROOT", default=str(BASE_DIR / "private_media")))

# Render/Railway containers have ephemeral disks: files saved there vanish on every deploy. In
# production, store uploads in S3-compatible object storage; Cloudflare R2 is the documented choice
# (private bucket, see docs/cloudflare.md). The AWS_* values are read even while USE_S3 is off so
# `manage.py check_storage` can test the bucket before it is switched on.
USE_S3 = env.bool("USE_S3", default=False)
AWS_STORAGE_BUCKET_NAME = env("AWS_STORAGE_BUCKET_NAME", default="")
AWS_ACCESS_KEY_ID = env("AWS_ACCESS_KEY_ID", default="")
AWS_SECRET_ACCESS_KEY = env("AWS_SECRET_ACCESS_KEY", default="")
AWS_S3_ENDPOINT_URL = env("AWS_S3_ENDPOINT_URL", default="") or None  # https://<ACCOUNT_ID>.r2.cloudflarestorage.com
# R2 uses the region name "auto".
AWS_S3_REGION_NAME = env("AWS_S3_REGION_NAME", default="") or (
    "auto" if AWS_S3_ENDPOINT_URL and "r2.cloudflarestorage.com" in AWS_S3_ENDPOINT_URL else None)
AWS_DEFAULT_ACL = None  # R2 has no ACLs; the bucket stays private
AWS_QUERYSTRING_AUTH = True  # public images get short-lived signed URLs; private files get none at all
AWS_QUERYSTRING_EXPIRE = env.int("AWS_QUERYSTRING_EXPIRE", default=3600)
AWS_S3_FILE_OVERWRITE = False
AWS_S3_SIGNATURE_VERSION = "s3v4"
AWS_S3_MAX_MEMORY_SIZE = 2 * 1024 * 1024
if USE_S3:
    _missing = [k for k in ("AWS_STORAGE_BUCKET_NAME", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
                if not globals()[k]]
    if _missing:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured(f"USE_S3=True but {', '.join(_missing)} is not set. Set it in the "
                                   "Render environment, or set USE_S3=False until the bucket is ready.")
    from botocore.config import Config as _BotoConfig
    # Only send checksums when the API requires them: keeps uploads compatible with every
    # S3-compatible service, including R2.
    AWS_S3_CLIENT_CONFIG = _BotoConfig(signature_version="s3v4", request_checksum_calculation="when_required",
                                       response_checksum_validation="when_required",
                                       connect_timeout=5, read_timeout=30, retries={"max_attempts": 3})
    DEFAULT_STORAGE = {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": {"location": "public"}}
else:
    DEFAULT_STORAGE = {"BACKEND": "django.core.files.storage.FileSystemStorage"}

STORAGES = {
    "default": DEFAULT_STORAGE,
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if not DEBUG
        else "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}
WHITENOISE_MANIFEST_STRICT = False
# Serve public uploads from the API when not using S3 (e.g. on a Render persistent disk).
SERVE_MEDIA = env.bool("SERVE_MEDIA", default=not USE_S3)

FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
MAX_RESUME_SIZE = 4 * 1024 * 1024  # keep below proxy body limits
MAX_IMAGE_SIZE = 2 * 1024 * 1024
MAX_PHOTO_SIZE = 8 * 1024 * 1024  # gallery photos straight from a phone; re-encoded on upload
MAX_DOCUMENT_SIZE = 4 * 1024 * 1024

# ---------------------------------------------------------------- REST framework & JWT
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "core.pagination.StandardPagination",
    "PAGE_SIZE": 12,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("THROTTLE_ANON", default="300/min"),
        "user": env("THROTTLE_USER", default="600/min"),
        "auth": env("THROTTLE_AUTH", default="20/min"),
        "otp": env("THROTTLE_OTP", default="6/min"),
        "geo": env("THROTTLE_GEO", default="30/min"),
        "contribution": env("THROTTLE_CONTRIBUTION", default="10/hour"),
    },
    "NUM_PROXIES": env.int("NUM_PROXIES", default=None),
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "core.exceptions.api_exception_handler",
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env.int("JWT_ACCESS_MINUTES", default=15)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env.int("JWT_REFRESH_DAYS", default=14)),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "SIGNING_KEY": env("JWT_SIGNING_KEY", default=SECRET_KEY),
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}
# Refresh token cookie. Use SameSite=Lax when the frontend proxies /api through
# Vercel (same origin, recommended). Use None only for direct cross-origin calls.
REFRESH_COOKIE_NAME = "ic_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth/"
REFRESH_COOKIE_SAMESITE = env("REFRESH_COOKIE_SAMESITE", default="Lax")
REFRESH_COOKIE_SECURE = env.bool("REFRESH_COOKIE_SECURE", default=not DEBUG)

# ---------------------------------------------------------------- CORS / CSRF
CORS_ALLOWED_ORIGINS = env("CORS_ALLOWED_ORIGINS") or FRONTEND_ORIGINS
CORS_ALLOW_CREDENTIALS = True
CORS_URLS_REGEX = r"^/api/.*$"
CORS_ALLOW_HEADERS = ["accept", "authorization", "content-type", "x-requested-with", "x-csrftoken"]
CORS_EXPOSE_HEADERS = ["content-disposition"]
CORS_PREFLIGHT_MAX_AGE = 3600
CSRF_TRUSTED_ORIGINS = env("CSRF_TRUSTED_ORIGINS") or FRONTEND_ORIGINS

# ---------------------------------------------------------------- login security
AXES_FAILURE_LIMIT = env.int("AXES_FAILURE_LIMIT", default=5)
AXES_COOLOFF_TIME = env.int("AXES_COOLOFF_HOURS", default=1)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_IPWARE_PROXY_COUNT = env.int("NUM_PROXIES", default=0)
AXES_IPWARE_META_PRECEDENCE_ORDER = ["HTTP_X_FORWARDED_FOR", "REMOTE_ADDR"]
AXES_LOCKOUT_CALLABLE = "accounts.api.lockout_response"
AXES_USERNAME_CALLABLE = "accounts.api.axes_username"

# Email verification policy: "mandatory" blocks sign-in until the email link is clicked.
EMAIL_VERIFICATION = env("EMAIL_VERIFICATION", default="mandatory")
EMAIL_VERIFICATION_MAX_AGE = 60 * 60 * 48

# ---------------------------------------------------------------- Google sign-in
GOOGLE_OAUTH_CLIENT_ID = env("GOOGLE_OAUTH_CLIENT_ID", default="")

# OpenStreetMap Overpass API used by `manage.py import_osm_places` (real offices for the map).
# GeoNames dump folder for the India places import (import_india_places).
GEONAMES_URL = env("GEONAMES_URL", default="https://download.geonames.org/export/dump/")
# Several servers may be listed (comma separated): the import falls back to the next one when one is busy.
OVERPASS_URL = env("OVERPASS_URL", default="https://overpass.private.coffee/api/interpreter,https://overpass-api.de/api/interpreter,https://overpass.kumi.systems/api/interpreter")
# Place search (Photon-compatible) and routing (OSRM-compatible; {mode} = car|bike|foot, {coords} = lng,lat;lng,lat).
# Cloudflare Turnstile bot checks (signup, login after failures, password reset, OTP, reviews).
TURNSTILE_SITE_KEY = env("TURNSTILE_SITE_KEY", default="")
TURNSTILE_SECRET_KEY = env("TURNSTILE_SECRET_KEY", default="")
TURNSTILE_LOGIN_AFTER_FAILURES = env.int("TURNSTILE_LOGIN_AFTER_FAILURES", default=2)
# Extra hostnames a Turnstile token may come from (the FRONTEND_ORIGINS hosts are always allowed),
# e.g. a Vercel preview URL you test on. Must also be listed in the widget's Cloudflare settings.
TURNSTILE_ALLOWED_HOSTNAMES = env.list("TURNSTILE_ALLOWED_HOSTNAMES", default=[])
GEOCODER_URL = env("GEOCODER_URL", default="https://photon.komoot.io/api/")
REVERSE_GEOCODER_URL = env("REVERSE_GEOCODER_URL", default="https://photon.komoot.io/reverse")
# Area outlines (city / town / village boundaries) from OpenStreetMap Nominatim; cached for 30 days.
BOUNDARY_URL = env("BOUNDARY_URL", default="https://nominatim.openstreetmap.org")
# Village borders (Survey of India) as one PMTiles file, read with HTTP range requests; built by the
# "Survey of India borders" GitHub Action. Empty turns the village layer off.
VILLAGE_TILES_URL = env("VILLAGE_TILES_URL", default="https://github.com/Omsoni18/Internconnect/releases/download/soi-villages/villages.pmtiles")
# "lat,lng" that search results lean toward when the user hasn't shared a location (Gujarat).
GEOCODER_BIAS = env("GEOCODER_BIAS", default="22.6,72.6")
# Optional: server-side Google Maps Platform key with only the Routes API enabled. Turns on
# bus/metro/train directions ("Transit" tab). Never exposed to browsers.
ROUTER_URL = env("ROUTER_URL", default="https://routing.openstreetmap.de/routed-{mode}/route/v1/driving/{coords}")
# Weather and air quality on the map (Open-Meteo, no key). Off by default: Open-Meteo's free API is for
# non-commercial use; a commercial site needs their paid plan (set WEATHER_URL / AIR_QUALITY_URL to the
# customer URLs) or a self-hosted Open-Meteo.
WEATHER_ENABLED = env.bool("WEATHER_ENABLED", default=False)
WEATHER_URL = env("WEATHER_URL", default="https://api.open-meteo.com/v1/forecast")
AIR_QUALITY_URL = env("AIR_QUALITY_URL", default="https://air-quality-api.open-meteo.com/v1/air-quality")

# ---------------------------------------------------------------- phone OTP / SMS
SMS_BACKEND = env("SMS_BACKEND", default="accounts.sms.TwilioSMSBackend")
TWILIO_ACCOUNT_SID = env("TWILIO_ACCOUNT_SID", default="")
TWILIO_AUTH_TOKEN = env("TWILIO_AUTH_TOKEN", default="")
TWILIO_FROM_NUMBER = env("TWILIO_FROM_NUMBER", default="")
TWILIO_MESSAGING_SERVICE_SID = env("TWILIO_MESSAGING_SERVICE_SID", default="")
MSG91_AUTH_KEY = env("MSG91_AUTH_KEY", default="")
MSG91_TEMPLATE_ID = env("MSG91_TEMPLATE_ID", default="")
PHONE_LOGIN_ENABLED = env.bool("PHONE_LOGIN_ENABLED", default=True)
OTP_LENGTH = 6
OTP_TTL_SECONDS = env.int("OTP_TTL_SECONDS", default=300)
OTP_MAX_ATTEMPTS = 5
OTP_SEND_LIMIT_PER_HOUR = env.int("OTP_SEND_LIMIT_PER_HOUR", default=5)
OTP_RESEND_COOLDOWN_SECONDS = 45

# ---------------------------------------------------------------- email
# BREVO_API_KEY switches email to Brevo's HTTPS API (works where SMTP ports are blocked,
# e.g. Render's free plan). Otherwise SMTP with the EMAIL_* settings below.
BREVO_API_KEY = env("BREVO_API_KEY", default="")
EMAIL_BACKEND = env("EMAIL_BACKEND", default="core.email_backends.BrevoAPIBackend" if BREVO_API_KEY
                    else "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_FILE_PATH = env("EMAIL_FILE_PATH", default=str(BASE_DIR / "sent_emails"))
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="InternConnect <no-reply@internconnect.in>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL

CACHES = {"default": env.cache("CACHE_URL", default="locmemcache://internconnect")}

# ---------------------------------------------------------------- security headers
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
USE_X_FORWARDED_HOST = env.bool("USE_X_FORWARDED_HOST", default=False)

if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
    SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=60 * 60 * 24 * 365)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
    "loggers": {
        "django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "axes": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}
