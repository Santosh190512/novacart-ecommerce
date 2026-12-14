"""
Production settings.
Enforces strict security headers, HTTPS/proxy awareness, WhiteNoise static files,
and secure cookies for Docker Compose (Nginx) and Cloud PaaS (Render / Railway).
"""
import importlib.util
from .base import *  # noqa: F403, F401

DEBUG = False

# Serve collected static files directly in cloud PaaS (Render/Railway) without external Nginx
if importlib.util.find_spec("whitenoise") is not None:
    MIDDLEWARE = [  # noqa: F405
        MIDDLEWARE[0],  # SecurityMiddleware
        "whitenoise.middleware.WhiteNoiseMiddleware",
        *MIDDLEWARE[1:],
    ]
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }

# Trust X-Forwarded-Proto header set by Render / Railway / Nginx TLS termination
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Security headers & secure cookies
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

SESSION_COOKIE_SECURE = env.bool("DJANGO_SECURE_COOKIES", default=True)  # noqa: F405
CSRF_COOKIE_SECURE = env.bool("DJANGO_SECURE_COOKIES", default=True)  # noqa: F405
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)  # noqa: F405
