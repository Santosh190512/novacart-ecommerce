"""
Celery Tasks for Catalog Cache Warming (Phase 9 — Caching Fundamentals).

Cache Warming proactively populates Redis with hot catalog pages (categories,
featured products, top product detail views) before user traffic hits after a
deployment, cache flush, or Redis restart. This prevents cold-start DB spikes.
"""
import logging
from celery import shared_task
from django.core.cache import cache
from django.db.models import Count, Q

from common.caching import (
    CATEGORY_LIST_TTL,
    PRODUCT_DETAIL_TTL,
    PRODUCT_LIST_TTL,
    jitter_ttl,
    make_cache_key,
    make_query_hash_cache_key,
)
from .models import Category, Product
from .serializers import CategorySerializer, ProductDetailSerializer, ProductListSerializer

logger = logging.getLogger(__name__)


def warm_catalog_cache(product_limit: int = 20) -> dict:
    """
    Pre-warms high-traffic public catalog keys in Redis:
    1. All active categories & root-only categories.
    2. Default first-page product listing & featured product listing.
    3. Top `product_limit` featured/newest product detail pages.
    """
    warmed_keys = []

    # 1. Warm active category lists (all & root-only)
    base_cat_qs = (
        Category.objects.filter(is_active=True)
        .select_related("parent")
        .prefetch_related("subcategories")
        .annotate(product_count=Count("products", filter=Q(products__is_active=True)))
        .order_by("name")
    )
    all_cats = list(base_cat_qs[:12])
    root_cats = list(base_cat_qs.filter(parent__isnull=True)[:12])

    all_cats_payload = {
        "count": base_cat_qs.count(),
        "next": None,
        "previous": None,
        "results": CategorySerializer(all_cats, many=True).data,
    }
    root_cats_payload = {
        "count": base_cat_qs.filter(parent__isnull=True).count(),
        "next": None,
        "previous": None,
        "results": CategorySerializer(root_cats, many=True).data,
    }
    cache.set("catalog:categories:list:all", all_cats_payload, timeout=jitter_ttl(CATEGORY_LIST_TTL))
    cache.set("catalog:categories:list:root", root_cats_payload, timeout=jitter_ttl(CATEGORY_LIST_TTL))
    warmed_keys.extend(["catalog:categories:list:all", "catalog:categories:list:root"])

    # 2. Warm default product listing & featured listing
    active_products_qs = (
        Product.objects.filter(is_active=True, category__is_active=True)
        .select_related("category")
        .prefetch_related("images")
        .order_by("-created_at", "-id")
    )
    default_list_key = make_query_hash_cache_key("catalog:products:list", {})
    default_page = list(active_products_qs[:12])
    cache.set(
        default_list_key,
        {
            "count": active_products_qs.count(),
            "next": None,
            "previous": None,
            "results": ProductListSerializer(default_page, many=True).data,
        },
        timeout=jitter_ttl(PRODUCT_LIST_TTL),
    )
    warmed_keys.append(default_list_key)

    featured_qs = active_products_qs.filter(is_featured=True)
    featured_list_key = make_query_hash_cache_key("catalog:products:list", {"is_featured": "true"})
    featured_page = list(featured_qs[:12])
    cache.set(
        featured_list_key,
        {
            "count": featured_qs.count(),
            "next": None,
            "previous": None,
            "results": ProductListSerializer(featured_page, many=True).data,
        },
        timeout=jitter_ttl(PRODUCT_LIST_TTL),
    )
    warmed_keys.append(featured_list_key)

    # 3. Warm hot product detail pages (featured first, then newest)
    hot_products = list(active_products_qs.order_by("-is_featured", "-created_at")[:product_limit])
    for prod in hot_products:
        key = make_cache_key("catalog:products:detail", prod.slug)
        cache.set(key, ProductDetailSerializer(prod).data, timeout=jitter_ttl(PRODUCT_DETAIL_TTL))
        warmed_keys.append(key)

    logger.info("[CacheWarm] Warmed %d catalog cache keys.", len(warmed_keys))
    return {
        "warmed_count": len(warmed_keys),
        "products_warmed": len(hot_products),
    }


@shared_task(bind=True, max_retries=2, time_limit=120, soft_time_limit=90)
def warm_catalog_cache_task(self, product_limit: int = 20):
    """Scheduled Celery Beat task to keep hot catalog keys warm in Redis."""
    return warm_catalog_cache(product_limit=product_limit)
