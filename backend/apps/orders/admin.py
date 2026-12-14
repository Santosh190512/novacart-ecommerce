from django.contrib import admin
from .models import Order, OrderItem, OutboxMessage, OutboxStatus, PaymentTransaction, PaymentWebhookEvent


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ["public_id", "product_name", "product_sku", "unit_price", "quantity", "line_total"]
    can_delete = False


class PaymentTransactionInline(admin.TabularInline):
    model = PaymentTransaction
    extra = 0
    readonly_fields = ["public_id", "gateway", "gateway_order_id", "transaction_id", "amount", "currency", "status", "created_at"]
    can_delete = False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = [
        "order_number",
        "user",
        "status",
        "payment_status",
        "payment_method",
        "grand_total",
        "version",
        "created_at",
    ]
    list_filter = ["status", "payment_status", "payment_method", "created_at"]
    search_fields = ["order_number", "invoice_number", "user__email", "transaction_id", "idempotency_key"]
    readonly_fields = [
        "public_id",
        "order_number",
        "version",
        "invoice_number",
        "invoice_generated_at",
        "invoice_content",
        "subtotal",
        "discount_amount",
        "shipping_fee",
        "tax_amount",
        "grand_total",
        "shipping_address_snapshot",
        "billing_address_snapshot",
        "created_at",
        "updated_at",
    ]
    inlines = [OrderItemInline, PaymentTransactionInline]


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ["order", "gateway", "status", "amount", "currency", "transaction_id", "created_at"]
    list_filter = ["gateway", "status", "created_at"]
    search_fields = ["order__order_number", "transaction_id", "gateway_order_id", "idempotency_key"]


@admin.register(PaymentWebhookEvent)
class PaymentWebhookEventAdmin(admin.ModelAdmin):
    list_display = ["event_id", "provider", "event_type", "order_number", "signature_verified", "status", "created_at"]
    list_filter = ["provider", "status", "signature_verified", "created_at"]
    search_fields = ["event_id", "order_number", "event_type"]


@admin.action(description="Replay selected failed/pending outbox events")
def replay_selected_outbox_events(modeladmin, request, queryset):
    from .tasks import replay_outbox_message

    replayed = 0
    for msg in queryset:
        if msg.status in (OutboxStatus.FAILED, OutboxStatus.PENDING):
            replay_outbox_message(msg)
            replayed += 1
    modeladmin.message_user(request, f"Replayed {replayed} outbox event(s).")


@admin.register(OutboxMessage)
class OutboxMessageAdmin(admin.ModelAdmin):
    list_display = ["public_id", "event_type", "aggregate_id", "status", "retry_count", "created_at", "processed_at"]
    list_filter = ["status", "event_type", "created_at"]
    search_fields = ["idempotency_key", "event_type", "aggregate_id", "error_message"]
    actions = [replay_selected_outbox_events]
