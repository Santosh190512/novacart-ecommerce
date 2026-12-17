"""Celery Beat task to pre-warm hot catalog keys in Redis."""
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


def _page_payload(qs, serializer_cls, limit: int = 12) -> dict:
    return {
        "count": qs.count(),
        "next": None,
        "previous": None,
        "results": serializer_cls(list(qs[:limit]), many=True).data,
    }


def warm_catalog_cache(product_limit: int = 20) -> dict:
    """Populate Redis with active categories, product lists, and top product details."""
    warmed = 0

    cat_qs = (
        Category.objects.filter(is_active=True)
        .select_related("parent")
        .prefetch_related("subcategories")
        .annotate(product_count=Count("products", filter=Q(products__is_active=True)))
        .order_by("name")
    )
    cache.set("catalog:categories:list:all", _page_payload(cat_qs, CategorySerializer), timeout=jitter_ttl(CATEGORY_LIST_TTL))
    cache.set(
        "catalog:categories:list:root",
        _page_payload(cat_qs.filter(parent__isnull=True), CategorySerializer),
        timeout=jitter_ttl(CATEGORY_LIST_TTL),
    )
    warmed += 2

    prod_qs = (
        Product.objects.filter(is_active=True, category__is_active=True)
        .select_related("category")
        .prefetch_related("images")
        .order_by("-created_at", "-id")
    )
    cache.set(
        make_query_hash_cache_key("catalog:products:list", {}),
        _page_payload(prod_qs, ProductListSerializer),
        timeout=jitter_ttl(PRODUCT_LIST_TTL),
    )
    cache.set(
        make_query_hash_cache_key("catalog:products:list", {"is_featured": "true"}),
        _page_payload(prod_qs.filter(is_featured=True), ProductListSerializer),
        timeout=jitter_ttl(PRODUCT_LIST_TTL),
    )
    warmed += 2

    hot_products = list(prod_qs.order_by("-is_featured", "-created_at")[:product_limit])
    for prod in hot_products:
        key = make_cache_key("catalog:products:detail", prod.slug)
        cache.set(key, ProductDetailSerializer(prod).data, timeout=jitter_ttl(PRODUCT_DETAIL_TTL))
        warmed += 1

    logger.info("[CacheWarm] Warmed %d catalog cache keys.", warmed)
    return {"warmed_count": warmed, "products_warmed": len(hot_products)}


@shared_task(bind=True, max_retries=2, time_limit=120, soft_time_limit=90)
def warm_catalog_cache_task(self, product_limit: int = 20):
    return warm_catalog_cache(product_limit=product_limit)
