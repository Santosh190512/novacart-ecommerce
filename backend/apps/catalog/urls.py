"""
URL routing for the Catalog API (/api/v1/catalog/).
"""
from django.urls import path

from .views import (
    CategoryDetailView,
    CategoryListCreateView,
    ProductDetailView,
    ProductImageUploadView,
    ProductListCreateView,
)

app_name = "catalog"

urlpatterns = [
    # Category Endpoints
    path("categories/", CategoryListCreateView.as_view(), name="category-list"),
    path("categories/<slug:slug>/", CategoryDetailView.as_view(), name="category-detail"),

    # Product Endpoints (List, Search, Filter, Detail, File Upload, Admin CRUD)
    path("products/", ProductListCreateView.as_view(), name="product-list"),
    path("products/search/", ProductListCreateView.as_view(), name="product-search"),
    path("products/<slug:slug>/", ProductDetailView.as_view(), name="product-detail"),
    path("products/<slug:slug>/images/", ProductImageUploadView.as_view(), name="product-image-upload"),
]
