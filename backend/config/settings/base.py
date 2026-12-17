"""Base Django settings shared across dev, test, and production."""
from datetime import timedelta
from pathlib import Path
from corsheaders.defaults import default_headers
import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent
ROOT_DIR = BASE_DIR.parent

env = environ.Env(DJANGO_DEBUG=(bool, False))
if (ROOT_DIR / ".env").exists():
    environ.Env.read_env(str(ROOT_DIR / ".env"))

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "testserver"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    "common",
    "apps.users",
    "apps.catalog",
    "apps.cart",
    "apps.orders",
]

AUTH_USER_MODEL = "users.User"

MIDDLEWARE = [
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "common.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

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

# Database (PostgreSQL + connection pooling & query/lock timeouts)
DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgres://ecommerce_user:ecommerce_pass@localhost:5433/ecommerce_db",
    )
}
PGBOUNCER_ENABLED = env.bool("PGBOUNCER_ENABLED", default=False)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
DATABASES["default"].setdefault("OPTIONS", {})
DATABASES["default"]["OPTIONS"]["connect_timeout"] = env.int("POSTGRES_CONNECT_TIMEOUT", default=5)

if PGBOUNCER_ENABLED:
    DATABASES["default"]["CONN_MAX_AGE"] = 0
    DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True
else:
    DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)
    stmt_ms = env.int("POSTGRES_STATEMENT_TIMEOUT_MS", default=15000)
    lock_ms = env.int("POSTGRES_LOCK_TIMEOUT_MS", default=5000)
    DATABASES["default"]["OPTIONS"]["options"] = f"-c statement_timeout={stmt_ms} -c lock_timeout={lock_ms}"

# Redis cache & sessions (auto-upgrades Upstash URLs to TLS)
_raw_redis = env("REDIS_URL", default="redis://localhost:6379/0").strip().strip('"').strip("'")
if _raw_redis.startswith("redis://") and "upstash.io" in _raw_redis:
    _raw_redis = "rediss://" + _raw_redis[len("redis://"):]
REDIS_URL = _raw_redis

_redis_opts = {
    "CLIENT_CLASS": "django_redis.client.DefaultClient",
    "SOCKET_CONNECT_TIMEOUT": 5,
    "SOCKET_TIMEOUT": 5,
    "IGNORE_EXCEPTIONS": True,
}
if REDIS_URL.startswith("rediss://"):
    _redis_opts["CONNECTION_POOL_KWARGS"] = {"ssl_cert_reqs": None}

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "OPTIONS": _redis_opts,
        "KEY_PREFIX": "novacart",
    }
}

if env.bool("REDIS_SESSIONS_ENABLED", default=True):
    SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
    SESSION_CACHE_ALIAS = "default"

# Password validation, i18n, static & media
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# DRF & JWT
REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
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

# Payment gateway keys (loaded from .env)
RAZORPAY_KEY_ID = env("RAZORPAY_KEY_ID", default="rzp_test_novacart_sandbox")
RAZORPAY_KEY_SECRET = env("RAZORPAY_KEY_SECRET", default="rzp_test_secret_novacart")
RAZORPAY_WEBHOOK_SECRET = env("RAZORPAY_WEBHOOK_SECRET", default="rzp_webhook_secret_novacart")
RAZORPAY_SANDBOX_AUTO_SIGN = env.bool("RAZORPAY_SANDBOX_AUTO_SIGN", default=DEBUG)

STRIPE_PUBLISHABLE_KEY = env("STRIPE_PUBLISHABLE_KEY", default="pk_test_novacart_sandbox")
STRIPE_SECRET_KEY = env("STRIPE_SECRET_KEY", default="sk_test_novacart_sandbox")
STRIPE_WEBHOOK_SECRET = env("STRIPE_WEBHOOK_SECRET", default="whsec_novacart_sandbox")

# Celery & Beat schedule
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/1")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/1")
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 240
CELERY_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_ROUTES = {"apps.orders.tasks.record_dead_letter_task": {"queue": "dead_letter"}}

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

# Email & CORS
EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="no-reply@novacart.local")

CORS_ALLOWED_ORIGINS = [
    o.strip().rstrip("/")
    for o in env.list("CORS_ALLOWED_ORIGINS", default=["http://localhost:5173", "http://127.0.0.1:5173"])
    if o.strip()
]
CORS_ALLOWED_ORIGIN_REGEXES = [r"^https://novacart-ecommerce.*\.vercel\.app$"]
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = [*default_headers, "x-session-key", "idempotency-key"]
CORS_EXPOSE_HEADERS = ["x-session-key"]
CSRF_TRUSTED_ORIGINS = [o.strip().rstrip("/") for o in env.list("CSRF_TRUSTED_ORIGINS", default=[]) if o.strip()]
