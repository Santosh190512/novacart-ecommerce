"""
Automated Test Suite for API Rate Limiting, DRF Throttling, and Redis Sliding Window.
"""
import time
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.views import APIView
from rest_framework.response import Response

from common.throttling import (
    AuthRateThrottle,
    OrderRateThrottle,
    RedisSlidingWindowRateThrottle,
    ReportRateThrottle,
)

User = get_user_model()


class DummyProtectedView(APIView):
    throttle_classes = [OrderRateThrottle]

    def post(self, request):
        return Response({"status": "allowed"}, status=status.HTTP_200_OK)


class DummySlidingView(APIView):
    throttle_classes = [RedisSlidingWindowRateThrottle]

    def get(self, request):
        return Response({"status": "allowed"}, status=status.HTTP_200_OK)


class RateLimitingAndThrottlingTests(TestCase):
    """
    Tests proving rate limiter enforcement, 429 Too Many Requests responses,
    sliding-window mechanics, and per-user/per-IP separation.
    """

    def setUp(self):
        cache.clear()
        self.factory = APIRequestFactory()
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="throttle_user@novacart.dev",
            password="SecurePassword123!",
        )

    def tearDown(self):
        cache.clear()

    def test_redis_sliding_window_throttle_enforcement(self):
        """
        Tests RedisSlidingWindowRateThrottle: allows up to configured limit,
        then rejects subsequent requests with wait seconds.
        """
        throttle = RedisSlidingWindowRateThrottle(rate="3/minute", scope="test_sliding")
        request = self.factory.get("/test/")
        request.user = self.user

        # First 3 requests should be allowed
        self.assertTrue(throttle.allow_request(request, None))
        self.assertTrue(throttle.allow_request(request, None))
        self.assertTrue(throttle.allow_request(request, None))

        # 4th request must be throttled (returns False)
        self.assertFalse(throttle.allow_request(request, None))
        self.assertGreaterEqual(throttle.wait(), 1)

    def test_per_ip_vs_per_user_isolation(self):
        """
        Verifies that authenticated users are throttled by user ID,
        while anonymous users are throttled by IP address.
        """
        throttle = RedisSlidingWindowRateThrottle(rate="2/minute", scope="test_isolation")

        user_req = self.factory.get("/test/")
        user_req.user = self.user
        user_ident = throttle.get_ident(user_req)
        self.assertEqual(user_ident, f"user_{self.user.id}")

        anon_req = self.factory.get("/test/", REMOTE_ADDR="198.51.100.42")
        from django.contrib.auth.models import AnonymousUser
        anon_req.user = AnonymousUser()
        anon_ident = throttle.get_ident(anon_req)
        self.assertEqual(anon_ident, "ip_198.51.100.42")

    def test_order_rate_throttle_blocks_excessive_orders_with_429(self):
        """
        Tests that exceeding the configured orders throttle rate returns HTTP 429 Too Many Requests.
        """
        from unittest.mock import patch
        with patch.object(OrderRateThrottle, "get_rate", return_value="3/minute"):
            view = DummyProtectedView.as_view()

            # Send 3 allowed requests
            for _ in range(3):
                req = self.factory.post("/api/v1/orders/")
                req.user = self.user
                resp = view(req)
                self.assertEqual(resp.status_code, status.HTTP_200_OK)

            # 4th request must receive HTTP 429 Too Many Requests
            req4 = self.factory.post("/api/v1/orders/")
            req4.user = self.user
            resp4 = view(req4)
            self.assertEqual(resp4.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
            self.assertIn("detail", resp4.data)
            self.assertIn("Request was throttled", str(resp4.data["detail"]))

    def test_auth_rate_throttle_blocks_credential_stuffing(self):
        """
        Tests that rapid requests to /login/ are throttled after limit to protect against brute forcing.
        """
        from unittest.mock import patch
        with patch.object(AuthRateThrottle, "get_rate", return_value="2/minute"):
            # Exceed auth rate limit on /api/v1/auth/login/
            for _ in range(2):
                self.client.post(
                    "/api/v1/auth/login/",
                    {"email": "bad@dev.com", "password": "wrong"},
                    format="json",
                )

            # 3rd request must be blocked with HTTP 429
            resp = self.client.post(
                "/api/v1/auth/login/",
                {"email": "bad@dev.com", "password": "wrong"},
                format="json",
            )
            self.assertEqual(resp.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
