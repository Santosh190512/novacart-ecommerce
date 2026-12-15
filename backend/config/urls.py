"""
Root URL configuration for the NovaCart E-Commerce API.
Exposes versioned `/api/v1/` routes, Health Check, OpenAPI/Swagger Docs, and Admin Ops Metrics.
"""
import socket
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.urls import include, path

from common.openapi import openapi_schema_view, swagger_ui_view
from common.views import OpsMetricsView


def health_check_view(request):
    """
    GET /api/v1/health/
    - Executes 'SELECT 1' on PostgreSQL (hard dependency -> HTTP 503 if down).
    - Pings Redis cache (graceful fallback -> reports 'degraded' if down).
    - Returns serving instance hostname for Nginx Load Balancer verification.
    """
    db_status = "connected"
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1;")
            cursor.fetchone()
    except Exception as exc:
        db_status = f"error: {exc}"

    redis_status = "connected"
    try:
        cache.set("health:ping", "pong", timeout=5)
        if cache.get("health:ping") != "pong":
            # Diagnose why django-redis silently fell back (IGNORE_EXCEPTIONS=True)
            try:
                raw_client = cache.client.get_client()
                raw_client.ping()
            except Exception as ping_exc:
                redis_status = f"degraded: {ping_exc.__class__.__name__}"
            else:
                redis_status = "degraded"
    except Exception as exc:
        redis_status = f"degraded: {exc.__class__.__name__}"

    status_code = 200 if db_status == "connected" else 503
    return JsonResponse(
        {
            "status": "ok" if status_code == 200 else "degraded",
            "service": "novacart-api",
            "version": "1.0",
            "instance": socket.gethostname(),
            "database": db_status,
            "redis": redis_status,
        },
        status=status_code,
    )


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", health_check_view, name="health-check"),
    path("api/v1/schema/", openapi_schema_view, name="openapi-schema"),
    path("api/v1/docs/", swagger_ui_view, name="swagger-ui"),
    path("api/v1/ops/metrics/", OpsMetricsView.as_view(), name="ops-metrics"),
    path("api/v1/catalog/", include("apps.catalog.urls", namespace="catalog")),
    path("api/v1/cart/", include("apps.cart.urls", namespace="cart")),
    path("api/v1/orders/", include("apps.orders.urls", namespace="orders")),
    path("api/v1/", include("apps.users.urls", namespace="users")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
