"""Order checkout, payment verification, signed webhooks, and cancellation logic."""
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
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


def generate_order_number() -> str:
    date_str = datetime.now(dt_timezone.utc).strftime("%Y%m%d")
    return f"ORD-{date_str}-{uuid.uuid4().hex[:8].upper()}"


def serialize_address_to_snapshot(address: Address) -> dict:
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


def _resolve_shipping_address(user, address_id=None, address_data=None) -> dict:
    if address_id:
        try:
            return serialize_address_to_snapshot(Address.objects.get(public_id=address_id, user=user))
        except (Address.DoesNotExist, ValueError):
            raise ValidationError("Invalid or nonexistent shipping address provided.")

    if address_data:
        for field in ("full_name", "street_line_1", "city", "postal_code", "country"):
            if not address_data.get(field):
                raise ValidationError(f"Missing required shipping field: {field}")
        return dict(address_data)

    default_addr = (
        Address.objects.filter(user=user, is_default=True).first()
        or Address.objects.filter(user=user).first()
    )
    if not default_addr:
        raise ValidationError("Please provide a shipping address to complete checkout.")
    return serialize_address_to_snapshot(default_addr)


def _create_outbox(event_type: str, order: Order, idem_key: str, payload: dict, correlation_id: str) -> OutboxMessage:
    msg, _ = OutboxMessage.objects.get_or_create(
        idempotency_key=idem_key,
        defaults={
            "event_type": event_type,
            "event_version": "1.0",
            "aggregate_type": "order",
            "aggregate_id": order.order_number,
            "correlation_id": correlation_id,
            "payload": payload,
            "status": OutboxStatus.PENDING,
        },
    )
    return msg


def _notify_after_commit(event_name: str, order: Order, metadata: dict) -> None:
    event = OrderDomainEvent(event_name, order.id, order.order_number, metadata)
    transaction.on_commit(lambda: default_order_dispatcher.notify(event))


def create_order_from_cart(
    user,
    shipping_address_id: str | None = None,
    shipping_address_data: dict | None = None,
    idempotency_key: str | None = None,
    payment_method: str = "mock_card",
    coupon_code: str | None = None,
) -> tuple[Order, bool]:
    """Place an order from the user's cart atomically. Returns (order, was_created)."""
    if idempotency_key:
        existing = OrderRepository.get_by_idempotency_key(idempotency_key)
        if existing:
            if existing.user_id != user.id:
                raise ValidationError("Idempotency key belongs to another user session.")
            return existing, False

    try:
        discount_strategy, normalized_coupon = DiscountStrategyFactory.from_coupon(coupon_code)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    shipping_snapshot = _resolve_shipping_address(user, shipping_address_id, shipping_address_data)

    try:
        with transaction.atomic():
            cart = Cart.objects.filter(user=user, is_active=True).first()
            cart_items = list(cart.items.select_related("product")) if cart else []
            if not cart_items:
                raise ValidationError("Cannot checkout with an empty cart.")

            # Lock products in sorted ID order to prevent deadlocks
            locked_products = ProductRepository.lock_products_in_deterministic_order(
                [item.product_id for item in cart_items]
            )

            items_to_create = []
            raw_subtotal = Decimal("0.00")
            for item in cart_items:
                product = locked_products.get(item.product_id)
                if not product or not product.is_active:
                    raise ValidationError(f"Product '{item.product.name}' is no longer available.")
                if product.stock_quantity < item.quantity:
                    raise ValidationError(
                        f"Insufficient stock for '{product.name}'. "
                        f"Requested: {item.quantity}, Available: {product.stock_quantity}."
                    )

                unit_price = product.effective_price
                line_total = (unit_price * item.quantity).quantize(Decimal("0.01"))
                raw_subtotal += line_total
                items_to_create.append((product, unit_price, item.quantity, line_total))

            breakdown = OrderPricingCalculator(discount_strategy, normalized_coupon).calculate(raw_subtotal)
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

            for prod, unit_price, qty, line_total in items_to_create:
                OrderItem.objects.create(
                    order=order,
                    product=prod,
                    product_name=prod.name,
                    product_sku=prod.sku,
                    unit_price=unit_price,
                    quantity=qty,
                    line_total=line_total,
                )
                prod.stock_quantity -= qty
                prod.version += 1
                prod.save(update_fields=["stock_quantity", "version", "updated_at"])

            cart.items.all().delete()

            corr_id = idempotency_key or str(uuid.uuid4())
            outbox_email = _create_outbox(
                "order.confirmation_email",
                order,
                f"outbox-email-{order.order_number}",
                {"order_id": order.id, "order_number": order.order_number, "email": user.email, "grand_total": str(order.grand_total)},
                corr_id,
            )
            outbox_post = _create_outbox(
                "order.post_processing",
                order,
                f"outbox-post-{order.order_number}",
                {"order_id": order.id, "order_number": order.order_number, "user_id": user.id, "grand_total": str(order.grand_total)},
                corr_id,
            )
            _notify_after_commit(
                "order.placed", order, {"outbox_email_id": outbox_email.id, "outbox_post_id": outbox_post.id}
            )
            return order, True

    except IntegrityError:
        if idempotency_key:
            existing = Order.objects.filter(idempotency_key=idempotency_key, user=user).first()
            if existing:
                return existing, False
        raise


def initiate_payment_intent(
    order: Order,
    gateway_name: str | None = None,
    idempotency_key: str | None = None,
) -> tuple[PaymentTransaction, dict]:
    """Step 1 of payment: create a gateway session and record an INITIATED transaction."""
    idempotency_key = (idempotency_key or "").strip() or None
    if idempotency_key:
        existing = PaymentTransaction.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            if existing.order_id != order.id:
                raise ValidationError("Payment idempotency key belongs to a different order.")
            return existing, existing.raw_response

    if order.status == OrderStatus.CANCELLED:
        raise ValidationError("Cannot initiate payment for a cancelled order.")
    if order.payment_status == PaymentStatus.PAID:
        raise ValidationError("Order has already been paid.")

    gateway = (gateway_name or order.payment_method or "mock_card").strip().lower()
    try:
        intent = PaymentGatewayFactory.create(gateway).create_payment_intent(order)
    except TransientPaymentGatewayError as exc:
        raise ValidationError("Payment gateway is temporarily unreachable. Please retry.") from exc

    with transaction.atomic():
        if gateway != order.payment_method:
            order.payment_method = gateway
            order.save(update_fields=["payment_method", "updated_at"])

        txn = PaymentTransaction.objects.create(
            order=order,
            gateway=intent.provider,
            gateway_order_id=intent.gateway_order_id,
            idempotency_key=idempotency_key,
            amount=intent.amount,
            currency=intent.currency,
            status=PaymentTransactionStatus.INITIATED,
            raw_response=intent.client_payload,
        )
    return txn, intent.client_payload


def confirm_order_payment(order: Order, payment_payload: dict, idempotency_key: str | None = None) -> Order:
    """Step 2 of payment: verify with gateway, mark order paid, and trigger email/invoice."""
    idempotency_key = (idempotency_key or "").strip() or None
    current = Order.objects.get(id=order.id)
    if current.status == OrderStatus.CANCELLED:
        raise ValidationError("Cannot verify payment for a cancelled order.")

    requested_txn = (
        payment_payload.get("transaction_id")
        or payment_payload.get("razorpay_payment_id")
        or payment_payload.get("payment_intent_id")
        or ""
    )
    if current.payment_status == PaymentStatus.PAID:
        if not requested_txn or requested_txn == current.transaction_id:
            return current
        raise ValidationError(
            f"Order '{current.order_number}' is already paid under transaction '{current.transaction_id}'."
        )

    # Verify with gateway outside the DB row lock
    gateway_name = (payment_payload.get("payment_method") or current.payment_method or "mock_card").strip().lower()
    try:
        result = get_payment_provider(gateway_name).verify_payment(current, payment_payload)
    except TransientPaymentGatewayError as exc:
        raise ValidationError("Payment gateway timed out. Please retry shortly.") from exc

    if not result.success:
        with transaction.atomic():
            locked = OrderRepository.lock_by_id(order.id)
            if locked.payment_status == PaymentStatus.PAID:
                return locked
            locked.payment_status = PaymentStatus.FAILED
            locked.version = F("version") + 1
            locked.save(update_fields=["payment_status", "version", "updated_at"])
            # Leave idempotency_key empty on failed attempts so the user can fix details and retry
            PaymentTransaction.objects.create(
                order=locked,
                gateway=result.provider or gateway_name,
                gateway_order_id=payment_payload.get("razorpay_order_id", ""),
                idempotency_key=None,
                amount=locked.grand_total,
                status=PaymentTransactionStatus.FAILED,
                failure_reason=result.error_message or "Payment verification failed.",
                raw_response=result.raw_response or {},
            )
        raise ValidationError(result.error_message or "Payment verification failed.")

    with transaction.atomic():
        locked = OrderRepository.lock_by_id(order.id)
        if locked.status == OrderStatus.CANCELLED:
            raise ValidationError("Order was cancelled before payment could be confirmed.")
        if locked.payment_status == PaymentStatus.PAID:
            if locked.transaction_id == result.transaction_id or not result.transaction_id:
                return locked
            raise ValidationError(f"Duplicate payment rejected: order '{locked.order_number}' is already paid.")

        locked.payment_method = result.provider or gateway_name
        locked.payment_status = PaymentStatus.PAID
        locked.status = OrderStatus.PAID
        locked.transaction_id = result.transaction_id
        locked.version += 1
        locked.save(update_fields=["payment_method", "payment_status", "status", "transaction_id", "version", "updated_at"])

        key_taken = idempotency_key and PaymentTransaction.objects.filter(idempotency_key=idempotency_key).exists()
        PaymentTransaction.objects.create(
            order=locked,
            gateway=result.provider or gateway_name,
            gateway_order_id=payment_payload.get("razorpay_order_id", ""),
            transaction_id=result.transaction_id,
            idempotency_key=None if key_taken else idempotency_key,
            amount=locked.grand_total,
            status=PaymentTransactionStatus.SUCCEEDED,
            raw_response=result.raw_response or {},
        )

        corr_id = locked.idempotency_key or str(uuid.uuid4())
        outbox_notif = _create_outbox(
            "order.status_notification",
            locked,
            f"outbox-status-{locked.order_number}-paid",
            {"order_id": locked.id, "order_number": locked.order_number, "new_status": "paid"},
            corr_id,
        )
        outbox_invoice = _create_outbox(
            "order.invoice_requested",
            locked,
            f"outbox-invoice-{locked.order_number}",
            {"order_id": locked.id, "order_number": locked.order_number},
            corr_id,
        )
        _notify_after_commit(
            "order.paid",
            locked,
            {"new_status": "paid", "outbox_notif_id": outbox_notif.id, "outbox_invoice_id": outbox_invoice.id},
        )
    return locked


def process_payment_webhook(provider_name: str, raw_body: bytes, signature: str, payload: dict) -> dict:
    """Verify HMAC webhook signature, deduplicate by event_id, and sync order status."""
    gateway = PaymentGatewayFactory.create(provider_name, with_resilience=False)
    if not gateway.verify_webhook_signature(raw_body, signature):
        raise ValidationError("Invalid webhook HMAC-SHA256 signature.")

    event_id = str(payload.get("event_id") or payload.get("id") or "").strip()
    event_type = str(payload.get("event_type") or payload.get("event") or payload.get("type") or "").strip()
    order_number = str(payload.get("order_number") or "").strip()
    if not event_id or not event_type:
        raise ValidationError("Webhook payload must contain 'event_id' and 'event_type'.")

    with transaction.atomic():
        webhook, created = PaymentWebhookEvent.objects.get_or_create(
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
        locked_event = PaymentWebhookEvent.objects.select_for_update().get(id=webhook.id)
        if not created and locked_event.status == WebhookStatus.PROCESSED:
            return {"duplicate": True, "event_id": event_id, "status": WebhookStatus.PROCESSED}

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
                    order.version += 1
                    order.save(update_fields=["payment_status", "status", "transaction_id", "version", "updated_at"])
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
                    order.version += 1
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
                order.version += 1
                order.save(update_fields=["payment_status", "version", "updated_at"])

            locked_event.status = WebhookStatus.PROCESSED
            locked_event.processed_at = timezone.now()
            locked_event.error_message = ""
            locked_event.save(update_fields=["status", "processed_at", "error_message", "updated_at"])
            return {"duplicate": False, "event_id": event_id, "order_number": order.order_number, "status": WebhookStatus.PROCESSED}
        except Exception as exc:
            locked_event.status = WebhookStatus.FAILED
            locked_event.error_message = str(exc)
            locked_event.save(update_fields=["status", "error_message", "updated_at"])
            raise


def cancel_order(order: Order, user_or_admin) -> Order:
    """Cancel an order, restore product stock safely, and refund outside DB locks if paid."""
    with transaction.atomic():
        locked = OrderRepository.lock_by_id(order.id)
        if locked.status in (OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED):
            raise ValidationError(f"Cannot cancel an order in '{locked.status}' status.")

        items = list(locked.items.all())
        locked_products = ProductRepository.lock_products_in_deterministic_order([i.product_id for i in items])
        for item in items:
            prod = locked_products.get(item.product_id)
            if prod:
                prod.stock_quantity += item.quantity
                prod.version += 1
                prod.save(update_fields=["stock_quantity", "version", "updated_at"])

        was_paid = locked.payment_status == PaymentStatus.PAID
        locked.status = OrderStatus.CANCELLED
        locked.version += 1
        locked.save(update_fields=["status", "version", "updated_at"])

        outbox_notif = _create_outbox(
            "order.status_notification",
            locked,
            f"outbox-status-{locked.order_number}-cancelled",
            {"order_id": locked.id, "order_number": locked.order_number, "new_status": "cancelled"},
            locked.idempotency_key or str(uuid.uuid4()),
        )
        _notify_after_commit(
            "order.cancelled", locked, {"new_status": "cancelled", "outbox_notif_id": outbox_notif.id}
        )

    if was_paid:
        refund = get_payment_provider(locked.payment_method).refund_payment(locked, locked.grand_total)
        if refund.success:
            with transaction.atomic():
                refreshed = OrderRepository.lock_by_id(locked.id)
                refreshed.payment_status = PaymentStatus.REFUNDED
                refreshed.version += 1
                refreshed.save(update_fields=["payment_status", "version", "updated_at"])
                PaymentTransaction.objects.create(
                    order=refreshed,
                    gateway=refreshed.payment_method,
                    transaction_id=refund.transaction_id,
                    amount=refreshed.grand_total,
                    status=PaymentTransactionStatus.REFUNDED,
                    raw_response=refund.raw_response or {},
                )
                return refreshed
    return locked
