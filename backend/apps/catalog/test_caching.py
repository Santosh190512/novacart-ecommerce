"""
Comprehensive Automated Tests for Redis Caching, Cache-Aside,
Cache Invalidation, Penetration Defense, and Stampede Mitigation.
"""
from decimal import Decimal
from django.core.cache import cache
from django.test import TransactionTestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.users.models import User
from apps.catalog.models import Category, Product, ProductImage
from common.caching import (
    NULL_SENTINEL,
    get_or_set_cache_aside,
    make_cache_key,
)


class CatalogCachingTests(TransactionTestCase):
    """
    Uses TransactionTestCase so that `transaction.on_commit` hooks
    trigger realistically during tests.
    """

    def setUp(self):
        cache.clear()
        self.client = APIClient()

        # Create Category
        self.category = Category.objects.create(
            name="Mechanical Keyboards",
            description="Premium mechanical keyboards for developers.",
        )

        # Create Product
        self.product = Product.objects.create(
            category=self.category,
            name="Keychron Q1 Max",
            sku="KC-Q1-MAX",
            base_price=Decimal("199.99"),
            discount_price=Decimal("179.99"),
            stock_quantity=20,
            is_active=True,
            is_featured=True,
        )

        # Create ProductImage
        self.image = ProductImage.objects.create(
            product=self.product,
            image_url="https://images.unsplash.com/photo-keychron?w=600",
            alt_text="Keychron Q1 Max top view",
            is_primary=True,
        )

    def tearDown(self):
        cache.clear()

    def test_product_detail_cache_hit_and_miss(self):
        """
        1. First GET request is a cache miss and executes DB queries.
        2. Second GET request is a cache hit and executes ZERO SQL queries.
        """
        url = f"/api/v1/catalog/products/{self.product.slug}/"

        # Request 1: Cache Miss -> Queries DB
        res1 = self.client.get(url)
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertEqual(res1.data["name"], "Keychron Q1 Max")
        self.assertEqual(res1.data["effective_price"], "179.99")

        # Request 2: Cache Hit -> ZERO SQL queries!
        with self.assertNumQueries(0):
            res2 = self.client.get(url)
            self.assertEqual(res2.status_code, status.HTTP_200_OK)
            self.assertEqual(res2.data["name"], "Keychron Q1 Max")
            self.assertEqual(res2.data["effective_price"], "179.99")

    def test_product_list_cache_hit_and_miss(self):
        """
        1. First GET request for catalog products populates Redis.
        2. Second identical GET request executes ZERO SQL queries.
        """
        url = "/api/v1/catalog/products/?in_stock=true"

        # Request 1: Cache Miss
        res1 = self.client.get(url)
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(res1.data["count"], 1)

        # Request 2: Cache Hit -> ZERO SQL queries!
        with self.assertNumQueries(0):
            res2 = self.client.get(url)
            self.assertEqual(res2.status_code, status.HTTP_200_OK)
            self.assertEqual(res2.data["count"], res1.data["count"])

    def test_product_update_invalidates_cache(self):
        """
        Updating a Product invalidates its cached detail and listing.
        Subsequent request fetches the fresh updated price.
        """
        url = f"/api/v1/catalog/products/{self.product.slug}/"

        # Populate cache
        res1 = self.client.get(url)
        self.assertEqual(res1.data["base_price"], "199.99")

        # Update product price in database
        self.product.base_price = Decimal("249.99")
        self.product.discount_price = Decimal("229.99")
        self.product.save()

        # Next request must fetch fresh data from DB, not stale cache
        res2 = self.client.get(url)
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertEqual(res2.data["base_price"], "249.99")
        self.assertEqual(res2.data["effective_price"], "229.99")

    def test_product_deletion_invalidates_cache(self):
        """
        Deleting a product purges its cache and returns 404 on next access.
        """
        url = f"/api/v1/catalog/products/{self.product.slug}/"

        # Populate cache
        _ = self.client.get(url)

        # Delete product
        self.product.delete()

        # Detail page returns 404
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_category_list_cache_hit_and_invalidation(self):
        """
        Category listing caches response and invalidates when a new category is saved.
        """
        url = "/api/v1/catalog/categories/"

        # Request 1: Cache Miss
        res1 = self.client.get(url)
        self.assertEqual(res1.status_code, status.HTTP_200_OK)

        # Request 2: Cache Hit -> 0 queries
        with self.assertNumQueries(0):
            res2 = self.client.get(url)
            self.assertEqual(res2.status_code, status.HTTP_200_OK)

        # Create new category -> triggers invalidation
        Category.objects.create(name="Gaming Keycaps")

        # Next request fetches fresh category list with new item
        res3 = self.client.get(url)
        self.assertEqual(res3.status_code, status.HTTP_200_OK)
        names = [c["name"] for c in res3.data["results"]]
        self.assertIn("Gaming Keycaps", names)

    def test_cache_penetration_defense_sentinel(self):
        """
        Cache Penetration Defense:
        Requesting a non-existent product slug caches NULL_SENTINEL.
        The second request returns 404 with ZERO SQL queries.
        """
        missing_url = "/api/v1/catalog/products/does-not-exist-xyz-9999/"

        # Request 1: 404 Not Found (queries DB, caches sentinel)
        res1 = self.client.get(missing_url)
        self.assertEqual(res1.status_code, status.HTTP_404_NOT_FOUND)

        # Verify Sentinel is in Redis
        cache_key = make_cache_key("catalog:products:detail", "does-not-exist-xyz-9999")
        self.assertEqual(cache.get(cache_key), NULL_SENTINEL)

        # Request 2: Returns 404 with ZERO database queries!
        with self.assertNumQueries(0):
            res2 = self.client.get(missing_url)
            self.assertEqual(res2.status_code, status.HTTP_404_NOT_FOUND)

    def test_cache_stampede_mutex_lock(self):
        """
        Cache Stampede (Thundering Herd) Defense:
        Ensures `get_or_set_cache_aside` acquires the distributed lock,
        computes the value once, and stores it in Redis.
        """
        call_count = 0

        def expensive_computation():
            nonlocal call_count
            call_count += 1
            return {"result": 42}

        key = "test:stampede:sample_key"

        # First call: computes and sets cache
        val1 = get_or_set_cache_aside(key, expensive_computation, base_ttl=60, use_stampede_lock=True)
        self.assertEqual(val1, {"result": 42})
        self.assertEqual(call_count, 1)

        # Second call: reads from cache without recomputing
        val2 = get_or_set_cache_aside(key, expensive_computation, base_ttl=60, use_stampede_lock=True)
        self.assertEqual(val2, {"result": 42})
        self.assertEqual(call_count, 1)  # NOT incremented!
