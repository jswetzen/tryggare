import os
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env_file = os.getenv("ENV_FILE")
if env_file:
    load_dotenv(env_file)
else:
    load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv("SECRET_KEY", "insecure-change-me")
DEBUG = os.getenv("DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = [host for host in os.getenv("ALLOWED_HOSTS", "*").split(",") if host]
# Add testserver for Django test client
if not ALLOWED_HOSTS or ALLOWED_HOSTS == ["*"]:
    ALLOWED_HOSTS = ["*"]
else:
    ALLOWED_HOSTS.append("testserver")

INSTALLED_APPS = [
    # Replaces "django.contrib.admin": installs TryggareAdminSite (branding
    # + app ordering) as the site behind django.contrib.admin.site.
    "config.admin.TryggareAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "django_filters",
    "channels",
    "accounts",
    "families",
    "events",
    "checkins",
    "printing",
    "imports",
    "reports",
    "demo",
    "notifications",
    "registrations",
    "mailouts",
    "assistant",
    "feature_requests",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # Serve static files
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",  # i18n language detection
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            BASE_DIR / "templates",
            BASE_DIR / "staticfiles",  # For SPA index.html
        ],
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

ASGI_APPLICATION = "config.asgi.application"
WSGI_APPLICATION = "config.wsgi.application"


def _database_config():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        # Default to SQLite if no DATABASE_URL is set
        # Tests should use config.settings.test which overrides this
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }

    parsed = urlparse(database_url)
    if parsed.scheme.startswith("postgres"):
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": parsed.path.lstrip("/"),
            "USER": parsed.username,
            "PASSWORD": parsed.password,
            "HOST": parsed.hostname,
            "PORT": parsed.port or "5432",
        }

    raise ValueError("Unsupported DATABASE_URL scheme")


databases_default = _database_config()
DATABASES = {"default": databases_default}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en"
LANGUAGES = [
    ("en", "English"),
    ("sv", "Swedish"),
]
LOCALE_PATHS = [BASE_DIR / "locale"]
# Swedish wall-clock time, decided 2026-10-01. This used to be "UTC", and the
# Django admin is where that hurt: admin DateTimeFields are interpreted in
# TIME_ZONE, so a coordinator who typed 23:59 as an event's registration close
# got 23:59Z stored, i.e. 01:59 the next morning (CEST) or 00:59 (CET) in
# Sweden, and the sign-up form closed two hours late. USE_TZ stays True and
# every datetime column is timezone-aware, so there is NO data migration: the
# stored instants do not change, only how they are rendered and how new admin
# input is read. Consequence to audit BEFORE deploying: production rows that
# coordinators entered under the UTC regime hold their typed wall-clock as UTC
# and will now display 1-2 h later than what was typed (23:59 shows as 01:59).
# That is a correction of what they meant, not a regression, but check the
# registration_opens_at / registration_closes_at and session times of live
# events and fix any that are due to close or start soon.
#
# Side effect worth knowing: Django exports TIME_ZONE to the process
# environment (os.environ["TZ"] + time.tzset()) at settings load, so anything
# using local time follows it, including APScheduler's cron triggers that
# default to the system zone. The daily GDPR retention job in families/apps.py
# therefore moves from 03:00 UTC to 03:00 Europe/Stockholm, which is intended
# (a night-time sweep in the organisers' own night, not 04:00-05:00 local).
TIME_ZONE = "Europe/Stockholm"
USE_I18N = True
USE_L10N = True
USE_TZ = True

STATIC_URL = "/"  # Serve static files from root (/_app/, /admin/, etc.)
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"  # User-uploaded files (different from static)

# WhiteNoise configuration for static files
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.AdminUser"

CORS_ALLOWED_ORIGINS = [
    host for host in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if host
]
CORS_ALLOW_CREDENTIALS = True  # Allow cookies in cross-origin requests
CSRF_TRUSTED_ORIGINS = [
    host for host in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if host
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    # Deliberately left as the *floor*, not the policy. Since increment 1.5a
    # every real endpoint names a DjangoModelPermissions-based class of its own
    # (config/permissions.py), so this default only ever applies to a view that
    # forgot to — and "authenticated" is the safest thing for a forgotten view
    # to be. Raising it to a model-permission class here would fail obscurely on
    # any view without a queryset; lowering it to AllowAny would make the next
    # forgotten view public.
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "10/minute",  # Anonymous users
        "user": "100/minute",  # Authenticated users
        "login": "5/minute",  # Login attempts
        # Deliberately loose, not the initially-considered 3/hour: on-site
        # bulk registration by one youth leader on shared venue wifi is a
        # normal workload for this product (see registrations/views.py).
        # Dedup + resend-cooldown on (event, contact_email) is the actual
        # abuse control, not this per-IP cap.
        "registration_submit": "30/hour",
        "registration_payment_status": "20/hour",
        # Live-typing validation while filling the form — looser than the
        # submit rate itself since one guardian may retype a code a few
        # times, but still bounded (this is also the only place an
        # unauthenticated caller can probe for valid promo codes).
        "registration_validate_promo_code": "60/hour",
        # Deliberately tighter than qr_info's own generic unscoped "anon"
        # rate: revealing allergy/emergency-medical text is a rarer, more
        # sensitive action than loading the page. Per-IP, so a busy shared-
        # venue-wifi pickup point could plausibly bump into this — revisit
        # if that turns out to be a problem in practice.
        "qr_safety_info_reveal": "20/hour",
        # Per-user counterpart: AnonRateThrottle (the scope above) is a
        # no-op for authenticated requests, and every real reveal is made
        # by a logged-in volunteer/coordinator, so without this the reveal
        # endpoint was unthrottled in practice for the accounts that
        # actually use it. Looser than the anon rate because it's a known,
        # attributable account rather than an arbitrary IP, and a real
        # check-in-desk burst (a queue of families arriving at once) is a
        # legitimate high-frequency workload — see
        # families/qr_views.py::QRSafetyInfoRevealUserThrottle for the full
        # reasoning behind the number.
        "qr_safety_info_reveal_user": "100/hour",
    },
}

# GDPR / data-protection settings
#
# Tryggare is self-hosted: each operator is the data controller and is
# responsible for filling in these values (privacy page and DSAR responses
# read them). Defaults are intentionally empty so an unconfigured deployment
# is obviously unconfigured rather than silently wrong.
#
# Retention is enforced by the `anonymize_expired_data` management command,
# which runs automatically once a day (see families/apps.py's in-app
# apscheduler job) — no operator cron needed. It anonymises PII on families
# that have been inactive (see families/retention.py) for longer than
# DATA_RETENTION_DAYS, keeping rows/timestamps for safeguarding/aggregate
# integrity. Audit logs grow forever unless pruned with --include-audit-logs
# (the scheduled run passes this flag).
DATA_RETENTION_DAYS = int(os.getenv("DATA_RETENTION_DAYS", "1095"))  # 3 years
AUDIT_LOG_RETENTION_DAYS = int(os.getenv("AUDIT_LOG_RETENTION_DAYS", "1095"))
# Import runs keep the whole source file and log lines with names. Past this
# age the same daily job strips them and keeps the counts.
IMPORT_RUN_RETENTION_DAYS = int(
    os.getenv("IMPORT_RUN_RETENTION_DAYS", str(DATA_RETENTION_DAYS))
)

# Event assistant chats can hold personal data: short retention, pruned by the same daily job.
ASSISTANT_RETENTION_DAYS = int(os.getenv("ASSISTANT_RETENTION_DAYS", "30"))
ASSISTANT_RUNS_PER_HOUR = int(os.getenv("ASSISTANT_RUNS_PER_HOUR", "20"))

DATA_CONTROLLER_NAME = os.getenv("DATA_CONTROLLER_NAME", "")
DATA_CONTROLLER_CONTACT_EMAIL = os.getenv("DATA_CONTROLLER_CONTACT_EMAIL", "")
DATA_CONTROLLER_URL = os.getenv("DATA_CONTROLLER_URL", "")
PRIVACY_POLICY_URL = os.getenv("PRIVACY_POLICY_URL", "")

# Swish/Bankgiro payee config (registrations/swish.py). Single-tenant,
# per-deployment — one congregation, one number each — matching the
# DATA_CONTROLLER_* pattern above rather than a DB-configurable multi-tenant
# field. Blank-safe: a deployment with no Swish number configured simply
# omits swish_url/swish_qr_data_url from payment instructions (Bankgiro-only).
SWISH_PAYEE_NUMBER = os.getenv("SWISH_PAYEE_NUMBER", "")
BANKGIRO_NUMBER = os.getenv("BANKGIRO_NUMBER", "")

# Version tag for the health-data consent notice shown at registration
# (Art. 9(2)(a)). Bump this whenever the notice text changes — existing
# consent records keep the version they were granted under (grandfathered);
# only new registrations see the new text. See Child.health_consent_notice_version.
HEALTH_CONSENT_NOTICE_VERSION = os.getenv("HEALTH_CONSENT_NOTICE_VERSION", "v2-2026-07")

# Demo mode also gates the notifications NullProvider fallback (see
# notifications/providers.py) — kept as a proper setting rather than a
# scattered os.getenv so it's overridable in tests. demo/apps.py's own
# scheduler still reads the env var directly; this doesn't replace that.
DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() == "true"

# Email sending (see notifications/providers.py). Deliberately optional —
# leaving EMAIL_HOST unset is a supported "no email" deployment mode (e.g.
# the public demo instance), not a misconfiguration. EMAIL_PROVIDER selects
# the implementation; "smtp" is the only one that exists today.
EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "smtp")
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "true").lower() == "true"
# Must stay below registrations.views.STALE_RESERVATION_AGE: a hung SMTP call
# would otherwise let a retry reclaim the idempotency key mid-request.
EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "15"))
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "")

# Escape hatch for NotificationsConfig.ready()'s startup check (see
# notifications/apps.py): when DEMO_MODE is off and EMAIL_HOST is unset,
# that's treated as a misconfigured production deployment and refused at
# startup. Setting this to true is a deliberate operator acknowledgement —
# "yes, I really am running this deployment without email" — that boots
# normally but still logs a loud warning. Never default this to true
# anywhere; it must be a conscious choice per deployment.
EMAIL_DISABLED_ACK = os.getenv("EMAIL_DISABLED_ACK", "false").lower() == "true"

# Base URL of the SvelteKit frontend, used to build links sent by email (e.g.
# the registration verification link) — these must resolve to the frontend's
# real routes even though the Django backend is on a different origin in dev
# (localhost:5173 vs :8000); in prod-like/production a single container
# serves both, so this is normally the same origin as the API.
FRONTEND_BASE_URL = os.getenv("FRONTEND_BASE_URL", "http://localhost:5173")

# Send-budget circuit breaker (see notifications/providers.py::SmtpProvider.send()).
# A burst from one feature (e.g. self-serve registration) must not exhaust the
# shared transactional channel that other features (consent-renewal mail) also
# depend on. Default cap is well under Simply.com's ~300msg/4h auto-suspend
# threshold, leaving headroom for other senders sharing the same window.
EMAIL_SEND_BUDGET_MAX = int(os.getenv("EMAIL_SEND_BUDGET_MAX", "200"))
EMAIL_SEND_BUDGET_WINDOW_HOURS = int(os.getenv("EMAIL_SEND_BUDGET_WINDOW_HOURS", "4"))

# Mailouts (see notifications/bulk.py). Off until the server they go through is
# declared to allow bulk mail; many relays forbid it. Without a
# MAILOUT_EMAIL_HOST they use the EMAIL_* server above.
EMAIL_ALLOWS_BULK = os.getenv("EMAIL_ALLOWS_BULK", "false").lower() == "true"
MAILOUT_EMAIL_HOST = os.getenv("MAILOUT_EMAIL_HOST", "")
MAILOUT_EMAIL_PORT = int(os.getenv("MAILOUT_EMAIL_PORT") or "587")
MAILOUT_EMAIL_HOST_USER = os.getenv("MAILOUT_EMAIL_HOST_USER", "")
MAILOUT_EMAIL_HOST_PASSWORD = os.getenv("MAILOUT_EMAIL_HOST_PASSWORD", "")
MAILOUT_EMAIL_USE_TLS = os.getenv("MAILOUT_EMAIL_USE_TLS", "true").lower() == "true"
MAILOUT_FROM_EMAIL = os.getenv("MAILOUT_FROM_EMAIL", "")
MAILOUT_EMAIL_ALLOWS_BULK = (
    os.getenv("MAILOUT_EMAIL_ALLOWS_BULK", "false").lower() == "true"
)
# Extra headers the relay needs, as "Name: value; Name: value". Lettermint picks
# its bulk route with "X-Lettermint-Route: broadcast".
MAILOUT_EMAIL_HEADERS = {
    name.strip(): value.strip()
    for name, _sep, value in (
        part.partition(":")
        for part in os.getenv("MAILOUT_EMAIL_HEADERS", "").split(";")
    )
    if name.strip()
}
# Their own limit, so that a mailout cannot use up the registration mail's.
MAILOUT_SEND_LIMIT_MAX = int(os.getenv("MAILOUT_SEND_LIMIT_MAX") or "200")
MAILOUT_SEND_LIMIT_WINDOW_HOURS = int(
    os.getenv("MAILOUT_SEND_LIMIT_WINDOW_HOURS") or "4"
)

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [os.getenv("VALKEY_URL", "redis://valkey:6379/0")],
        },
    }
}

# Session and CSRF cookie settings
SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
SESSION_COOKIE_SAMESITE = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")
SESSION_COOKIE_HTTPONLY = True  # Prevent JavaScript access to session cookie

CSRF_COOKIE_SECURE = os.getenv("CSRF_COOKIE_SECURE", "false").lower() == "true"
CSRF_COOKIE_SAMESITE = os.getenv("CSRF_COOKIE_SAMESITE", "Lax")
CSRF_COOKIE_HTTPONLY = False  # Allow JavaScript to read CSRF token
CSRF_USE_SESSIONS = False  # Use cookie-based CSRF tokens
CSRF_COOKIE_NAME = "csrftoken"

# The Django test runner. See config/test_runner.py: it reseeds the three role
# groups after the test database is set up, because a TransactionTestCase flush
# deletes what accounts/migrations/0003_seed_roles created and --keepdb then
# carries the groupless database into every later run.
TEST_RUNNER = "config.test_runner.RoleSeedingTestRunner"
