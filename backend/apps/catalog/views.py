"""
REST API Views for Categories and Products.

Demonstrates Core Backend & DBMS Concepts:
1. Solving the N+1 Query Problem using `select_related("category")` (SQL INNER JOIN)
   and `prefetch_related("images")` (2nd query joined in Python memory).
2. SQL `COALESCE(discount_price, base_price)` annotation for accurate effective-price filtering and sorting.
3. Role-Based Access Control (RBAC) via `IsAdminRoleOrReadOnly`.
4. Referential Integrity handling (`ProtectedError` when attempting to delete a category with products).
"""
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

from common.pagination import ProductCursorPagination, StandardResultsSetPagination
from common.permissions import IsAdminRoleOnly, IsAdminRoleOrReadOnly, is_admin_user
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
from .models import Category, Product
from .serializers import (
    CategorySerializer,
    ProductDetailSerializer,
    ProductImageSerializer,
    ProductImageUploadSerializer,
    ProductListSerializer,
)


def parse_price_param(raw_value: str | None, field_name: str) -> Decimal | None:
    """
    Validates that a query string price parameter (`min_price` or `max_price`)
    is a valid non-negative Decimal. Raises HTTP 400 ValidationError if invalid.
    """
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
    """
    Shared base queryset for Category views:
    - Uses `select_related` and `prefetch_related` to avoid N+1 queries.
    - Annotates active product count.
    - Hides inactive categories from non-admin users.
    """
    queryset = (
        Category.objects.select_related("parent")
        .prefetch_related("subcategories")
        .annotate(product_count=Count("products", filter=Q(products__is_active=True)))
        .order_by("name")
    )
    if not is_admin_user(user):
        queryset = queryset.filter(is_active=True)
    return queryset


class CategoryListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/catalog/categories/ -> Public paginated list of categories
    POST /api/v1/catalog/categories/ -> Admin-only creation of a new category
    """

    serializer_class = CategorySerializer
    permission_classes = [IsAdminRoleOrReadOnly]

    def get_queryset(self):
        queryset = get_category_queryset_for_user(self.request.user)
        root_only = self.request.query_params.get("root_only", "").lower()
        if root_only in ("true", "1"):
            queryset = queryset.filter(parent__isnull=True)
        return queryset

    def list(self, request, *args, **kwargs):
        if is_admin_user(request.user):
            return mark_private_no_store(super().list(request, *args, **kwargs))

        root_only = request.query_params.get("root_only", "").lower() in ("true", "1")
        cache_key = "catalog:categories:list:root" if root_only else "catalog:categories:list:all"

        def _fetch():
            queryset = self.filter_queryset(self.get_queryset())
            page = self.paginate_queryset(queryset)
            if page is not None:
                serializer = self.get_serializer(page, many=True)
                return self.get_paginated_response(serializer.data).data
            serializer = self.get_serializer(queryset, many=True)
            return serializer.data

        data = get_or_set_cache_aside(
            cache_key,
            _fetch,
            base_ttl=CATEGORY_LIST_TTL,
            use_stampede_lock=True,
        )
        return build_cached_http_response(request, data, max_age=120)


class CategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET    /api/v1/catalog/categories/<slug:slug>/ -> Public category details
    PUT    /api/v1/catalog/categories/<slug:slug>/ -> Admin-only full update
    PATCH  /api/v1/catalog/categories/<slug:slug>/ -> Admin-only partial update
    DELETE /api/v1/catalog/categories/<slug:slug>/ -> Admin-only deletion (protected if products exist)
    """

    serializer_class = CategorySerializer
    permission_classes = [IsAdminRoleOrReadOnly]
    lookup_field = "slug"

    def get_queryset(self):
        return get_category_queryset_for_user(self.request.user)

    def retrieve(self, request, *args, **kwargs):
        if is_admin_user(request.user):
            return mark_private_no_store(super().retrieve(request, *args, **kwargs))

        slug = kwargs.get("slug")
        cache_key = make_cache_key("catalog:categories:detail", slug)

        def _fetch():
            try:
                instance = self.get_queryset().get(slug=slug)
            except Category.DoesNotExist:
                return None
            serializer = self.get_serializer(instance)
            return serializer.data

        data = get_or_set_cache_aside(
            cache_key,
            _fetch,
            base_ttl=CATEGORY_DETAIL_TTL,
            use_stampede_lock=True,
        )
        if data is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return build_cached_http_response(request, data, max_age=120)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except ProtectedError:
            return Response(
                {
                    "detail": (
                        f"Cannot delete category '{instance.name}' because it still contains products. "
                        "Reassign or delete its products first."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProductListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/catalog/products/        -> Public list with search, filtering, sorting & pagination
    GET  /api/v1/catalog/products/search/ -> Alias endpoint for product search
    POST /api/v1/catalog/products/        -> Admin-only product creation
    """

    permission_classes = [IsAdminRoleOrReadOnly]

    SORT_OPTIONS = {
        "newest": "-created_at",
        "oldest": "created_at",
        "price_asc": "calculated_price",
        "price_desc": "-calculated_price",
        "name_asc": "name",
        "name_desc": "-name",
    }

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ProductDetailSerializer
        return ProductListSerializer

    @property
    def paginator(self):
        """
        Supports both Offset Pagination (default: `?page=1`) and
        Keyset / Cursor Pagination (`?pagination=cursor`) for O(1) deep-page seeks.
        """
        if not hasattr(self, "_paginator"):
            mode = self.request.query_params.get("pagination", "offset").strip().lower()
            if mode == "cursor":
                self._paginator = ProductCursorPagination()
            else:
                self._paginator = StandardResultsSetPagination()
        return self._paginator

    def get_queryset(self):
        queryset = (
            Product.objects.select_related("category")
            .prefetch_related("images")
            .annotate(calculated_price=Coalesce("discount_price", "base_price"))
        )

        if not is_admin_user(self.request.user):
            queryset = queryset.filter(is_active=True, category__is_active=True)

        params = self.request.query_params

        # 1. Keyword Search (?q= or ?search=). Supports optional PostgreSQL GIN full-text mode (?search_mode=fulltext)
        search_query = (params.get("q") or params.get("search") or "").strip()
        search_mode = params.get("search_mode", "icontains").strip().lower()
        if search_query:
            if search_mode == "fulltext":
                queryset = queryset.annotate(
                    search_vec=SearchVector("name", "description", config="english")
                ).filter(search_vec=SearchQuery(search_query, config="english"))
            else:
                queryset = queryset.filter(
                    Q(name__icontains=search_query)
                    | Q(sku__icontains=search_query)
                    | Q(description__icontains=search_query)
                    | Q(category__name__icontains=search_query)
                )

        # 1b. JSONB Attribute Containment Filter (?attr_key=brand&attr_value=NovaCart) backed by GIN index
        attr_key = (params.get("attr_key") or "").strip()
        attr_value = (params.get("attr_value") or "").strip()
        if attr_key and attr_value:
            queryset = queryset.filter(attributes__contains={attr_key: attr_value})

        # 2. Category Filter (?category=<slug>) — matches category or its subcategories
        category_slug = (params.get("category") or "").strip()
        if category_slug:
            queryset = queryset.filter(
                Q(category__slug=category_slug)
                | Q(category__parent__slug=category_slug)
            )

        # 3. Price Range Filter (?min_price= & ?max_price=)
        min_price = parse_price_param(params.get("min_price"), "min_price")
        max_price = parse_price_param(params.get("max_price"), "max_price")

        if min_price is not None and max_price is not None and min_price > max_price:
            raise ValidationError({"price_range": "min_price cannot be greater than max_price."})
        if min_price is not None:
            queryset = queryset.filter(calculated_price__gte=min_price)
        if max_price is not None:
            queryset = queryset.filter(calculated_price__lte=max_price)

        # 4. Availability & Featured Filters (?in_stock=true & ?is_featured=true)
        in_stock = params.get("in_stock", "").strip().lower()
        if in_stock in ("true", "1"):
            queryset = queryset.filter(stock_quantity__gt=0)
        elif in_stock in ("false", "0"):
            queryset = queryset.filter(stock_quantity=0)

        is_featured = params.get("is_featured", "").strip().lower()
        if is_featured in ("true", "1"):
            queryset = queryset.filter(is_featured=True)
        elif is_featured in ("false", "0"):
            queryset = queryset.filter(is_featured=False)

        # 5. Sorting (?sort=newest|price_asc|price_desc|name_asc)
        sort_key = (params.get("sort") or params.get("ordering") or "newest").strip()
        if sort_key not in self.SORT_OPTIONS:
            allowed = ", ".join(self.SORT_OPTIONS.keys())
            raise ValidationError({"sort": f"Invalid sort option '{sort_key}'. Allowed: {allowed}"})

        return queryset.order_by(self.SORT_OPTIONS[sort_key], "-id")

    def list(self, request, *args, **kwargs):
        if is_admin_user(request.user):
            return mark_private_no_store(super().list(request, *args, **kwargs))

        cache_key = make_query_hash_cache_key("catalog:products:list", request.query_params.dict())

        def _fetch():
            queryset = self.filter_queryset(self.get_queryset())
            page = self.paginate_queryset(queryset)
            if page is not None:
                serializer = self.get_serializer(page, many=True)
                return self.get_paginated_response(serializer.data).data
            serializer = self.get_serializer(queryset, many=True)
            return serializer.data

        data = get_or_set_cache_aside(
            cache_key,
            _fetch,
            base_ttl=PRODUCT_LIST_TTL,
            use_stampede_lock=True,
        )
        return build_cached_http_response(request, data, max_age=60)


class ProductDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET    /api/v1/catalog/products/<slug:slug>/ -> Public product details
    PUT    /api/v1/catalog/products/<slug:slug>/ -> Admin-only full update
    PATCH  /api/v1/catalog/products/<slug:slug>/ -> Admin-only partial update
    DELETE /api/v1/catalog/products/<slug:slug>/ -> Admin-only deletion
    """

    serializer_class = ProductDetailSerializer
    permission_classes = [IsAdminRoleOrReadOnly]
    lookup_field = "slug"

    def get_queryset(self):
        queryset = Product.objects.select_related("category").prefetch_related("images")
        if not is_admin_user(self.request.user):
            queryset = queryset.filter(is_active=True, category__is_active=True)
        return queryset

    def retrieve(self, request, *args, **kwargs):
        if is_admin_user(request.user):
            return mark_private_no_store(super().retrieve(request, *args, **kwargs))

        slug = kwargs.get("slug")
        cache_key = make_cache_key("catalog:products:detail", slug)

        def _fetch():
            try:
                instance = self.get_queryset().get(slug=slug)
            except Product.DoesNotExist:
                return None
            serializer = self.get_serializer(instance)
            return serializer.data

        data = get_or_set_cache_aside(
            cache_key,
            _fetch,
            base_ttl=PRODUCT_DETAIL_TTL,
            use_stampede_lock=True,
        )
        if data is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return build_cached_http_response(request, data, max_age=60)


class ProductImageUploadView(APIView):
    """
    POST /api/v1/catalog/products/<slug:slug>/images/
    Admin-only multipart image file upload endpoint (<= 5MB, Pillow validated).
    """

    permission_classes = [permissions.IsAuthenticated, IsAdminRoleOnly]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, slug):
        product = get_object_or_404(Product, slug=slug)
        serializer = ProductImageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        image_obj = serializer.save(product=product)
        return Response(
            ProductImageSerializer(image_obj).data,
            status=status.HTTP_201_CREATED,
        )
