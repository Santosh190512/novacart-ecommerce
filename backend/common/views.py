"""Admin metrics endpoint for Redis cache stats, Celery queues, outbox, and payments."""
import logging

from django.conf import settings
from django.core.cache import cache
from django.db.models import Count
import redis
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.orders.models import OutboxMessage, OutboxStatus, PaymentTransaction, PaymentTransactionStatus
from common.permissions import IsAdminRoleOnly

logger = logging.getLogger(__name__)


def _redis_cache_stats() -> dict:
    stats = {
        "status": "unavailable",
        "keyspace_hits": 0,
        "keyspace_misses": 0,
        "cache_hit_ratio_pct": 0.0,
        "used_memory_human": "unknown",
        "evicted_keys": 0,
        "connected_clients": 0,
    }
    try:
        client = getattr(cache, "client", None)
        raw = client.get_client() if (client and hasattr(client, "get_client")) else None
        if raw is None:
            return stats

        s_info, m_info, c_info = raw.info("stats"), raw.info("memory"), raw.info("clients")
        hits, misses = int(s_info.get("keyspace_hits", 0)), int(s_info.get("keyspace_misses", 0))
        total = hits + misses
        return {
            "status": "connected",
            "keyspace_hits": hits,
            "keyspace_misses": misses,
            "cache_hit_ratio_pct": round((hits / total) * 100.0, 2) if total else 0.0,
            "used_memory_human": m_info.get("used_memory_human", "unknown"),
            "maxmemory_policy": m_info.get("maxmemory_policy", "unknown"),
            "evicted_keys": int(s_info.get("evicted_keys", 0)),
            "connected_clients": int(c_info.get("connected_clients", 0)),
        }
    except Exception as exc:
        logger.warning("[OpsMetrics] Redis stats failed: %s", exc)
        stats["status"] = f"error: {exc}"
        return stats


def _celery_broker_stats() -> dict:
    queues = ["default", "dead_letter"]
    depths = {q: 0 for q in queues}
    broker_status = "unavailable"
    try:
        client = redis.from_url(settings.CELERY_BROKER_URL, socket_connect_timeout=2, socket_timeout=2)
        for q in queues:
            depths[q] = int(client.llen(q))
        broker_status = "connected"
    except Exception as exc:
        logger.warning("[OpsMetrics] Broker stats failed: %s", exc)
        broker_status = f"error: {exc}"
    return {
        "status": broker_status,
        "queue_depths": depths,
        "beat_scheduled_jobs": len(getattr(settings, "CELERY_BEAT_SCHEDULE", {})),
    }


def _status_counts(model, enum_cls) -> dict:
    counts = {c.value: 0 for c in enum_cls}
    for row in model.objects.values("status").annotate(count=Count("id")):
        counts[row["status"]] = row["count"]
    return counts


class OpsMetricsView(APIView):
    """Admin-only snapshot of cache, Celery queues, outbox, and payment health."""
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]

    def get(self, request):
        return Response(
            {
                "redis_cache": _redis_cache_stats(),
                "celery_broker": _celery_broker_stats(),
                "outbox": _status_counts(OutboxMessage, OutboxStatus),
                "payments": _status_counts(PaymentTransaction, PaymentTransactionStatus),
            }
        )
