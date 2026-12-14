"""
Database Models for Orders, Payments, Webhooks, and Transactional Outbox (apps.orders).

Demonstrates SDE-1 Core DBMS Concepts:
- Relational Modeling: 1:N (User -> Orders, Order -> OrderItems, Order -> PaymentTransactions)
- Intentional Denormalization: Immutable product/price & shipping address snapshots
- Check Constraints & Partial Unique Indexes
- Optimistic Locking (`version`) + Pessimistic Row Locking (`select_for_update`)
- Transactional Outbox for reliable async Celery task delivery
- Idempotent Payment & Webhook Tracking (`idempotency_key`, `event_id`)
"""
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import Q
from common.models import TimeStampedModel


class OrderStatus(models.TextChoices):
    PENDING = "pending", "Pending Payment"
    PAID = "paid", "Payment Confirmed"
    PROCESSING = "processing", "Processing Order"
    SHIPPED = "shipped", "Shipped"
    DELIVERED = "delivered", "Delivered"
    CANCELLED = "cancelled", "Cancelled"


class PaymentStatus(models.TextChoices):
    UNPAID = "unpaid", "Unpaid"
    PAID = "paid", "Paid"
    FAILED = "failed", "Payment Failed"
    REFUNDED = "refunded", "Refunded"


class PaymentTransactionStatus(models.TextChoices):
    INITIATED = "initiated", "Initiated"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"
    REFUNDED = "refunded", "Refunded"


class OutboxStatus(models.TextChoices):
    PENDING = "pending", "Pending Relay"
    PROCESSING = "processing", "Processing"
    PROCESSED = "processed", "Processed Successfully"
    FAILED = "failed", "Delivery Failed"


class WebhookStatus(models.TextChoices):
    RECEIVED = "received", "Received"
    PROCESSED = "processed", "Processed"
    FAILED = "failed", "Failed"


class Order(TimeStampedModel):
    """
    Core Order entity tracking customer purchases, server-verified financial totals,
    order status lifecycle, optimistic locking version, and payment references.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders",
        help_text="PROTECT prevents deleting customer accounts that have historical orders.",
    )
    order_number = models.CharField(
        max_length=36,
        unique=True,
        db_index=True,
        help_text="Human-readable business identifier (e.g., 'ORD-20261214-A1B2C3D4').",
    )
    status = models.CharField(
        max_length=20,
        choices=OrderStatus.choices,
        default=OrderStatus.PENDING,
        db_index=True,
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.UNPAID,
        db_index=True,
    )
    payment_method = models.CharField(
        max_length=50,
        default="mock_card",
        help_text="Selected payment gateway strategy (mock_card, upi, razorpay, stripe).",
    )
    transaction_id = models.CharField(
        max_length=128,
        blank=True,
        db_index=True,
        help_text="Verified gateway transaction / payment ID.",
    )
    idempotency_key = models.CharField(
        max_length=128,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        help_text="Client-supplied UUID preventing duplicate order placement on network retries.",
    )
    version = models.PositiveIntegerField(
        default=1,
        help_text="Optimistic locking version counter incremented on state transitions.",
    )

    # Authoritative financial breakdown calculated strictly on backend
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    discount_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Promotional or coupon discount applied by PricingEngine.",
    )
    coupon_code = models.CharField(
        max_length=32,
        blank=True,
        help_text="Optional coupon code applied at checkout.",
    )
    shipping_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    tax_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    grand_total = models.DecimalField(max_digits=10, decimal_places=2)

    # Immutable address snapshots taken at checkout (intentional denormalization)
    shipping_address_snapshot = models.JSONField(default=dict)
    billing_address_snapshot = models.JSONField(default=dict, blank=True)

    # Async Invoice artifacts (stored in DB for stateless multi-instance retrieval)
    invoice_number = models.CharField(max_length=40, blank=True, db_index=True)
    invoice_generated_at = models.DateTimeField(null=True, blank=True)
    invoice_content = models.TextField(blank=True)

    class Meta:
        db_table = "order_orders"
        verbose_name = "Order"
        verbose_name_plural = "Orders"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"], name="idx_order_user_created"),
            models.Index(fields=["status", "-created_at"], name="idx_order_status_created"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(subtotal__gte=Decimal("0.00")),
                name="chk_order_subtotal_positive",
            ),
            models.CheckConstraint(
                condition=Q(discount_amount__gte=Decimal("0.00")),
                name="chk_order_discount_positive",
            ),
            models.CheckConstraint(
                condition=Q(shipping_fee__gte=Decimal("0.00")),
                name="chk_order_shipping_positive",
            ),
            models.CheckConstraint(
                condition=Q(tax_amount__gte=Decimal("0.00")),
                name="chk_order_tax_positive",
            ),
            models.CheckConstraint(
                condition=Q(grand_total__gte=Decimal("0.00")),
                name="chk_order_grand_total_positive",
            ),
            models.UniqueConstraint(
                fields=["transaction_id"],
                condition=~Q(transaction_id=""),
                name="unique_nonempty_order_transaction_id",
            ),
        ]

    def __str__(self):
        return f"{self.order_number} ({self.get_status_display()}) - ${self.grand_total}"

    @property
    def total_quantity(self) -> int:
        return sum(item.quantity for item in self.items.all())


class OrderItem(TimeStampedModel):
    """
    Immutable line item snapshot attached to an Order (M:N join table between Order & Product).
    Preserves exact historical product name, SKU, and unit price paid.
    """
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    product_name = models.CharField(max_length=255)
    product_sku = models.CharField(max_length=64)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)
    line_total = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        db_table = "order_items"
        verbose_name = "Order Item"
        verbose_name_plural = "Order Items"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="chk_order_item_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gte=Decimal("0.00")),
                name="chk_order_item_unit_price_positive",
            ),
            models.CheckConstraint(
                condition=Q(line_total__gte=Decimal("0.00")),
                name="chk_order_item_line_total_positive",
            ),
        ]

    def __str__(self):
        return f"{self.quantity}x {self.product_name} in {self.order.order_number}"


class PaymentTransaction(TimeStampedModel):
    """
    Individual payment attempt / capture / refund record linked to an Order (1 Order -> Many Attempts).
    Tracks gateway intents, cryptographic verification outcomes, idempotency keys, and refund references.
    """
    order = models.ForeignKey(
        Order,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    gateway = models.CharField(
        max_length=32,
        db_index=True,
        help_text="Payment gateway used (mock_card, upi, razorpay, stripe).",
    )
    gateway_order_id = models.CharField(
        max_length=128,
        blank=True,
        db_index=True,
        help_text="Gateway-side order or PaymentIntent ID (e.g., order_xxx, pi_xxx).",
    )
    transaction_id = models.CharField(
        max_length=128,
        blank=True,
        db_index=True,
        help_text="Final verified payment or refund transaction ID.",
    )
    idempotency_key = models.CharField(
        max_length=128,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        help_text="Client-supplied idempotency key preventing double payment intents/charges.",
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=10, default="USD")
    status = models.CharField(
        max_length=20,
        choices=PaymentTransactionStatus.choices,
        default=PaymentTransactionStatus.INITIATED,
        db_index=True,
    )
    failure_reason = models.TextField(blank=True)
    raw_response = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "order_payment_transactions"
        verbose_name = "Payment Transaction"
        verbose_name_plural = "Payment Transactions"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["order", "-created_at"], name="idx_pay_order_created"),
            models.Index(fields=["gateway", "status"], name="idx_pay_gateway_status"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=Decimal("0.00")),
                name="chk_payment_amount_positive",
            ),
            models.UniqueConstraint(
                fields=["transaction_id"],
                condition=~Q(transaction_id=""),
                name="unique_nonempty_payment_txn_id",
            ),
        ]

    def __str__(self):
        return f"Payment [{self.gateway}:{self.status}] {self.order.order_number} (${self.amount})"


class PaymentWebhookEvent(TimeStampedModel):
    """
    Idempotent Payment Webhook Event Log.
    Stores incoming signed gateway webhooks (Razorpay/Stripe) with unique `event_id`
    so duplicate webhook deliveries are safely deduplicated.
    """
    event_id = models.CharField(
        max_length=128,
        unique=True,
        db_index=True,
        help_text="Unique webhook delivery ID from payment provider.",
    )
    provider = models.CharField(max_length=32, db_index=True)
    event_type = models.CharField(max_length=64, db_index=True)
    order_number = models.CharField(max_length=36, blank=True, db_index=True)
    signature_verified = models.BooleanField(default=False)
    payload = models.JSONField(default=dict)
    status = models.CharField(
        max_length=20,
        choices=WebhookStatus.choices,
        default=WebhookStatus.RECEIVED,
        db_index=True,
    )
    error_message = models.TextField(blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "order_payment_webhook_events"
        verbose_name = "Payment Webhook Event"
        verbose_name_plural = "Payment Webhook Events"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["provider", "status"], name="idx_webhook_provider_status"),
        ]

    def __str__(self):
        return f"Webhook [{self.provider}:{self.event_type}] ({self.status}) - {self.event_id}"


class OutboxMessage(TimeStampedModel):
    """
    Transactional Outbox Table (Atomic DB + Async Broker Reliability).
    Ensures Celery notifications are committed in the same ACID transaction as the Order.
    If Redis/Celery is temporarily down, Celery Beat's Outbox Relay recovers PENDING rows.
    """
    event_type = models.CharField(max_length=64, db_index=True)
    event_version = models.CharField(max_length=16, default="1.0")
    aggregate_type = models.CharField(max_length=64, default="order", db_index=True)
    aggregate_id = models.CharField(max_length=64, blank=True, db_index=True)
    correlation_id = models.CharField(max_length=64, blank=True, db_index=True)
    payload = models.JSONField(default=dict)
    status = models.CharField(
        max_length=20,
        choices=OutboxStatus.choices,
        default=OutboxStatus.PENDING,
        db_index=True,
    )
    retry_count = models.PositiveIntegerField(default=0)
    max_retries = models.PositiveIntegerField(default=5)
    error_message = models.TextField(blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    idempotency_key = models.CharField(max_length=128, unique=True, db_index=True)

    class Meta:
        db_table = "order_outbox_messages"
        verbose_name = "Outbox Message"
        verbose_name_plural = "Outbox Messages"
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"], name="idx_outbox_status_created"),
            models.Index(fields=["event_type", "status"], name="idx_outbox_event_status"),
            models.Index(fields=["aggregate_type", "aggregate_id", "created_at"], name="idx_outbox_agg_created"),
        ]

    def __str__(self):
        return f"Outbox [{self.event_type}] ({self.status}) - ID: {self.public_id}"
