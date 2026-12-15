"""
Order & Payment Domain Services (apps.orders.services).

Orchestrates:
1. Atomic Checkout (`create_order_from_cart`):
   - Idempotency-Key deduplication
   - Pessimistic row-level locking (`select_for_update`) in sorted Product ID order (deadlock prevention)
   - Authoritative server-side pricing via `OrderPricingCalculator` (Strategy Pattern)
   - Transactional Outbox + Post-commit `OrderEventDispatcher` (Observer Pattern)
2. Payment Lifecycle (`initiate_payment_intent`, `confirm_order_payment`, `refund_order_payment`):
   - Pluggable gateways via `PaymentGatewayFactory` (Factory + Strategy + Adapter + Decorator)
   - `PaymentTransaction` audit history & duplicate-charge prevention
3. Signed Payment Webhooks (`process_payment_webhook`):
   - HMAC-SHA256 signature verification & idempotent `PaymentWebhookEvent` deduplication
4. Order Cancellation (`cancel_order`):
   - Atomic inventory restoration under sorted row locks + external refund outside DB lock
"""
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
import logging
from typing import Optional, Tuple
import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from apps.cart.models import Cart
from apps.users.models import Address
from .models import (
    Order,
    OrderItem,
    OrderStatus,
    OutboxMessage,
    OutboxStatus,
    PaymentStatus,
    PaymentTransaction,
    PaymentTransactionStatus,
    PaymentWebhookEvent,
    WebhookStatus,
)
from .observers import OrderDomainEvent, default_order_dispatcher
from .payments import PaymentGatewayFactory, TransientPaymentGatewayError, get_payment_provider
from .pricing import DiscountStrategyFactory, OrderPricingCalculator
from .repositories import OrderRepository, ProductRepository

logger = logging.getLogger(__name__)


def generate_order_number() -> str:
    """Generates a unique, human-readable order number: ORD-YYYYMMDD-HEX8."""
    date_str = datetime.now(dt_timezone.utc).strftime("%Y%m%d")
    unique_suffix = uuid.uuid4().hex[:8].upper()
    return f"ORD-{date_str}-{unique_suffix}"


def serialize_address_to_snapshot(address: Address) -> dict:
    """Creates an immutable dictionary snapshot of a shipping address."""
    return {
        "full_name": address.full_name,
        "phone_number": address.phone_number,
        "street_line_1": address.street_line_1,
        "street_line_2": address.street_line_2,
        "city": address.city,
        "state": address.state,
        "postal_code": address.postal_code,
        "country": address.country,
    }


def create_order_from_cart(
    user,
    shipping_address_id: Optional[str] = None,
    shipping_address_data: Optional[dict] = None,
    idempotency_key: Optional[str] = None,
    payment_method: str = "mock_card",
    coupon_code: Optional[str] = None,
) -> Tuple[Order, bool]:
    """
    Places a new Order from the user's active cart inside a single ACID transaction.
    Returns `(order, was_created)`.
    """
    # 1. Fast-path Idempotency check
    if idempotency_key:
        existing_order = OrderRepository.get_by_idempotency_key(idempotency_key)
        if existing_order:
            if existing_order.user_id != user.id:
                raise ValidationError("Idempotency key belongs to another user session.")
            return existing_order, False

    # 2. Validate Coupon Strategy upfront
    try:
        discount_strategy, normalized_coupon = DiscountStrategyFactory.from_coupon(coupon_code)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    # 3. Shipping Address validation & snapshot
    if shipping_address_id:
        try:
            address_obj = Address.objects.get(public_id=shipping_address_id, user=user)
            shipping_snapshot = serialize_address_to_snapshot(address_obj)
        except (Address.DoesNotExist, ValueError):
            raise ValidationError("Invalid or nonexistent shipping address provided.")
    elif shipping_address_data:
        required_fields = ["full_name", "street_line_1", "city", "postal_code", "country"]
        for field_name in required_fields:
            if not shipping_address_data.get(field_name):
                raise ValidationError(f"Missing required shipping field: {field_name}")
        shipping_snapshot = dict(shipping_address_data)
    else:
        default_addr = (
            Address.objects.filter(user=user, is_default=True).first()
            or Address.objects.filter(user=user).first()
        )
        if not default_addr:
            raise ValidationError("Please provide a shipping address to complete checkout.")
        shipping_snapshot = serialize_address_to_snapshot(default_addr)

    try:
        with transaction.atomic():
            # 4. Load active cart items
            cart = Cart.objects.filter(user=user, is_active=True).first()
            if not cart or not cart.items.exists():
                raise ValidationError("Cannot checkout with an empty cart.")

            cart_items = list(cart.items.select_related("product"))
            if not cart_items:
                raise ValidationError("Cannot checkout with an empty cart.")

            # 5. Pessimistic Locking in deterministic sorted ID order (deadlock prevention)
            locked_products = ProductRepository.lock_products_in_deterministic_order(
                [item.product_id for item in cart_items]
            )

            # 6. Inventory check & authoritative line-item calculation
            order_items_to_create = []
            raw_subtotal = Decimal("0.00")

            for cart_item in cart_items:
                product = locked_products.get(cart_item.product_id)
                if not product or not product.is_active:
                    raise ValidationError(f"Product '{cart_item.product.name}' is no longer available.")

                if product.stock_quantity < cart_item.quantity:
                    raise ValidationError(
                        f"Insufficient stock for '{product.name}'. "
                        f"Requested: {cart_item.quantity}, Available: {product.stock_quantity}."
                    )

                unit_price = product.effective_price
                line_total = (unit_price * cart_item.quantity).quantize(Decimal("0.01"))
                raw_subtotal += line_total

                order_items_to_create.append({
                    "product": product,
                    "product_name": product.name,
                    "product_sku": product.sku,
                    "unit_price": unit_price,
                    "quantity": cart_item.quantity,
                    "line_total": line_total,
                })

            # 7. Authoritative server-side pricing (Strategy Pattern)
            pricing_calculator = OrderPricingCalculator(
                discount_strategy=discount_strategy,
                coupon_code=normalized_coupon,
            )
            breakdown = pricing_calculator.calculate(raw_subtotal)

            # 8. Create Order
            order = Order.objects.create(
                user=user,
                order_number=generate_order_number(),
                status=OrderStatus.PENDING,
                payment_status=PaymentStatus.UNPAID,
                payment_method=(payment_method or "mock_card").strip().lower(),
                idempotency_key=idempotency_key,
                subtotal=breakdown.subtotal,
                discount_amount=breakdown.discount_amount,
                coupon_code=breakdown.coupon_code,
                shipping_fee=breakdown.shipping_fee,
                tax_amount=breakdown.tax_amount,
                grand_total=breakdown.grand_total,
                shipping_address_snapshot=shipping_snapshot,
            )

            # 9. Create OrderItems & decrement stock + increment optimistic version
            for item_data in order_items_to_create:
                prod = item_data["product"]
                OrderItem.objects.create(
                    order=order,
                    product=prod,
                    product_name=item_data["product_name"],
                    product_sku=item_data["product_sku"],
                    unit_price=item_data["unit_price"],
                    quantity=item_data["quantity"],
                    line_total=item_data["line_total"],
                )
                prod.stock_quantity = prod.stock_quantity - item_data["quantity"]
                prod.version = prod.version + 1
                prod.save(update_fields=["stock_quantity", "version", "updated_at"])

            # 10. Clear user's cart
            cart.items.all().delete()

            # 11. Transactional Outbox rows committed atomically with the Order
            correlation_id = idempotency_key or str(uuid.uuid4())
            outbox_email = OutboxMessage.objects.create(
                event_type="order.confirmation_email",
                event_version="1.0",
                aggregate_type="order",
                aggregate_id=order.order_number,
                correlation_id=correlation_id,
                payload={
                    "order_id": order.id,
                    "order_number": order.order_number,
                    "email": user.email,
                    "grand_total": str(order.grand_total),
                },
                idempotency_key=f"outbox-email-{order.order_number}",
                status=OutboxStatus.PENDING,
            )
            outbox_post = OutboxMessage.objects.create(
                event_type="order.post_processing",
                event_version="1.0",
                aggregate_type="order",
                aggregate_id=order.order_number,
                correlation_id=correlation_id,
                payload={
                    "order_id": order.id,
                    "order_number": order.order_number,
                    "user_id": user.id,
                    "grand_total": str(order.grand_total),
                },
                idempotency_key=f"outbox-post-{order.order_number}",
                status=OutboxStatus.PENDING,
            )

            # 12. Notify Observers AFTER DB transaction commits
            domain_event = OrderDomainEvent(
                event_name="order.placed",
                order_id=order.id,
                order_number=order.order_number,
                metadata={
                    "outbox_email_id": outbox_email.id,
                    "outbox_post_id": outbox_post.id,
                },
            )
            transaction.on_commit(lambda: default_order_dispatcher.notify(domain_event))

            return order, True

    except IntegrityError as err:
        if idempotency_key:
            existing = Order.objects.filter(idempotency_key=idempotency_key, user=user).first()
            if existing:
                return existing, False
        raise err


def initiate_payment_intent(
    order: Order,
    gateway_name: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> Tuple[PaymentTransaction, dict]:
    """
    Step 1 of 2-Step Checkout Payment:
    Creates a gateway payment intent/session and persists an auditable `PaymentTransaction`
    (`status=INITIATED`). Supports `idempotency_key` so retries return the same intent.
    """
    idempotency_key = (idempotency_key or "").strip() or None
    if idempotency_key:
        existing_txn = PaymentTransaction.objects.filter(idempotency_key=idempotency_key).first()
        if existing_txn:
            if existing_txn.order_id != order.id:
                raise ValidationError("Payment idempotency key belongs to a different order.")
            return existing_txn, existing_txn.raw_response

    if order.status == OrderStatus.CANCELLED:
        raise ValidationError("Cannot initiate payment for a cancelled order.")
    if order.payment_status == PaymentStatus.PAID:
        raise ValidationError("Order has already been paid.")

    selected_gateway = (gateway_name or order.payment_method or "mock_card").strip().lower()
    provider = PaymentGatewayFactory.create(selected_gateway)

    try:
        intent = provider.create_payment_intent(order)
    except TransientPaymentGatewayError as exc:
        raise ValidationError("Payment gateway is temporarily unreachable. Please retry.") from exc

    with transaction.atomic():
        if selected_gateway != order.payment_method:
            order.payment_method = selected_gateway
            order.save(update_fields=["payment_method", "updated_at"])

        payment_txn = PaymentTransaction.objects.create(
            order=order,
            gateway=intent.provider,
            gateway_order_id=intent.gateway_order_id,
            idempotency_key=idempotency_key,
            amount=intent.amount,
            currency=intent.currency,
            status=PaymentTransactionStatus.INITIATED,
            raw_response=intent.client_payload,
        )

    return payment_txn, intent.client_payload


def confirm_order_payment(
    order: Order,
    payment_payload: dict,
    idempotency_key: Optional[str] = None,
) -> Order:
    """
    Step 2 of 2-Step Checkout Payment:
    Verifies payment credentials/HMAC signature via the selected `BasePaymentGateway`,
    records a `PaymentTransaction`, updates `Order` atomically under PostgreSQL row lock,
    prevents double charging, and dispatches `order.paid` observers (email + invoice).
    """
    idempotency_key = (idempotency_key or "").strip() or None
    current = Order.objects.get(id=order.id)
    if current.status == OrderStatus.CANCELLED:
        raise ValidationError("Cannot verify payment for a cancelled order.")

    requested_txn_id = (
        payment_payload.get("transaction_id")
        or payment_payload.get("razorpay_payment_id")
        or payment_payload.get("payment_intent_id")
        or ""
    )

    if current.payment_status == PaymentStatus.PAID:
        if not requested_txn_id or requested_txn_id == current.transaction_id:
            return current  # Safe idempotent replay
        raise ValidationError(
            f"Order '{current.order_number}' is already paid under transaction '{current.transaction_id}'."
        )

    # Call payment gateway OUTSIDE database row lock so slow HTTP calls never hold DB locks
    gateway_name = (payment_payload.get("payment_method") or current.payment_method or "mock_card").strip().lower()
    provider = get_payment_provider(gateway_name)
    try:
        result = provider.verify_payment(current, payment_payload)
    except TransientPaymentGatewayError as exc:
        raise ValidationError("Payment gateway timed out. Please retry shortly.") from exc

    # Record failed attempt cleanly outside main commit
    if not result.success:
        with transaction.atomic():
            locked_order = OrderRepository.lock_by_id(order.id)
            if locked_order.payment_status == PaymentStatus.PAID:
                return locked_order
            locked_order.payment_status = PaymentStatus.FAILED
            locked_order.version = F("version") + 1
            locked_order.save(update_fields=["payment_status", "version", "updated_at"])

            # Do NOT burn client's idempotency_key on a FAILED attempt so user can fix CVV/VPA and retry
            PaymentTransaction.objects.create(
                order=locked_order,
                gateway=result.provider or gateway_name,
                gateway_order_id=payment_payload.get("razorpay_order_id", ""),
                idempotency_key=None,
                amount=locked_order.grand_total,
                status=PaymentTransactionStatus.FAILED,
                failure_reason=result.error_message or "Payment verification failed.",
                raw_response=result.raw_response or {},
            )

        raise ValidationError(result.error_message or "Payment verification failed.")

    # Atomic payment confirmation under PostgreSQL row lock
    with transaction.atomic():
        locked_order = OrderRepository.lock_by_id(order.id)

        if locked_order.status == OrderStatus.CANCELLED:
            raise ValidationError("Order was cancelled before payment could be confirmed.")
        if locked_order.payment_status == PaymentStatus.PAID:
            if locked_order.transaction_id == result.transaction_id or not result.transaction_id:
                return locked_order
            raise ValidationError(
                f"Duplicate payment rejected: order '{locked_order.order_number}' is already paid."
            )

        locked_order.payment_method = result.provider or gateway_name
        locked_order.payment_status = PaymentStatus.PAID
        locked_order.status = OrderStatus.PAID
        locked_order.transaction_id = result.transaction_id
        locked_order.version = locked_order.version + 1
        locked_order.save(
            update_fields=["payment_method", "payment_status", "status", "transaction_id", "version", "updated_at"]
        )

        # Record verified PaymentTransaction (guard against reused idempotency_key from prior failed attempt)
        safe_idem_key = (
            None
            if (idempotency_key and PaymentTransaction.objects.filter(idempotency_key=idempotency_key).exists())
            else idempotency_key
        )
        PaymentTransaction.objects.create(
            order=locked_order,
            gateway=result.provider or gateway_name,
            gateway_order_id=payment_payload.get("razorpay_order_id", ""),
            transaction_id=result.transaction_id,
            idempotency_key=safe_idem_key,
            amount=locked_order.grand_total,
            status=PaymentTransactionStatus.SUCCEEDED,
            raw_response=result.raw_response or {},
        )

        correlation_id = locked_order.idempotency_key or str(uuid.uuid4())
        outbox_notif, _ = OutboxMessage.objects.get_or_create(
            idempotency_key=f"outbox-status-{locked_order.order_number}-paid",
            defaults={
                "event_type": "order.status_notification",
                "event_version": "1.0",
                "aggregate_type": "order",
                "aggregate_id": locked_order.order_number,
                "correlation_id": correlation_id,
                "payload": {
                    "order_id": locked_order.id,
                    "order_number": locked_order.order_number,
                    "new_status": "paid",
                },
                "status": OutboxStatus.PENDING,
            },
        )
        outbox_invoice, _ = OutboxMessage.objects.get_or_create(
            idempotency_key=f"outbox-invoice-{locked_order.order_number}",
            defaults={
                "event_type": "order.invoice_requested",
                "event_version": "1.0",
                "aggregate_type": "order",
                "aggregate_id": locked_order.order_number,
                "correlation_id": correlation_id,
                "payload": {
                    "order_id": locked_order.id,
                    "order_number": locked_order.order_number,
                },
                "status": OutboxStatus.PENDING,
            },
        )

        paid_event = OrderDomainEvent(
            event_name="order.paid",
            order_id=locked_order.id,
            order_number=locked_order.order_number,
            metadata={
                "new_status": "paid",
                "outbox_notif_id": outbox_notif.id,
                "outbox_invoice_id": outbox_invoice.id,
            },
        )
        transaction.on_commit(lambda: default_order_dispatcher.notify(paid_event))

    return locked_order


def process_payment_webhook(
    provider_name: str,
    raw_body: bytes,
    signature: str,
    payload: dict,
) -> dict:
    """
    Processes signed asynchronous payment webhooks (Razorpay / Stripe / Mock).
    1. Cryptographically verifies HMAC-SHA256 webhook signature (rejects forged payloads).
    2. Deduplicates using unique `PaymentWebhookEvent.event_id` (idempotent webhook consumer).
    3. Reconciles Order & PaymentTransaction state atomically.
    """
    gateway = PaymentGatewayFactory.create(provider_name, with_resilience=False)
    if not gateway.verify_webhook_signature(raw_body, signature):
        raise ValidationError("Invalid webhook HMAC-SHA256 signature.")

    event_id = str(payload.get("event_id") or payload.get("id") or "").strip()
    event_type = str(payload.get("event_type") or payload.get("event") or payload.get("type") or "").strip()
    order_number = str(payload.get("order_number") or "").strip()

    if not event_id or not event_type:
        raise ValidationError("Webhook payload must contain 'event_id' and 'event_type'.")

    with transaction.atomic():
        webhook_event, created = PaymentWebhookEvent.objects.get_or_create(
            event_id=event_id,
            defaults={
                "provider": provider_name.lower(),
                "event_type": event_type,
                "order_number": order_number,
                "signature_verified": True,
                "payload": payload,
                "status": WebhookStatus.RECEIVED,
            },
        )
        locked_event = PaymentWebhookEvent.objects.select_for_update().get(id=webhook_event.id)
        if not created and locked_event.status == WebhookStatus.PROCESSED:
            return {
                "duplicate": True,
                "event_id": event_id,
                "status": WebhookStatus.PROCESSED,
            }

        try:
            order = Order.objects.select_for_update().filter(order_number=order_number).first()
            if not order:
                raise ValidationError(f"Order '{order_number}' referenced by webhook was not found.")

            if event_type in ("payment.captured", "payment_intent.succeeded"):
                txn_id = str(
                    payload.get("transaction_id")
                    or payload.get("razorpay_payment_id")
                    or payload.get("payment_intent_id")
                    or f"WH_{event_id[:16]}"
                )
                if order.payment_status != PaymentStatus.PAID and order.status != OrderStatus.CANCELLED:
                    order.payment_status = PaymentStatus.PAID
                    order.status = OrderStatus.PAID
                    order.transaction_id = txn_id
                    order.version = order.version + 1
                    order.save(
                        update_fields=["payment_status", "status", "transaction_id", "version", "updated_at"]
                    )
                    PaymentTransaction.objects.get_or_create(
                        transaction_id=txn_id,
                        defaults={
                            "order": order,
                            "gateway": provider_name.lower(),
                            "amount": order.grand_total,
                            "status": PaymentTransactionStatus.SUCCEEDED,
                            "raw_response": payload,
                        },
                    )

            elif event_type in ("payment.failed", "payment_intent.payment_failed"):
                if order.payment_status != PaymentStatus.PAID:
                    order.payment_status = PaymentStatus.FAILED
                    order.version = order.version + 1
                    order.save(update_fields=["payment_status", "version", "updated_at"])
                    PaymentTransaction.objects.create(
                        order=order,
                        gateway=provider_name.lower(),
                        amount=order.grand_total,
                        status=PaymentTransactionStatus.FAILED,
                        failure_reason=str(payload.get("reason") or "Gateway reported payment failure."),
                        raw_response=payload,
                    )

            elif event_type in ("refund.processed", "charge.refunded"):
                order.payment_status = PaymentStatus.REFUNDED
                order.version = order.version + 1
                order.save(update_fields=["payment_status", "version", "updated_at"])

            locked_event.status = WebhookStatus.PROCESSED
            locked_event.processed_at = timezone.now()
            locked_event.error_message = ""
            locked_event.save(update_fields=["status", "processed_at", "error_message", "updated_at"])
            return {
                "duplicate": False,
                "event_id": event_id,
                "order_number": order.order_number,
                "status": WebhookStatus.PROCESSED,
            }
        except Exception as exc:
            locked_event.status = WebhookStatus.FAILED
            locked_event.error_message = str(exc)
            locked_event.save(update_fields=["status", "error_message", "updated_at"])
            raise


def cancel_order(order: Order, user_or_admin) -> Order:
    """
    Cancels an order atomically:
    1. Acquires row locks on Order and Products (in ascending ID order -> deadlock prevention).
    2. Restores product stock and marks order CANCELLED.
    3. If previously PAID, issues gateway refund OUTSIDE inventory DB row locks and records
       a refunded `PaymentTransaction`.
    """
    was_paid = False
    with transaction.atomic():
        locked_order = OrderRepository.lock_by_id(order.id)

        if locked_order.status in [OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED]:
            raise ValidationError(f"Cannot cancel an order in '{locked_order.status}' status.")

        items = list(locked_order.items.all())
        locked_products = ProductRepository.lock_products_in_deterministic_order(
            [item.product_id for item in items]
        )
        for item in items:
            prod = locked_products.get(item.product_id)
            if prod:
                prod.stock_quantity = prod.stock_quantity + item.quantity
                prod.version = prod.version + 1
                prod.save(update_fields=["stock_quantity", "version", "updated_at"])

        was_paid = locked_order.payment_status == PaymentStatus.PAID
        locked_order.status = OrderStatus.CANCELLED
        locked_order.version = locked_order.version + 1
        locked_order.save(update_fields=["status", "version", "updated_at"])

        correlation_id = locked_order.idempotency_key or str(uuid.uuid4())
        outbox_notif, _ = OutboxMessage.objects.get_or_create(
            idempotency_key=f"outbox-status-{locked_order.order_number}-cancelled",
            defaults={
                "event_type": "order.status_notification",
                "event_version": "1.0",
                "aggregate_type": "order",
                "aggregate_id": locked_order.order_number,
                "correlation_id": correlation_id,
                "payload": {
                    "order_id": locked_order.id,
                    "order_number": locked_order.order_number,
                    "new_status": "cancelled",
                },
                "status": OutboxStatus.PENDING,
            },
        )
        cancel_event = OrderDomainEvent(
            event_name="order.cancelled",
            order_id=locked_order.id,
            order_number=locked_order.order_number,
            metadata={"new_status": "cancelled", "outbox_notif_id": outbox_notif.id},
        )
        transaction.on_commit(lambda: default_order_dispatcher.notify(cancel_event))

    # Execute external refund outside DB inventory row locks
    if was_paid:
        provider = get_payment_provider(locked_order.payment_method)
        refund_res = provider.refund_payment(locked_order, locked_order.grand_total)
        if refund_res.success:
            with transaction.atomic():
                refreshed = OrderRepository.lock_by_id(locked_order.id)
                refreshed.payment_status = PaymentStatus.REFUNDED
                refreshed.version = refreshed.version + 1
                refreshed.save(update_fields=["payment_status", "version", "updated_at"])
                PaymentTransaction.objects.create(
                    order=refreshed,
                    gateway=refreshed.payment_method,
                    transaction_id=refund_res.transaction_id,
                    amount=refreshed.grand_total,
                    status=PaymentTransactionStatus.REFUNDED,
                    raw_response=refund_res.raw_response or {},
                )
                locked_order = refreshed

    return locked_order
