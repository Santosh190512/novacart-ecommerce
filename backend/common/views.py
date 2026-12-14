"""
Admin Operational Metrics View (Phase 9, 10, 11 — Cache Hit Ratio, Queue Depths & Outbox Health).
"""
import logging
from django.conf import settings
from django.core.cache import cache
from django.db.models import Count
import redis
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.orders.models import OutboxMessage, OutboxStatus, PaymentTransaction, PaymentTransactionStatus
from common.permissions import IsAdminRoleOnly

logger = logging.getLogger(__name__)


class OpsMetricsView(APIView):
    """
    GET /api/v1/ops/metrics/
    Admin-only operational metrics endpoint reporting:
    1. Redis Cache Stats (hit ratio, memory, LRU policy, evicted keys).
    2. Celery Broker Queue Depths (`default`, `dead_letter`).
    3. PostgreSQL Transactional Outbox & Payment Transaction status breakdown.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]

    def get(self, request):
        # 1. Redis Cache Statistics (db/0)
        redis_metrics = {
            "status": "unavailable",
            "keyspace_hits": 0,
            "keyspace_misses": 0,
            "cache_hit_ratio_pct": 0.0,
            "used_memory_human": "unknown",
            "evicted_keys": 0,
            "connected_clients": 0,
        }
        try:
            redis_client = getattr(cache, "client", None)
            raw_cache_redis = redis_client.get_client() if (redis_client and hasattr(redis_client, "get_client")) else None
            if raw_cache_redis is not None:
                stats_info = raw_cache_redis.info("stats")
                memory_info = raw_cache_redis.info("memory")
                clients_info = raw_cache_redis.info("clients")

                hits = int(stats_info.get("keyspace_hits", 0))
                misses = int(stats_info.get("keyspace_misses", 0))
                total_lookups = hits + misses
                hit_ratio = round((hits / total_lookups) * 100.0, 2) if total_lookups > 0 else 0.0

                redis_metrics = {
                    "status": "connected",
                    "keyspace_hits": hits,
                    "keyspace_misses": misses,
                    "cache_hit_ratio_pct": hit_ratio,
                    "used_memory_human": memory_info.get("used_memory_human", "unknown"),
                    "maxmemory_policy": memory_info.get("maxmemory_policy", "unknown"),
                    "evicted_keys": int(stats_info.get("evicted_keys", 0)),
                    "connected_clients": int(clients_info.get("connected_clients", 0)),
                }
        except Exception as exc:
            logger.warning("[OpsMetrics] Redis stats query failed: %s", exc)
            redis_metrics["status"] = f"error: {exc}"

        # 2. Celery Broker Queue Depths (db/1)
        queue_names = ["default", "dead_letter"]
        queue_depths = {q: 0 for q in queue_names}
        broker_status = "unavailable"
        try:
            broker_client = redis.from_url(settings.CELERY_BROKER_URL, socket_connect_timeout=2, socket_timeout=2)
            for q in queue_names:
                queue_depths[q] = int(broker_client.llen(q))
            broker_status = "connected"
        except Exception as exc:
            logger.warning("[OpsMetrics] Celery broker inspection failed: %s", exc)
            broker_status = f"error: {exc}"

        # 3. Transactional Outbox & Payment Transaction Health
        outbox_counts = {choice.value: 0 for choice in OutboxStatus}
        for row in OutboxMessage.objects.values("status").annotate(count=Count("id")):
            outbox_counts[row["status"]] = row["count"]

        payment_counts = {choice.value: 0 for choice in PaymentTransactionStatus}
        for row in PaymentTransaction.objects.values("status").annotate(count=Count("id")):
            payment_counts[row["status"]] = row["count"]

        return Response(
            {
                "redis_cache": redis_metrics,
                "celery_broker": {
                    "status": broker_status,
                    "queue_depths": queue_depths,
                    "beat_scheduled_jobs": len(getattr(settings, "CELERY_BEAT_SCHEDULE", {})),
                },
                "outbox": outbox_counts,
                "payments": payment_counts,
            },
            status=status.HTTP_200_OK,
        )
