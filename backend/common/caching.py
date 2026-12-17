"""Redis cache-aside helpers with stampede lock, null sentinel, TTL jitter, and ETag."""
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

CATEGORY_LIST_TTL = 3600
CATEGORY_DETAIL_TTL = 3600
PRODUCT_DETAIL_TTL = 900
PRODUCT_LIST_TTL = 300
NULL_SENTINEL_TTL = 60

CATALOG_BROWSER_MAX_AGE = 60
NULL_SENTINEL = "__NOVACART_NULL_SENTINEL__"


def compute_etag(data: Any) -> str:
    """Build a short SHA-256 ETag for HTTP 304 caching."""
    raw = json.dumps(data, sort_keys=True, default=str, separators=(",", ":"))
    return f'"{hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]}"'


def build_cached_http_response(request, data: Any, max_age: int = CATALOG_BROWSER_MAX_AGE) -> Response:
    """Return 304 Not Modified if ETag matches, otherwise 200 with cache headers."""
    etag = compute_etag(data)
    if_none_match = request.headers.get("If-None-Match", "").strip()
    is_fresh = if_none_match in (etag, f"W/{etag}")

    response = Response(status=status.HTTP_304_NOT_MODIFIED) if is_fresh else Response(data, status=status.HTTP_200_OK)
    response["ETag"] = etag
    response["Cache-Control"] = f"public, max-age={max_age}"
    response["Vary"] = "Accept, Authorization"
    return response


def mark_private_no_store(response: Response) -> Response:
    response["Cache-Control"] = "private, no-store"
    return response


def jitter_ttl(base_ttl: int, variance_pct: float = 0.15) -> int:
    """Spread out key expiry times (+/-15%) to avoid cache avalanches."""
    spread = int(base_ttl * variance_pct)
    return base_ttl if spread <= 0 else base_ttl + random.randint(-spread, spread)


def make_cache_key(namespace: str, identifier: str) -> str:
    return f"{namespace}:{identifier}"


def make_query_hash_cache_key(namespace: str, query_dict: dict) -> str:
    raw = "&".join(f"{k}={v}" for k, v in sorted(query_dict.items()))
    return f"{namespace}:{hashlib.md5(raw.encode('utf-8')).hexdigest()}"


def _read_cache(key: str):
    try:
        return cache.get(key)
    except Exception as exc:
        logger.warning("Cache get failed for %s: %s", key, exc)
        return None


def _fetch_and_set(key: str, fetch_func: Callable[[], Any], base_ttl: int) -> Any:
    data = fetch_func()
    try:
        if data is None:
            cache.set(key, NULL_SENTINEL, timeout=NULL_SENTINEL_TTL)
        else:
            cache.set(key, data, timeout=jitter_ttl(base_ttl))
    except Exception as exc:
        logger.warning("Cache set failed for %s: %s", key, exc)
    return data


def get_or_set_cache_aside(
    key: str,
    fetch_func: Callable[[], Any],
    base_ttl: int,
    use_stampede_lock: bool = True,
    lock_timeout: int = 5,
) -> Any:
    """Read from cache first; on miss, fetch safely with optional stampede lock."""
    cached = _read_cache(key)
    if cached is not None:
        return None if cached == NULL_SENTINEL else cached

    if not use_stampede_lock:
        return _fetch_and_set(key, fetch_func, base_ttl)

    lock_key = f"lock:{key}"
    token = f"{time.time_ns()}-{random.randint(100000, 999999)}"
    try:
        got_lock = bool(cache.add(lock_key, token, timeout=lock_timeout))
    except Exception:
        got_lock = True

    if got_lock:
        try:
            return _fetch_and_set(key, fetch_func, base_ttl)
        finally:
            try:
                if cache.get(lock_key) == token:
                    cache.delete(lock_key)
            except Exception:
                pass

    time.sleep(0.05)
    cached = _read_cache(key)
    if cached is not None:
        return None if cached == NULL_SENTINEL else cached
    return _fetch_and_set(key, fetch_func, base_ttl)


def invalidate_keys(*keys: str):
    try:
        cache.delete_many(keys)
    except Exception as exc:
        logger.warning("Cache delete failed for %s: %s", keys, exc)


def invalidate_keys_pattern(pattern: str):
    try:
        if hasattr(cache, "delete_pattern"):
            cache.delete_pattern(pattern)
    except Exception as exc:
        logger.warning("Cache pattern delete failed for %s: %s", pattern, exc)


def invalidate_product_caches(product_slug: str | None = None, category_slug: str | None = None):
    """Clear product and catalog list caches after the DB commit finishes."""
    def _clear():
        keys = ["catalog:categories:list:all", "catalog:categories:list:root"]
        if product_slug:
            keys.append(make_cache_key("catalog:products:detail", product_slug))
        if category_slug:
            keys.append(make_cache_key("catalog:categories:detail", category_slug))
        invalidate_keys(*keys)
        invalidate_keys_pattern("catalog:products:list:*")

    transaction.on_commit(_clear)


def invalidate_category_caches(category_slug: str | None = None):
    """Clear category and catalog list caches after the DB commit finishes."""
    def _clear():
        keys = ["catalog:categories:list:all", "catalog:categories:list:root"]
        if category_slug:
            keys.append(make_cache_key("catalog:categories:detail", category_slug))
        invalidate_keys(*keys)
        invalidate_keys_pattern("catalog:products:list:*")

    transaction.on_commit(_clear)
