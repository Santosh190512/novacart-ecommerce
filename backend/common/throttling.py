"""DRF rate limiters: scoped throttles, Redis Sliding Window, and Token Bucket."""
import math
import time
import uuid

from django.core.cache import cache
from rest_framework.throttling import BaseThrottle, SimpleRateThrottle

SLIDING_WINDOW_LUA_SCRIPT = """
local key, now, window_start = KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[2])
local limit, duration, member = tonumber(ARGV[3]), tonumber(ARGV[4]), ARGV[5]
redis.call('ZREMRANGEBYSCORE', key, '-inf', window_start)
if redis.call('ZCARD', key) >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry = duration
    if oldest and #oldest >= 2 then
        retry = math.max(1, math.floor(tonumber(oldest[2]) + duration - now))
    end
    return {0, retry}
end
redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, duration + 5)
return {1, 0}
"""

TOKEN_BUCKET_LUA_SCRIPT = """
local key, capacity, rate = KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[2])
local now, requested = tonumber(ARGV[3]), tonumber(ARGV[4])
local data = redis.call('HMGET', key, 'tokens', 'last_refill')
local tokens, last_refill = tonumber(data[1]), tonumber(data[2])
if tokens == nil then
    tokens, last_refill = capacity, now
else
    tokens = math.min(capacity, tokens + math.max(0, now - last_refill) * rate)
    last_refill = now
end
local ttl = math.ceil(capacity / rate) + 10
if tokens < requested then
    local retry = math.max(1, math.ceil((requested - tokens) / rate))
    redis.call('HSET', key, 'tokens', tokens, 'last_refill', last_refill)
    redis.call('EXPIRE', key, ttl)
    return {0, retry}
end
redis.call('HSET', key, 'tokens', tokens - requested, 'last_refill', last_refill)
redis.call('EXPIRE', key, ttl)
return {1, 0}
"""

PERIOD_SECONDS = {
    "s": 1, "sec": 1, "second": 1,
    "m": 60, "min": 60, "minute": 60,
    "h": 3600, "hour": 3600,
    "d": 86400, "day": 86400,
}


def _get_raw_redis():
    client = getattr(cache, "client", None)
    return client.get_client() if (client and hasattr(client, "get_client")) else None


def _request_ident(request) -> str:
    if request.user and request.user.is_authenticated:
        return f"user_{request.user.id}"
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    ip = xff.split(",")[0].strip() if xff else request.META.get("REMOTE_ADDR", "127.0.0.1")
    return f"ip_{ip}"


class _UserOrIPThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        ident = request.user.pk if (request.user and request.user.is_authenticated) else self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


class OrderRateThrottle(_UserOrIPThrottle):
    scope = "orders"


class ReportRateThrottle(_UserOrIPThrottle):
    scope = "reports"


class AuthRateThrottle(SimpleRateThrottle):
    scope = "auth"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class RedisSlidingWindowRateThrottle(BaseThrottle):
    """Sliding-window log rate limiter backed by Redis ZSET + Lua."""
    rate = "10/minute"
    scope = "sliding_window"

    def __init__(self, rate: str | None = None, scope: str | None = None):
        if rate:
            self.rate = rate
        if scope:
            self.scope = scope
        self.num_requests, self.duration = self.parse_rate(self.rate)
        self.retry_after = 0

    def parse_rate(self, rate_str: str) -> tuple[int, int]:
        if not rate_str:
            return 60, 60
        count, period = rate_str.split("/")
        return int(count), PERIOD_SECONDS.get(period.lower(), 60)

    def get_ident(self, request) -> str:
        return _request_ident(request)

    def allow_request(self, request, view) -> bool:
        key = f"throttle_sliding:{self.scope}:{self.get_ident(request)}"
        now = time.time()
        window_start = now - self.duration
        try:
            raw = _get_raw_redis()
            if raw:
                member = f"{now}:{uuid.uuid4().hex[:8]}"
                allowed, retry = raw.eval(
                    SLIDING_WINDOW_LUA_SCRIPT, 1, key, now, window_start, self.num_requests, self.duration, member
                )
                if int(allowed) == 0:
                    self.retry_after = max(1, int(retry))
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
            return True

    def wait(self) -> int | None:
        return self.retry_after


class RedisTokenBucketRateThrottle(BaseThrottle):
    """Token-bucket rate limiter backed by Redis Hash + Lua."""
    capacity = 10
    refill_rate = 1.0
    scope = "token_bucket"

    def __init__(self, capacity: int | None = None, refill_rate: float | None = None, scope: str | None = None):
        if capacity is not None:
            self.capacity = capacity
        if refill_rate is not None:
            self.refill_rate = refill_rate
        if scope:
            self.scope = scope
        self.retry_after = 0

    def get_ident(self, request) -> str:
        return _request_ident(request)

    def allow_request(self, request, view) -> bool:
        key = f"throttle_bucket:{self.scope}:{self.get_ident(request)}"
        now = time.time()
        try:
            raw = _get_raw_redis()
            if raw:
                allowed, retry = raw.eval(
                    TOKEN_BUCKET_LUA_SCRIPT, 1, key, self.capacity, self.refill_rate, now, 1
                )
                if int(allowed) == 0:
                    self.retry_after = max(1, int(retry))
                    return False
                return True

            state = cache.get(key) or {"tokens": float(self.capacity), "last_refill": now}
            tokens = min(float(self.capacity), state["tokens"] + max(0.0, now - state["last_refill"]) * self.refill_rate)
            if tokens < 1.0:
                self.retry_after = max(1, math.ceil((1.0 - tokens) / self.refill_rate))
                cache.set(key, {"tokens": tokens, "last_refill": now}, 120)
                return False
            cache.set(key, {"tokens": tokens - 1.0, "last_refill": now}, 120)
            return True
        except Exception:
            return True

    def wait(self) -> int | None:
        return self.retry_after
