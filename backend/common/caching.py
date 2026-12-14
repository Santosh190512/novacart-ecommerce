"""
NovaCart Redis Caching Layer (Phase 9 & 10 — SDE-1 Core).

Patterns Implemented:
1. Cache-Aside (Lazy Loading) with graceful fallback when Redis is unavailable.
2. Cache Stampede (Thundering Herd) defense via short-lived Redis mutex (`SET NX EX`).
3. Cache Penetration defense via Sentinel Null Caching (`NULL_SENTINEL`) with short TTL.
4. Cache Avalanche defense via random TTL jitter (+/- 15%).
5. Post-Commit Cache Invalidation via `transaction.on_commit()`.
6. HTTP ETag / `If-None-Match` (`304 Not Modified`) & `Cache-Control: public, max-age=...`.
"""
import hashlib
import json
import logging
import random
import time
from typing import Any, Callable
from django.core.cache import cache
from django.db import transaction
from rest_framework import status
from rest_framework.response import Response

logger = logging.getLogger(__name__)

# Standard TTLs (seconds)
CATEGORY_LIST_TTL = 3600       # 1 hour
CATEGORY_DETAIL_TTL = 3600     # 1 hour
PRODUCT_DETAIL_TTL = 900       # 15 minutes
PRODUCT_LIST_TTL = 300         # 5 minutes
NULL_SENTINEL_TTL = 60         # 1 minute (Penetration defense)

CATALOG_BROWSER_MAX_AGE = 60
NULL_SENTINEL = "__NOVACART_NULL_SENTINEL__"


def compute_etag(data: Any) -> str:
    """Computes a deterministic SHA-256 ETag for HTTP conditional GET (`304 Not Modified`)."""
    serialized = json.dumps(data, sort_keys=True, default=str, separators=(",", ":"))
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:24]
    return f'"{digest}"'


def build_cached_http_response(request, data: Any, max_age: int = CATALOG_BROWSER_MAX_AGE) -> Response:
    """Builds a DRF Response with `ETag`, `Cache-Control`, and `Vary` headers."""
    etag = compute_etag(data)
    cache_control = f"public, max-age={max_age}"

    if_none_match = request.headers.get("If-None-Match", "").strip()
    if if_none_match and (if_none_match == etag or if_none_match == f"W/{etag}"):
        response = Response(status=status.HTTP_304_NOT_MODIFIED)
        response["ETag"] = etag
        response["Cache-Control"] = cache_control
        response["Vary"] = "Accept, Authorization"
        return response

    response = Response(data, status=status.HTTP_200_OK)
    response["ETag"] = etag
    response["Cache-Control"] = cache_control
    response["Vary"] = "Accept, Authorization"
    return response


def mark_private_no_store(response: Response) -> Response:
    """Prevents shared caches from storing private or admin responses."""
    response["Cache-Control"] = "private, no-store"
    return response


def jitter_ttl(base_ttl: int, variance_pct: float = 0.15) -> int:
    """Cache Avalanche Defense: adds +/-15% jitter so keys do not expire simultaneously."""
    variance = int(base_ttl * variance_pct)
    if variance <= 0:
        return base_ttl
    return base_ttl + random.randint(-variance, variance)


def make_cache_key(namespace: str, identifier: str) -> str:
    return f"{namespace}:{identifier}"


def make_query_hash_cache_key(namespace: str, query_dict: dict) -> str:
    sorted_pairs = sorted(query_dict.items())
    raw_str = "&".join(f"{k}={v}" for k, v in sorted_pairs)
    hash_digest = hashlib.md5(raw_str.encode("utf-8")).hexdigest()
    return f"{namespace}:{hash_digest}"


def get_or_set_cache_aside(
    key: str,
    fetch_func: Callable[[], Any],
    base_ttl: int,
    use_stampede_lock: bool = True,
    lock_timeout: int = 5,
) -> Any:
    """Cache-Aside with Stampede Mutex, Penetration Null Sentinel, and Avalanche TTL Jitter."""
    try:
        cached_value = cache.get(key)
    except Exception as exc:
        logger.warning("Redis cache.get error for key %s: %s", key, exc)
        cached_value = None

    if cached_value is not None:
        return None if cached_value == NULL_SENTINEL else cached_value

    if not use_stampede_lock:
        return _fetch_and_set(key, fetch_func, base_ttl)

    # Stampede Defense: short-lived mutex via atomic `cache.add` (SET NX EX)
    lock_key = f"lock:{key}"
    owner_token = f"{time.time_ns()}-{random.randint(100000, 999999)}"
    try:
        have_lock = bool(cache.add(lock_key, owner_token, timeout=lock_timeout))
    except Exception as exc:
        logger.warning("Cache lock error for %s: %s", lock_key, exc)
        have_lock = True

    if have_lock:
        try:
            return _fetch_and_set(key, fetch_func, base_ttl)
        finally:
            try:
                if cache.get(lock_key) == owner_token:
                    cache.delete(lock_key)
            except Exception as exc:
                logger.warning("Failed to release lock %s: %s", lock_key, exc)
    else:
        time.sleep(0.05)
        try:
            cached_value = cache.get(key)
            if cached_value is not None:
                return None if cached_value == NULL_SENTINEL else cached_value
        except Exception:
            pass
        return _fetch_and_set(key, fetch_func, base_ttl)


def _fetch_and_set(key: str, fetch_func: Callable[[], Any], base_ttl: int) -> Any:
    data = fetch_func()
    ttl = jitter_ttl(base_ttl)
    try:
        if data is None:
            cache.set(key, NULL_SENTINEL, timeout=NULL_SENTINEL_TTL)
        else:
            cache.set(key, data, timeout=ttl)
    except Exception as exc:
        logger.warning("Redis cache.set error for key %s: %s", key, exc)
    return data


def invalidate_keys(*keys: str):
    try:
        cache.delete_many(keys)
    except Exception as exc:
        logger.warning("Error deleting cache keys %s: %s", keys, exc)


def invalidate_keys_pattern(pattern: str):
    try:
        if hasattr(cache, "delete_pattern"):
            cache.delete_pattern(pattern)
    except Exception as exc:
        logger.warning("Error deleting cache pattern %s: %s", pattern, exc)


def invalidate_product_caches(product_slug: str | None = None, category_slug: str | None = None):
    """Schedules product & listing cache invalidation AFTER DB transaction commits."""
    def _do_invalidation():
        keys_to_delete = ["catalog:categories:list:all", "catalog:categories:list:root"]
        if product_slug:
            keys_to_delete.append(make_cache_key("catalog:products:detail", product_slug))
        if category_slug:
            keys_to_delete.append(make_cache_key("catalog:categories:detail", category_slug))
        invalidate_keys(*keys_to_delete)
        invalidate_keys_pattern("catalog:products:list:*")

    transaction.on_commit(_do_invalidation)


def invalidate_category_caches(category_slug: str | None = None):
    """Schedules category & product listing cache invalidation AFTER DB transaction commits."""
    def _do_invalidation():
        keys_to_delete = ["catalog:categories:list:all", "catalog:categories:list:root"]
        if category_slug:
            keys_to_delete.append(make_cache_key("catalog:categories:detail", category_slug))
        invalidate_keys(*keys_to_delete)
        invalidate_keys_pattern("catalog:products:list:*")

    transaction.on_commit(_do_invalidation)
