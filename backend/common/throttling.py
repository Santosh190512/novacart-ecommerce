"""
API Throttling & Rate Limiting (Phase 4 & 18 — SDE-1 Core).

Implements BOTH standard SDE-1 Rate Limiting Algorithms backed by Redis:
1. DRF Scoped Rate Throttles (`OrderRateThrottle`, `AuthRateThrottle`, `ReportRateThrottle`).
2. Sliding Window Log (`RedisSlidingWindowRateThrottle`) using Redis Sorted Sets (`ZSET`)
   and an atomic Lua script — eliminates fixed-window boundary burst loopholes.
3. Token Bucket (`RedisTokenBucketRateThrottle`) using Redis Hashes (`HMGET`/`HSET`) —
   allows controlled short bursts up to `capacity` while refilling at a steady `refill_rate`.
"""
import math
import time
import uuid
from typing import Optional, Tuple
from django.core.cache import cache
from rest_framework.throttling import BaseThrottle, SimpleRateThrottle

SLIDING_WINDOW_LUA_SCRIPT = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window_start = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local duration = tonumber(ARGV[4])
local member = ARGV[5]

redis.call('ZREMRANGEBYSCORE', key, '-inf', window_start)
local current_count = redis.call('ZCARD', key)

if current_count >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry_after = duration
    if oldest and #oldest >= 2 then
        local oldest_ts = tonumber(oldest[2])
        retry_after = math.max(1, math.floor(oldest_ts + duration - now))
    end
    return {0, retry_after}
end

redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, duration + 5)
return {1, 0}
"""

TOKEN_BUCKET_LUA_SCRIPT = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local requested = tonumber(ARGV[4])

local data = redis.call('HMGET', key, 'tokens', 'last_refill')
local tokens = tonumber(data[1])
local last_refill = tonumber(data[2])

if tokens == nil then
    tokens = capacity
    last_refill = now
else
    local elapsed = math.max(0, now - last_refill)
    tokens = math.min(capacity, tokens + (elapsed * refill_rate))
    last_refill = now
end

if tokens < requested then
    local deficit = requested - tokens
    local retry_after = math.max(1, math.ceil(deficit / refill_rate))
    redis.call('HSET', key, 'tokens', tokens, 'last_refill', last_refill)
    redis.call('EXPIRE', key, math.ceil(capacity / refill_rate) + 10)
    return {0, retry_after}
end

tokens = tokens - requested
redis.call('HSET', key, 'tokens', tokens, 'last_refill', last_refill)
redis.call('EXPIRE', key, math.ceil(capacity / refill_rate) + 10)
return {1, 0}
"""


def _get_raw_redis():
    redis_client = getattr(cache, "client", None)
    if redis_client and hasattr(redis_client, "get_client"):
        return redis_client.get_client()
    return None


class OrderRateThrottle(SimpleRateThrottle):
    """Scope 'orders': 20 requests/minute per user or IP."""
    scope = "orders"

    def get_cache_key(self, request, view):
        ident = request.user.pk if (request.user and request.user.is_authenticated) else self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


class AuthRateThrottle(SimpleRateThrottle):
    """Scope 'auth': 10 requests/minute per IP (defends against credential stuffing)."""
    scope = "auth"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class ReportRateThrottle(SimpleRateThrottle):
    """Scope 'reports': 5 requests/minute per admin user."""
    scope = "reports"

    def get_cache_key(self, request, view):
        ident = request.user.pk if (request.user and request.user.is_authenticated) else self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


class RedisSlidingWindowRateThrottle(BaseThrottle):
    """Sliding-Window Log Rate Limiter backed by Redis Sorted Sets (ZSET) + atomic Lua."""
    rate = "10/minute"
    scope = "sliding_window"

    def __init__(self, rate: Optional[str] = None, scope: Optional[str] = None):
        if rate:
            self.rate = rate
        if scope:
            self.scope = scope
        self.num_requests, self.duration = self.parse_rate(self.rate)
        self.retry_after = 0

    def parse_rate(self, rate_str: str) -> Tuple[int, int]:
        if not rate_str:
            return 60, 60
        count_str, period_str = rate_str.split("/")
        durations = {
            "s": 1, "sec": 1, "second": 1,
            "m": 60, "min": 60, "minute": 60,
            "h": 3600, "hour": 3600,
            "d": 86400, "day": 86400,
        }
        return int(count_str), durations.get(period_str.lower(), 60)

    def get_ident(self, request) -> str:
        if request.user and request.user.is_authenticated:
            return f"user_{request.user.id}"
        xff = request.META.get("HTTP_X_FORWARDED_FOR")
        if xff:
            return f"ip_{xff.split(',')[0].strip()}"
        return f"ip_{request.META.get('REMOTE_ADDR', '127.0.0.1')}"

    def allow_request(self, request, view) -> bool:
        ident = self.get_ident(request)
        key = f"throttle_sliding:{self.scope}:{ident}"
        now = time.time()
        window_start = now - self.duration

        try:
            raw_redis = _get_raw_redis()
            if raw_redis:
                member = f"{now}:{uuid.uuid4().hex[:8]}"
                allowed, retry_after = raw_redis.eval(
                    SLIDING_WINDOW_LUA_SCRIPT, 1, key, now, window_start, self.num_requests, self.duration, member
                )
                if int(allowed) == 0:
                    self.retry_after = max(1, int(retry_after))
                    return False
                return True

            history = [ts for ts in cache.get(key, []) if ts > window_start]
            if len(history) >= self.num_requests:
                self.retry_after = max(1, int(history[0] + self.duration - now))
                return False
            history.append(now)
            cache.set(key, history, self.duration + 5)
            return True
        except Exception:
            return True  # Graceful fallback if Redis is unreachable

    def wait(self) -> Optional[int]:
        return self.retry_after


class RedisTokenBucketRateThrottle(BaseThrottle):
    """
    Token Bucket Rate Limiter backed by Redis Hash + atomic Lua.
    - `capacity`: max burst tokens available in bucket.
    - `refill_rate`: tokens added per second.
    """
    capacity = 10
    refill_rate = 1.0  # tokens / second
    scope = "token_bucket"

    def __init__(
        self,
        capacity: Optional[int] = None,
        refill_rate: Optional[float] = None,
        scope: Optional[str] = None,
    ):
        if capacity is not None:
            self.capacity = capacity
        if refill_rate is not None:
            self.refill_rate = refill_rate
        if scope:
            self.scope = scope
        self.retry_after = 0

    def get_ident(self, request) -> str:
        if request.user and request.user.is_authenticated:
            return f"user_{request.user.id}"
        return f"ip_{request.META.get('REMOTE_ADDR', '127.0.0.1')}"

    def allow_request(self, request, view) -> bool:
        key = f"throttle_bucket:{self.scope}:{self.get_ident(request)}"
        now = time.time()
        try:
            raw_redis = _get_raw_redis()
            if raw_redis:
                allowed, retry_after = raw_redis.eval(
                    TOKEN_BUCKET_LUA_SCRIPT, 1, key, self.capacity, self.refill_rate, now, 1
                )
                if int(allowed) == 0:
                    self.retry_after = max(1, int(retry_after))
                    return False
                return True

            state = cache.get(key) or {"tokens": float(self.capacity), "last_refill": now}
            elapsed = max(0.0, now - state["last_refill"])
            tokens = min(float(self.capacity), state["tokens"] + elapsed * self.refill_rate)
            if tokens < 1.0:
                self.retry_after = max(1, math.ceil((1.0 - tokens) / self.refill_rate))
                cache.set(key, {"tokens": tokens, "last_refill": now}, 120)
                return False
            cache.set(key, {"tokens": tokens - 1.0, "last_refill": now}, 120)
            return True
        except Exception:
            return True

    def wait(self) -> Optional[int]:
        return self.retry_after
