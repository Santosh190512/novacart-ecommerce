"""Category, Product, and Product Image REST API views."""
from decimal import Decimal, InvalidOperation

from django.contrib.postgres.search import SearchQuery, SearchVector
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from common.caching import (
    CATEGORY_DETAIL_TTL,
    CATEGORY_LIST_TTL,
    PRODUCT_DETAIL_TTL,
    PRODUCT_LIST_TTL,
    build_cached_http_response,
    get_or_set_cache_aside,
    make_cache_key,
    make_query_hash_cache_key,
    mark_private_no_store,
)
from common.pagination import ProductCursorPagination, StandardResultsSetPagination
from common.permissions import IsAdminRoleOnly, IsAdminRoleOrReadOnly, is_admin_user
from .models import Category, Product
from .serializers import (
    CategorySerializer,
    ProductDetailSerializer,
    ProductImageSerializer,
    ProductImageUploadSerializer,
    ProductListSerializer,
)

SORT_OPTIONS = {
    "newest": "-created_at",
    "oldest": "created_at",
    "price_asc": "calculated_price",
    "price_desc": "-calculated_price",
    "name_asc": "name",
    "name_desc": "-name",
}


def parse_price_param(raw_value: str | None, field_name: str) -> Decimal | None:
    if raw_value in (None, ""):
        return None
    try:
        price = Decimal(raw_value)
    except InvalidOperation:
        raise ValidationError({field_name: f"{field_name} must be a valid decimal number."})
    if price < Decimal("0.00"):
        raise ValidationError({field_name: f"{field_name} cannot be negative."})
    return price


def get_category_queryset_for_user(user):
    qs = (
        Category.objects.select_related("parent")
        .prefetch_related("subcategories")
        .annotate(product_count=Count("products", filter=Q(products__is_active=True)))
        .order_by("name")
    )
    return qs if is_admin_user(user) else qs.filter(is_active=True)


def _filter_products(qs, params):
    search = (params.get("q") or params.get("search") or "").strip()
    if search:
        if params.get("search_mode", "icontains").strip().lower() == "fulltext":
            qs = qs.annotate(search_vec=SearchVector("name", "description", config="english")).filter(
                search_vec=SearchQuery(search, config="english")
            )
        else:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(sku__icontains=search)
                | Q(description__icontains=search)
                | Q(category__name__icontains=search)
            )

    attr_key = (params.get("attr_key") or "").strip()
    attr_value = (params.get("attr_value") or "").strip()
    if attr_key and attr_value:
        qs = qs.filter(attributes__contains={attr_key: attr_value})

    if category := (params.get("category") or "").strip():
        qs = qs.filter(Q(category__slug=category) | Q(category__parent__slug=category))

    min_price = parse_price_param(params.get("min_price"), "min_price")
    max_price = parse_price_param(params.get("max_price"), "max_price")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ValidationError({"price_range": "min_price cannot be greater than max_price."})
    if min_price is not None:
        qs = qs.filter(calculated_price__gte=min_price)
    if max_price is not None:
        qs = qs.filter(calculated_price__lte=max_price)

    in_stock = params.get("in_stock", "").strip().lower()
    if in_stock in ("true", "1"):
        qs = qs.filter(stock_quantity__gt=0)
    elif in_stock in ("false", "0"):
        qs = qs.filter(stock_quantity=0)

    featured = params.get("is_featured", "").strip().lower()
    if featured in ("true", "1"):
        qs = qs.filter(is_featured=True)
    elif featured in ("false", "0"):
        qs = qs.filter(is_featured=False)

    sort_key = (params.get("sort") or params.get("ordering") or "newest").strip()
    if sort_key not in SORT_OPTIONS:
        raise ValidationError({"sort": f"Invalid sort option '{sort_key}'. Allowed: {', '.join(SORT_OPTIONS)}"})
    return qs.order_by(SORT_OPTIONS[sort_key], "-id")


def _serialize_paginated_list(view):
    qs = view.filter_queryset(view.get_queryset())
    page = view.paginate_queryset(qs)
    if page is not None:
        return view.get_paginated_response(view.get_serializer(page, many=True).data).data
    return view.get_serializer(qs, many=True).data


class CategoryListCreateView(generics.ListCreateAPIView):
    """List categories (cached) or create one (admin only)."""
    serializer_class = CategorySerializer
    permission_classes = [IsAdminRoleOrReadOnly]

    def get_queryset(self):
        qs = get_category_queryset_for_user(self.request.user)
        if self.request.query_params.get("root_only", "").lower() in ("true", "1"):
            qs = qs.filter(parent__isnull=True)
        return qs

    def list(self, request, *args, **kwargs):
        if is_admin_user(request.user):
            return mark_private_no_store(super().list(request, *args, **kwargs))

        root_only = request.query_params.get("root_only", "").lower() in ("true", "1")
        key = "catalog:categories:list:root" if root_only else "catalog:categories:list:all"
        data = get_or_set_cache_aside(key, lambda: _serialize_paginated_list(self), base_ttl=CATEGORY_LIST_TTL)
        return build_cached_http_response(request, data, max_age=120)


class CategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve (cached), update, or delete a category by slug."""
    serializer_class = CategorySerializer
    permission_classes = [IsAdminRoleOrReadOnly]
    lookup_field = "slug"

    def get_queryset(self):
        return get_category_queryset_for_user(self.request.user)

    def retrieve(self, request, *args, **kwargs):
        if is_admin_user(request.user):
            return mark_private_no_store(super().retrieve(request, *args, **kwargs))

        slug = kwargs["slug"]
        def _fetch():
            obj = self.get_queryset().filter(slug=slug).first()
            return self.get_serializer(obj).data if obj else None

        data = get_or_set_cache_aside(make_cache_key("catalog:categories:detail", slug), _fetch, base_ttl=CATEGORY_DETAIL_TTL)
        if data is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return build_cached_http_response(request, data, max_age=120)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except ProtectedError:
            return Response(
                {"detail": f"Cannot delete category '{instance.name}' because it still contains products. Reassign or delete its products first."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProductListCreateView(generics.ListCreateAPIView):
    """List/search/filter products (offset or cursor pagination, cached) or create one."""
    permission_classes = [IsAdminRoleOrReadOnly]
    SORT_OPTIONS = SORT_OPTIONS

    def get_serializer_class(self):
        return ProductDetailSerializer if self.request.method == "POST" else ProductListSerializer

    @property
    def paginator(self):
        if not hasattr(self, "_paginator"):
            mode = self.request.query_params.get("pagination", "offset").strip().lower()
            self._paginator = ProductCursorPagination() if mode == "cursor" else StandardResultsSetPagination()
        return self._paginator

    def get_queryset(self):
        qs = (
            Product.objects.select_related("category")
            .prefetch_related("images")
            .annotate(calculated_price=Coalesce("discount_price", "base_price"))
        )
        if not is_admin_user(self.request.user):
            qs = qs.filter(is_active=True, category__is_active=True)
        return _filter_products(qs, self.request.query_params)

    def list(self, request, *args, **kwargs):
        if is_admin_user(request.user):
            return mark_private_no_store(super().list(request, *args, **kwargs))

        key = make_query_hash_cache_key("catalog:products:list", request.query_params.dict())
        data = get_or_set_cache_aside(key, lambda: _serialize_paginated_list(self), base_ttl=PRODUCT_LIST_TTL)
        return build_cached_http_response(request, data, max_age=60)


class ProductDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve (cached), update, or delete a product by slug."""
    serializer_class = ProductDetailSerializer
    permission_classes = [IsAdminRoleOrReadOnly]
    lookup_field = "slug"

    def get_queryset(self):
        qs = Product.objects.select_related("category").prefetch_related("images")
        return qs if is_admin_user(self.request.user) else qs.filter(is_active=True, category__is_active=True)

    def retrieve(self, request, *args, **kwargs):
        if is_admin_user(request.user):
            return mark_private_no_store(super().retrieve(request, *args, **kwargs))

        slug = kwargs["slug"]
        def _fetch():
            obj = self.get_queryset().filter(slug=slug).first()
            return self.get_serializer(obj).data if obj else None

        data = get_or_set_cache_aside(make_cache_key("catalog:products:detail", slug), _fetch, base_ttl=PRODUCT_DETAIL_TTL)
        if data is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return build_cached_http_response(request, data, max_age=60)


class ProductImageUploadView(APIView):
    """Admin-only multipart image upload for a product (max 5 MB)."""
    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, slug):
        product = get_object_or_404(Product, slug=slug)
        serializer = ProductImageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        image = serializer.save(product=product)
        return Response(ProductImageSerializer(image).data, status=status.HTTP_201_CREATED)
