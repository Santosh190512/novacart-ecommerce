"""
Serializers and ModelSerializers for Categories, Products, and ProductImages.

Key Design Decisions:
1. Never expose sequential integer primary keys (`id`) in API payloads; always expose `public_id` and `slug`.
2. Strictly validate input fields (non-negative prices, `discount_price <= base_price`, valid category slug).
3. Avoid N+1 queries by pairing serializers with `select_related("category")` and `prefetch_related("images")` in views.
"""
from decimal import Decimal
from django.db import transaction
from django.utils.text import slugify
from rest_framework import serializers

from .models import Category, Product, ProductImage


class SubcategorySummarySerializer(serializers.ModelSerializer):
    """Lightweight read-only serializer for nested direct subcategories."""

    class Meta:
        model = Category
        fields = ["public_id", "name", "slug", "description", "is_active"]
        read_only_fields = fields


class CategorySerializer(serializers.ModelSerializer):
    """
    Serializer for listing, retrieving, creating, and updating Categories.
    Allows assigning a parent category via `parent_slug`.
    """

    parent_slug = serializers.SlugRelatedField(
        source="parent",
        slug_field="slug",
        queryset=Category.objects.all(),
        required=False,
        allow_null=True,
    )
    parent_name = serializers.CharField(source="parent.name", read_only=True, default=None)
    subcategories = SubcategorySummarySerializer(many=True, read_only=True)
    product_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Category
        fields = [
            "public_id",
            "name",
            "slug",
            "description",
            "parent_slug",
            "parent_name",
            "is_active",
            "product_count",
            "subcategories",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["public_id", "created_at", "updated_at", "product_count", "subcategories"]
        extra_kwargs = {
            "slug": {"required": False},
        }

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Category name must be at least 2 characters long.")
        return cleaned

    def validate(self, attrs):
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        if self.instance and parent and parent.pk == self.instance.pk:
            raise serializers.ValidationError({"parent_slug": "A category cannot be its own parent."})
        return attrs


class ProductImageSerializer(serializers.ModelSerializer):
    """Serializer for product gallery images (URL or uploaded file)."""

    image_url = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = ProductImage
        fields = [
            "public_id",
            "image_url",
            "alt_text",
            "is_primary",
            "display_order",
        ]
        read_only_fields = ["public_id"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["image_url"] = instance.resolved_url
        return data


class ProductImageUploadSerializer(serializers.ModelSerializer):
    """
    Validated multipart file upload serializer (Phase 18 — File Uploads).
    Enforces max file size (5 MB) and image integrity via Pillow.
    """

    MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB

    class Meta:
        model = ProductImage
        fields = ["public_id", "image_file", "alt_text", "is_primary", "display_order"]
        read_only_fields = ["public_id"]

    def validate_image_file(self, value):
        if value.size > self.MAX_UPLOAD_BYTES:
            raise serializers.ValidationError("Image file size must not exceed 5 MB.")
        return value


class ProductListSerializer(serializers.ModelSerializer):
    """
    Compact, high-performance serializer for Product List, Search, and Filtering endpoints.
    Reads pre-joined `category` and prefetched `images` in memory without triggering extra SQL queries.
    """

    category_name = serializers.CharField(source="category.name", read_only=True)
    category_slug = serializers.CharField(source="category.slug", read_only=True)
    effective_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    in_stock = serializers.BooleanField(read_only=True)
    primary_image = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "public_id",
            "name",
            "slug",
            "sku",
            "category_name",
            "category_slug",
            "base_price",
            "discount_price",
            "effective_price",
            "stock_quantity",
            "in_stock",
            "is_featured",
            "is_active",
            "primary_image",
            "attributes",
            "created_at",
        ]
        read_only_fields = fields

    def get_primary_image(self, obj: Product) -> str | None:
        """
        Iterates over `obj.images.all()` which is already loaded in memory via `prefetch_related('images')`.
        Using `.filter()` here would bypass the prefetch cache and cause an N+1 query!
        """
        images = list(obj.images.all())
        for img in images:
            if img.is_primary:
                return img.resolved_url
        return images[0].resolved_url if images else None


class ProductDetailSerializer(serializers.ModelSerializer):
    """
    Full serializer for Product Detail (`GET`) and Admin Create/Update (`POST`, `PUT`, `PATCH`).
    """

    category_slug = serializers.SlugRelatedField(
        source="category",
        slug_field="slug",
        queryset=Category.objects.all(),
        help_text="Slug of the category this product belongs to.",
    )
    category_name = serializers.CharField(source="category.name", read_only=True)
    effective_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    in_stock = serializers.BooleanField(read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)
    uploaded_images = ProductImageSerializer(
        many=True,
        write_only=True,
        required=False,
        help_text="Optional list of product images to attach during creation or update.",
    )

    class Meta:
        model = Product
        fields = [
            "public_id",
            "name",
            "slug",
            "sku",
            "description",
            "category_slug",
            "category_name",
            "base_price",
            "discount_price",
            "effective_price",
            "stock_quantity",
            "in_stock",
            "attributes",
            "is_active",
            "is_featured",
            "images",
            "uploaded_images",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "public_id",
            "category_name",
            "effective_price",
            "in_stock",
            "images",
            "created_at",
            "updated_at",
        ]
        extra_kwargs = {
            "slug": {"required": False},
        }

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Product name must be at least 2 characters long.")
        return cleaned

    def validate_sku(self, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned:
            raise serializers.ValidationError("SKU cannot be blank.")
        qs = Product.objects.filter(sku=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(f"A product with SKU '{cleaned}' already exists.")
        return cleaned

    def validate_base_price(self, value: Decimal) -> Decimal:
        if value <= Decimal("0.00"):
            raise serializers.ValidationError("Base price must be greater than 0.00.")
        return value

    def validate(self, attrs):
        base_price = attrs.get("base_price", getattr(self.instance, "base_price", None))

        if "discount_price" in attrs:
            discount_price = attrs["discount_price"]
        elif self.instance:
            discount_price = self.instance.discount_price
        else:
            discount_price = None

        if discount_price is not None:
            if discount_price <= Decimal("0.00"):
                raise serializers.ValidationError(
                    {"discount_price": "Discount price must be greater than 0.00."}
                )
            if base_price is not None and discount_price > base_price:
                raise serializers.ValidationError(
                    {"discount_price": "Discount price cannot be greater than base_price."}
                )

        # Ensure auto-generated slug is unique if slug was not explicitly passed
        name = attrs.get("name")
        slug = attrs.get("slug")
        if name and not slug and not self.instance:
            generated_slug = slugify(name)
            if Product.objects.filter(slug=generated_slug).exists():
                raise serializers.ValidationError(
                    {"slug": f"Generated slug '{generated_slug}' already exists. Please provide a unique slug."}
                )

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        uploaded_images = validated_data.pop("uploaded_images", [])
        product = super().create(validated_data)

        for idx, image_data in enumerate(uploaded_images):
            image_data.setdefault("display_order", idx)
            ProductImage.objects.create(product=product, **image_data)

        return product

    @transaction.atomic
    def update(self, instance, validated_data):
        uploaded_images = validated_data.pop("uploaded_images", None)
        instance = super().update(instance, validated_data)

        if uploaded_images is not None:
            instance.images.all().delete()
            for idx, image_data in enumerate(uploaded_images):
                image_data.setdefault("display_order", idx)
                ProductImage.objects.create(product=instance, **image_data)

        return instance
