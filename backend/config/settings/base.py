"""
Base settings for the NovaCart E-Commerce Modular Monolith.
Shared across all environments (dev, test, production).
"""
from datetime import timedelta
from pathlib import Path
import environ

# BASE_DIR -> backend/
# ROOT_DIR -> E Commerce website/ (repository root where .env lives)
BASE_DIR = Path(__file__).resolve().parent.parent.parent
ROOT_DIR = BASE_DIR.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
)
env_file = ROOT_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(str(env_file))

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "testserver"])

# ==============================================================================
# APPLICATION DEFINITION (Modular Monolith Layout)
# ==============================================================================
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
]

LOCAL_APPS = [
    "common",
    "apps.users",
    "apps.catalog",
    "apps.cart",
    "apps.orders",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

AUTH_USER_MODEL = "users.User"

MIDDLEWARE = [
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",  # Must be placed before CommonMiddleware
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "common.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ==============================================================================
# DATABASE (PostgreSQL 16 + Connection Pooling & Timeout Guards)
# ==============================================================================
DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgres://ecommerce_user:ecommerce_pass@localhost:5433/ecommerce_db",
    )
}
PGBOUNCER_ENABLED = env.bool("PGBOUNCER_ENABLED", default=False)
if PGBOUNCER_ENABLED:
    # Transaction-mode PgBouncer pools connections externally
    DATABASES["default"]["CONN_MAX_AGE"] = 0
    DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True
else:
    # Reuse persistent DB connections for 60s to avoid TCP handshake overhead
    DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)

DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

POSTGRES_STATEMENT_TIMEOUT_MS = env.int("POSTGRES_STATEMENT_TIMEOUT_MS", default=15000)
POSTGRES_LOCK_TIMEOUT_MS = env.int("POSTGRES_LOCK_TIMEOUT_MS", default=5000)
DATABASES["default"].setdefault("OPTIONS", {})
DATABASES["default"]["OPTIONS"]["connect_timeout"] = env.int("POSTGRES_CONNECT_TIMEOUT", default=5)
if not PGBOUNCER_ENABLED:
    DATABASES["default"]["OPTIONS"]["options"] = (
        f"-c statement_timeout={POSTGRES_STATEMENT_TIMEOUT_MS} "
        f"-c lock_timeout={POSTGRES_LOCK_TIMEOUT_MS}"
    )

# ==============================================================================
# CACHE & REDIS-BACKED SESSIONS (Graceful Fallback on Redis Outage)
# ==============================================================================
_raw_redis_url = env("REDIS_URL", default="redis://localhost:6379/0").strip().strip('"').strip("'")
# Upstash requires TLS (`rediss://`); auto-upgrade if pasted as `redis://...upstash.io`
if _raw_redis_url.startswith("redis://") and "upstash.io" in _raw_redis_url:
    _raw_redis_url = "rediss://" + _raw_redis_url[len("redis://"):]

_redis_cache_options = {
    "CLIENT_CLASS": "django_redis.client.DefaultClient",
    "SOCKET_CONNECT_TIMEOUT": 5,
    "SOCKET_TIMEOUT": 5,
    "IGNORE_EXCEPTIONS": True,  # Graceful fallback to PostgreSQL if Redis is down
}
if _raw_redis_url.startswith("rediss://"):
    _redis_cache_options["CONNECTION_POOL_KWARGS"] = {"ssl_cert_reqs": None}

REDIS_URL = _raw_redis_url

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "OPTIONS": _redis_cache_options,
        "KEY_PREFIX": "novacart",
    }
}

REDIS_SESSIONS_ENABLED = env.bool("REDIS_SESSIONS_ENABLED", default=True)
if REDIS_SESSIONS_ENABLED:
    SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
    SESSION_CACHE_ALIAS = "default"

# ==============================================================================
# PASSWORD VALIDATION (PBKDF2-SHA256 by default)
# ==============================================================================
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ==============================================================================
# INTERNATIONALIZATION & STATIC / MEDIA FILES
# ==============================================================================
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# ==============================================================================
# PRIMARY KEY, DRF & JWT DEFAULTS
# ==============================================================================
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
    ],
    "DEFAULT_PAGINATION_CLASS": "common.pagination.StandardResultsSetPagination",
    "PAGE_SIZE": 12,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "100/minute",
        "user": "500/minute",
        "orders": "20/minute",
        "auth": "10/minute",
        "reports": "5/minute",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=60),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": False,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

# ==============================================================================
# PAYMENT GATEWAY SANDBOX CONFIGURATION (Secrets via .env)
# ==============================================================================
RAZORPAY_KEY_ID = env("RAZORPAY_KEY_ID", default="rzp_test_novacart_sandbox")
RAZORPAY_KEY_SECRET = env("RAZORPAY_KEY_SECRET", default="rzp_test_secret_novacart")
RAZORPAY_WEBHOOK_SECRET = env("RAZORPAY_WEBHOOK_SECRET", default="rzp_webhook_secret_novacart")
RAZORPAY_SANDBOX_AUTO_SIGN = env.bool("RAZORPAY_SANDBOX_AUTO_SIGN", default=DEBUG)

STRIPE_PUBLISHABLE_KEY = env("STRIPE_PUBLISHABLE_KEY", default="pk_test_novacart_sandbox")
STRIPE_SECRET_KEY = env("STRIPE_SECRET_KEY", default="sk_test_novacart_sandbox")
STRIPE_WEBHOOK_SECRET = env("STRIPE_WEBHOOK_SECRET", default="whsec_novacart_sandbox")

# ==============================================================================
# CELERY CONFIGURATION (Async Worker, Beat Scheduler, Retries & DLQ)
# ==============================================================================
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/1")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/1")
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 300       # 5 minutes hard cutoff
CELERY_TASK_SOFT_TIME_LIMIT = 240  # 4 minutes soft timeout
CELERY_ACKS_LATE = True            # At-least-once delivery: acknowledge after completion
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1

CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_ROUTES = {
    "apps.orders.tasks.record_dead_letter_task": {"queue": "dead_letter"},
}

CELERY_BEAT_SCHEDULE = {
    "relay-pending-outbox-every-60s": {
        "task": "apps.orders.tasks.process_pending_outbox_messages_task",
        "schedule": 60.0,
        "kwargs": {"batch_size": 50},
    },
    "expire-stale-unpaid-orders-every-15m": {
        "task": "apps.orders.tasks.expire_unpaid_orders_task",
        "schedule": 900.0,
        "kwargs": {"expiry_minutes": 30},
    },
    "warm-catalog-cache-every-30m": {
        "task": "apps.catalog.tasks.warm_catalog_cache_task",
        "schedule": 1800.0,
        "kwargs": {"product_limit": 20},
    },
    "cleanup-stale-guest-carts-daily": {
        "task": "apps.orders.tasks.cleanup_stale_guest_carts_task",
        "schedule": 86400.0,
        "kwargs": {"older_than_days": 7},
    },
}

# ==============================================================================
# EMAIL BACKEND & CORS
# ==============================================================================
EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="no-reply@novacart.local")

from corsheaders.defaults import default_headers

CORS_ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in env.list(
        "CORS_ALLOWED_ORIGINS",
        default=["http://localhost:5173", "http://127.0.0.1:5173"],
    )
    if origin.strip()
]
CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^https://novacart-ecommerce.*\.vercel\.app$",
]
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = [
    *default_headers,
    "x-session-key",
    "idempotency-key",
]
CORS_EXPOSE_HEADERS = ["x-session-key"]
CSRF_TRUSTED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in env.list("CSRF_TRUSTED_ORIGINS", default=[])
    if origin.strip()
]
