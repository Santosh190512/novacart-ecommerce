"""
Django Admin configuration for Category, Product, and ProductImage.
Optimizes admin queryset loading using `select_related` to prevent N+1 queries.
"""
from django.contrib import admin

from .models import Category, Product, ProductImage


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "parent", "is_active", "public_id", "created_at"]
    list_filter = ["is_active", "parent"]
    search_fields = ["name", "slug", "description"]
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ["public_id", "created_at", "updated_at"]
    list_select_related = ["parent"]


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1
    fields = ["image_url", "alt_text", "is_primary", "display_order", "public_id"]
    readonly_fields = ["public_id"]


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "sku",
        "category",
        "base_price",
        "discount_price",
        "stock_quantity",
        "is_active",
        "is_featured",
    ]
    list_filter = ["is_active", "is_featured", "category"]
    search_fields = ["name", "sku", "slug", "description"]
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ["public_id", "created_at", "updated_at"]
    list_select_related = ["category"]
    inlines = [ProductImageInline]
