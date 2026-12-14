from rest_framework import serializers
from apps.catalog.models import Product
from .models import Cart, CartItem


class CartProductSummarySerializer(serializers.ModelSerializer):
    """
    Lightweight nested product summary for cart responses.
    """
    primary_image_url = serializers.SerializerMethodField()
    effective_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Product
        fields = [
            "public_id",
            "name",
            "slug",
            "sku",
            "effective_price",
            "stock_quantity",
            "in_stock",
            "primary_image_url",
        ]

    def get_primary_image_url(self, obj):
        primary = obj.images.filter(is_primary=True).first()
        if primary:
            return primary.image_url
        first_img = obj.images.first()
        return first_img.image_url if first_img else None


class CartItemSerializer(serializers.ModelSerializer):
    """
    Serializer for individual CartItem rows with authoritative price computation.
    """
    product = CartProductSummarySerializer(read_only=True)
    unit_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    line_total = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = CartItem
        fields = [
            "public_id",
            "product",
            "quantity",
            "unit_price",
            "line_total",
            "created_at",
            "updated_at",
        ]


class CartSerializer(serializers.ModelSerializer):
    """
    Complete Cart representation with server-calculated totals.
    """
    items = CartItemSerializer(many=True, read_only=True)
    total_items = serializers.IntegerField(read_only=True)
    subtotal = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    shipping_fee = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    estimated_tax = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    grand_total = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Cart
        fields = [
            "public_id",
            "session_key",
            "items",
            "total_items",
            "subtotal",
            "shipping_fee",
            "estimated_tax",
            "grand_total",
            "updated_at",
        ]


class CartItemAddSerializer(serializers.Serializer):
    """
    Payload for adding a product to the cart.
    """
    product_public_id = serializers.UUIDField(required=True)
    quantity = serializers.IntegerField(min_value=1, default=1)


class CartItemUpdateSerializer(serializers.Serializer):
    """
    Payload for updating an existing cart item's quantity.
    """
    quantity = serializers.IntegerField(min_value=0, required=True)


class CartMergeSerializer(serializers.Serializer):
    """
    Payload for explicitly merging a guest session cart into an authenticated account.
    """
    session_key = serializers.CharField(max_length=64, required=True)
