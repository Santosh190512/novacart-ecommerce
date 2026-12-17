"""Serializers for orders, payments, outbox events, and webhook logs."""
from rest_framework import serializers

from .models import (
    Order,
    OrderItem,
    OrderStatus,
    OutboxMessage,
    PaymentTransaction,
    PaymentWebhookEvent,
)

PAYMENT_METHODS = ["mock_card", "card", "upi", "razorpay", "stripe"]


class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = ["public_id", "product_name", "product_sku", "unit_price", "quantity", "line_total"]


class PaymentTransactionSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = PaymentTransaction
        fields = [
            "public_id", "gateway", "gateway_order_id", "transaction_id",
            "amount", "currency", "status", "status_display", "failure_reason", "created_at",
        ]


class OrderListSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    payment_status_display = serializers.CharField(source="get_payment_status_display", read_only=True)
    total_quantity = serializers.IntegerField(read_only=True)
    items_count = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            "public_id", "order_number", "status", "status_display",
            "payment_status", "payment_status_display", "payment_method", "transaction_id",
            "subtotal", "discount_amount", "coupon_code", "shipping_fee", "tax_amount", "grand_total",
            "shipping_address_snapshot", "total_quantity", "items_count", "created_at",
        ]

    def get_items_count(self, obj) -> int:
        return len(obj.items.all())


class OrderDetailSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    payments = PaymentTransactionSerializer(many=True, read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    payment_status_display = serializers.CharField(source="get_payment_status_display", read_only=True)
    total_quantity = serializers.IntegerField(read_only=True)

    class Meta:
        model = Order
        fields = [
            "public_id", "order_number", "status", "status_display",
            "payment_status", "payment_status_display", "payment_method", "transaction_id",
            "idempotency_key", "version", "invoice_number", "invoice_generated_at",
            "subtotal", "discount_amount", "coupon_code", "shipping_fee", "tax_amount", "grand_total",
            "shipping_address_snapshot", "billing_address_snapshot",
            "total_quantity", "items", "payments", "created_at", "updated_at",
        ]


class OrderCreateSerializer(serializers.Serializer):
    shipping_address_id = serializers.UUIDField(required=False, allow_null=True)
    shipping_address_data = serializers.DictField(required=False, allow_null=True)
    payment_method = serializers.ChoiceField(choices=PAYMENT_METHODS, default="mock_card")
    coupon_code = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=32)
    idempotency_key = serializers.CharField(required=False, allow_null=True, allow_blank=True, max_length=128)


class PaymentIntentCreateSerializer(serializers.Serializer):
    payment_method = serializers.ChoiceField(choices=PAYMENT_METHODS, required=False)


class OrderPaymentVerifySerializer(serializers.Serializer):
    payment_method = serializers.ChoiceField(choices=PAYMENT_METHODS, required=False)
    transaction_id = serializers.CharField(required=False, allow_blank=True)
    simulate_failure = serializers.BooleanField(default=False)
    cvv = serializers.CharField(required=False, allow_blank=True)
    upi_vpa = serializers.CharField(required=False, allow_blank=True)
    razorpay_order_id = serializers.CharField(required=False, allow_blank=True)
    razorpay_payment_id = serializers.CharField(required=False, allow_blank=True)
    razorpay_signature = serializers.CharField(required=False, allow_blank=True)
    sandbox_auto_sign = serializers.BooleanField(default=False)
    payment_intent_id = serializers.CharField(required=False, allow_blank=True)


class OrderStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=OrderStatus.choices)
    expected_version = serializers.IntegerField(required=False, min_value=1)


class OutboxMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = OutboxMessage
        fields = [
            "public_id", "event_type", "event_version", "aggregate_type", "aggregate_id",
            "correlation_id", "status", "retry_count", "max_retries", "error_message",
            "idempotency_key", "created_at", "processed_at",
        ]


class PaymentWebhookEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentWebhookEvent
        fields = [
            "public_id", "event_id", "provider", "event_type", "order_number",
            "signature_verified", "status", "error_message", "created_at", "processed_at",
        ]
