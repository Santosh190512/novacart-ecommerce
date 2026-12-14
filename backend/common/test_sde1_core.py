"""
Automated Tests for SDE-1 Core Engineering Capabilities:
- OpenAPI 3.0 Schema & Swagger UI (`/api/v1/schema/`, `/api/v1/docs/`)
- Security Headers Middleware
- Token Bucket Rate Limiter (`RedisTokenBucketRateThrottle`)
- Cursor Pagination & PostgreSQL Full-Text Search
- Multipart Product Image File Upload (`POST /api/v1/catalog/products/<slug>/images/`)
- Admin Operational Metrics (`/api/v1/ops/metrics/`) & Health Check (`/api/v1/health/`)
"""
from decimal import Decimal
import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient, APIRequestFactory

from apps.catalog.models import Category, Product
from common.throttling import RedisTokenBucketRateThrottle

User = get_user_model()


class SDE1CoreEngineeringTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.admin = User.objects.create_superuser(email="ops@novacart.dev", password="AdminPassword123!")
        self.customer = User.objects.create_user(email="cust@novacart.dev", password="Password123!")
        self.category = Category.objects.create(name="Peripherals", slug="peripherals")
        for idx in range(1, 5):
            Product.objects.create(
                category=self.category,
                name=f"Wireless Mechanical Keyboard {idx}",
                slug=f"wireless-keyboard-{idx}",
                sku=f"NV-KB-00{idx}",
                description="Ergonomic tactile mechanical switch keyboard",
                base_price=Decimal("100.00") + Decimal(idx * 10),
                stock_quantity=10,
                attributes={"brand": "NovaCart", "switch": "tactile"},
            )

    def tearDown(self):
        cache.clear()

    def test_openapi_schema_and_swagger_ui(self):
        schema_res = self.client.get("/api/v1/schema/")
        self.assertEqual(schema_res.status_code, status.HTTP_200_OK)
        schema = schema_res.json()
        self.assertEqual(schema["openapi"], "3.0.3")
        self.assertIn("/orders/{public_id}/payment-intent/", schema["paths"])
        self.assertIn("/orders/webhooks/payment/{provider}/", schema["paths"])

        docs_res = self.client.get("/api/v1/docs/")
        self.assertEqual(docs_res.status_code, status.HTTP_200_OK)
        self.assertIn(b"SwaggerUIBundle", docs_res.content)

    def test_security_headers_attached_to_responses(self):
        res = self.client.get("/api/v1/health/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res["X-Content-Type-Options"], "nosniff")
        self.assertEqual(res["X-Frame-Options"], "DENY")
        self.assertEqual(res["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertIn("default-src 'self'", res["Content-Security-Policy"])

    def test_cursor_pagination_and_fulltext_search(self):
        cursor_res = self.client.get("/api/v1/catalog/products/?pagination=cursor&page_size=2")
        self.assertEqual(cursor_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(cursor_res.data["results"]), 2)
        self.assertIn("next", cursor_res.data)

        ft_res = self.client.get("/api/v1/catalog/products/?q=tactile&search_mode=fulltext")
        self.assertEqual(ft_res.status_code, status.HTTP_200_OK)
        self.assertEqual(ft_res.data["count"], 4)

    def test_token_bucket_rate_limiter_enforces_capacity(self):
        factory = APIRequestFactory()
        throttle = RedisTokenBucketRateThrottle(capacity=2, refill_rate=0.01, scope="test_bucket")
        request = factory.get("/api/v1/catalog/products/", REMOTE_ADDR="10.0.0.55")
        request.user = None

        self.assertTrue(throttle.allow_request(request, None))
        self.assertTrue(throttle.allow_request(request, None))
        self.assertFalse(throttle.allow_request(request, None))
        self.assertGreaterEqual(throttle.wait(), 1)

    def test_product_image_multipart_file_upload(self):
        temp_media = tempfile.mkdtemp()
        try:
            with override_settings(MEDIA_ROOT=temp_media):
                # Generate valid tiny PNG in memory
                buf = io.BytesIO()
                Image.new("RGB", (10, 10), color="blue").save(buf, format="PNG")
                upload = SimpleUploadedFile("keyboard.png", buf.getvalue(), content_type="image/png")

                # Non-admin blocked -> 403
                self.client.force_authenticate(user=self.customer)
                denied = self.client.post(
                    "/api/v1/catalog/products/wireless-keyboard-1/images/",
                    {"image_file": upload, "alt_text": "Front view"},
                    format="multipart",
                )
                self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

                # Admin allowed -> 201 Created
                buf.seek(0)
                upload_admin = SimpleUploadedFile("keyboard.png", buf.getvalue(), content_type="image/png")
                self.client.force_authenticate(user=self.admin)
                res = self.client.post(
                    "/api/v1/catalog/products/wireless-keyboard-1/images/",
                    {"image_file": upload_admin, "alt_text": "Front view", "is_primary": True},
                    format="multipart",
                )
                self.assertEqual(res.status_code, status.HTTP_201_CREATED)
                self.assertIn("keyboard", res.data["image_url"])
        finally:
            shutil.rmtree(temp_media, ignore_errors=True)

    def test_admin_ops_metrics_endpoint(self):
        self.client.force_authenticate(user=self.customer)
        self.assertEqual(self.client.get("/api/v1/ops/metrics/").status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/ops/metrics/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("redis_cache", res.data)
        self.assertIn("celery_broker", res.data)
        self.assertIn("outbox", res.data)
        self.assertIn("payments", res.data)
