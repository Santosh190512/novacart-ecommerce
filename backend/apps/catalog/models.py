"""
Database Models for the Product Catalog (apps.catalog):
1. Category: Self-referential hierarchical category tree (Adjacency List pattern).
2. Product: Single-SKU catalog item with fixed-point Decimal pricing, optimistic locking
   `version` column, JSONB attributes, B-Tree/Composite/Partial/Covering/GIN indexes,
   and PostgreSQL CheckConstraints.
3. ProductImage: 1-to-Many gallery images supporting both URLs and validated file uploads,
   with a PostgreSQL Partial Unique Constraint ensuring at most one primary image per product.
"""
from decimal import Decimal
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F, Q
from django.utils.text import slugify

from common.caching import invalidate_category_caches, invalidate_product_caches
from common.models import TimeStampedModel


class Category(TimeStampedModel):
    """
    Hierarchical Product Category using the Adjacency List pattern (`parent` FK to `self`).
    """

    name = models.CharField(
        max_length=120,
        unique=True,
        help_text="Unique human-readable category name (e.g., 'Mechanical Keyboards').",
    )
    slug = models.SlugField(
        max_length=140,
        unique=True,
        db_index=True,
        blank=True,
        help_text="URL-safe identifier auto-generated from name if omitted.",
    )
    description = models.TextField(blank=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subcategories",
        help_text="Optional parent category for hierarchical category trees.",
    )
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Inactive categories are hidden from customer storefront navigation.",
    )

    class Meta:
        db_table = "catalog_categories"
        verbose_name = "Category"
        verbose_name_plural = "Categories"
        ordering = ["name"]
        indexes = [
            models.Index(
                fields=["parent", "is_active"],
                name="idx_category_parent_active",
            ),
        ]

    def clean(self):
        if self.pk and self.parent_id == self.pk:
            raise ValidationError({"parent": "A category cannot be its own parent."})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        self.full_clean()
        super().save(*args, **kwargs)
        invalidate_category_caches(self.slug)

    def delete(self, *args, **kwargs):
        slug = self.slug
        res = super().delete(*args, **kwargs)
        invalidate_category_caches(slug)
        return res

    def __str__(self) -> str:
        if self.parent:
            return f"{self.parent.name} -> {self.name}"
        return self.name


class Product(TimeStampedModel):
    """
    Core E-Commerce Product model.
    Demonstrates:
    - Fixed-point Decimal pricing + DB CheckConstraints.
    - Optimistic Locking via `version` field (complementing `select_for_update` pessimistic locks).
    - Composite B-Tree, Partial Index, Covering Index (`INCLUDE`), and GIN indexes.
    """

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
        help_text="PROTECT prevents deleting a category that still contains products.",
    )
    name = models.CharField(max_length=255, db_index=True)
    slug = models.SlugField(max_length=280, unique=True, db_index=True, blank=True)
    sku = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        help_text="Unique Stock Keeping Unit identifier (e.g., 'NV-KB-001').",
    )
    description = models.TextField(blank=True)
    base_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Regular MRP / base selling price before discounts.",
    )
    discount_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Optional promotional price; must be <= base_price.",
    )
    stock_quantity = models.PositiveIntegerField(
        default=0,
        help_text="Available inventory units in stock.",
    )
    version = models.PositiveIntegerField(
        default=1,
        help_text="Optimistic locking version counter incremented on concurrent-sensitive updates.",
    )
    attributes = models.JSONField(
        default=dict,
        blank=True,
        help_text="Flexible technical specifications stored as PostgreSQL JSONB.",
    )
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Soft-visibility toggle; false hides product from public catalog.",
    )
    is_featured = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Featured products are highlighted on the storefront home page.",
    )

    class Meta:
        db_table = "catalog_products"
        verbose_name = "Product"
        verbose_name_plural = "Products"
        ordering = ["-created_at"]
        indexes = [
            # Composite B-Tree Indexes
            models.Index(
                fields=["category", "is_active"],
                name="idx_product_cat_active",
            ),
            models.Index(
                fields=["is_active", "base_price"],
                name="idx_product_active_price",
            ),
            models.Index(
                fields=["is_active", "-created_at"],
                name="idx_prod_active_created",
            ),
            models.Index(
                fields=["category", "is_active", "-created_at"],
                name="idx_prod_cat_act_created",
            ),
            models.Index(
                fields=["is_featured", "is_active", "-created_at"],
                name="idx_prod_feat_act_created",
            ),
            # PostgreSQL Covering Index (INCLUDE columns enable Index-Only Scans without heap fetch)
            models.Index(
                fields=["is_active", "base_price"],
                include=["name", "slug", "discount_price"],
                name="idx_prod_active_price_cover",
            ),
            # PostgreSQL Partial Index (only indexes active, in-stock products -> smaller & faster B-Tree)
            models.Index(
                fields=["-created_at"],
                condition=Q(is_active=True, stock_quantity__gt=0),
                name="idx_prod_instock_partial",
            ),
            # PostgreSQL GIN Index on JSONB attributes (`attributes @> {...}`)
            GinIndex(
                fields=["attributes"],
                name="idx_prod_attributes_gin",
            ),
            # PostgreSQL GIN Full-Text Search index on name + description
            GinIndex(
                SearchVector("name", "description", config="english"),
                name="idx_prod_fulltext_gin",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(base_price__gte=Decimal("0.00")),
                name="chk_product_base_price_positive",
            ),
            models.CheckConstraint(
                condition=Q(discount_price__isnull=True)
                | (
                    Q(discount_price__gte=Decimal("0.00"))
                    & Q(discount_price__lte=F("base_price"))
                ),
                name="chk_product_discount_valid",
            ),
        ]

    @property
    def effective_price(self) -> Decimal:
        """Returns the active selling price (discount_price if set, otherwise base_price)."""
        if self.discount_price is not None:
            return self.discount_price
        return self.base_price

    @property
    def in_stock(self) -> bool:
        """Returns True if at least 1 unit is available."""
        return self.stock_quantity > 0

    def clean(self):
        if self.base_price is not None and self.base_price < Decimal("0.00"):
            raise ValidationError({"base_price": "Base price cannot be negative."})
        if self.discount_price is not None:
            if self.discount_price < Decimal("0.00"):
                raise ValidationError({"discount_price": "Discount price cannot be negative."})
            if self.base_price is not None and self.discount_price > self.base_price:
                raise ValidationError(
                    {"discount_price": "Discount price cannot exceed base price."}
                )

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        if self.sku:
            self.sku = self.sku.strip().upper()
        self.full_clean()
        super().save(*args, **kwargs)
        cat_slug = self.category.slug if self.category_id else None
        invalidate_product_caches(self.slug, cat_slug)

    def delete(self, *args, **kwargs):
        slug = self.slug
        cat_slug = self.category.slug if self.category_id else None
        res = super().delete(*args, **kwargs)
        invalidate_product_caches(slug, cat_slug)
        return res

    def __str__(self) -> str:
        return f"{self.name} ({self.sku})"


class ProductImage(TimeStampedModel):
    """
    Product gallery images (1 Product -> Many ProductImages).
    Supports external `image_url` OR uploaded `image_file` (multipart file upload).
    Enforces a single primary image per product via Partial Unique Constraint.
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image_url = models.URLField(max_length=500, blank=True)
    image_file = models.ImageField(
        upload_to="products/",
        null=True,
        blank=True,
        help_text="Uploaded product image file (stored under MEDIA_ROOT/products/).",
    )
    alt_text = models.CharField(max_length=255, blank=True)
    is_primary = models.BooleanField(default=False)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "catalog_product_images"
        verbose_name = "Product Image"
        verbose_name_plural = "Product Images"
        ordering = ["-is_primary", "display_order", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["product"],
                condition=Q(is_primary=True),
                name="unique_primary_image_per_product",
            )
        ]

    @property
    def resolved_url(self) -> str:
        """Returns uploaded file URL when present, else external image_url."""
        if self.image_file:
            return self.image_file.url
        return self.image_url

    def save(self, *args, **kwargs):
        with transaction.atomic():
            Product.objects.select_for_update().filter(pk=self.product_id).first()
            existing_primary = ProductImage.objects.filter(
                product_id=self.product_id, is_primary=True
            ).exclude(pk=self.pk)

            if self.is_primary:
                existing_primary.update(is_primary=False)
            elif not existing_primary.exists():
                self.is_primary = True

            super().save(*args, **kwargs)
        if self.product_id:
            prod_slug = getattr(self.product, "slug", None)
            if prod_slug:
                invalidate_product_caches(prod_slug)

    def delete(self, *args, **kwargs):
        prod_slug = getattr(self.product, "slug", None) if self.product_id else None
        res = super().delete(*args, **kwargs)
        if prod_slug:
            invalidate_product_caches(prod_slug)
        return res

    def __str__(self) -> str:
        primary_tag = " [PRIMARY]" if self.is_primary else ""
        return f"Image for {self.product.sku}{primary_tag}"
