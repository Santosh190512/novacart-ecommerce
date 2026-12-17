"""Celery background tasks for emails, invoices, outbox relay, expiry, and DLQ."""
from datetime import timedelta
from decimal import Decimal
import logging

from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from apps.cart.models import Cart
from apps.catalog.models import Product
from .models import Order, OrderStatus, OutboxMessage, OutboxStatus, PaymentStatus

logger = logging.getLogger(__name__)


def _start_outbox(outbox_id: int | None, retries: int = 0) -> tuple[OutboxMessage | None, bool]:
    """Mark an outbox row PROCESSING. Returns (msg, already_done)."""
    if not outbox_id:
        return None, False
    msg = OutboxMessage.objects.filter(id=outbox_id).first()
    if not msg:
        return None, False
    if msg.status == OutboxStatus.PROCESSED:
        return msg, True
    msg.status = OutboxStatus.PROCESSING
    msg.retry_count = retries
    msg.save(update_fields=["status", "retry_count", "updated_at"])
    return msg, False


def _finish_outbox(msg: OutboxMessage | None) -> None:
    if not msg:
        return
    msg.status = OutboxStatus.PROCESSED
    msg.processed_at = timezone.now()
    msg.error_message = ""
    msg.save(update_fields=["status", "processed_at", "error_message", "updated_at"])


def _fail_outbox(msg: OutboxMessage | None, task, task_name: str, exc: Exception, send_dlq: bool = True) -> None:
    if not msg:
        return
    retries = getattr(task.request, "retries", 0) + 1
    msg.retry_count = retries
    msg.error_message = str(exc)
    if retries >= msg.max_retries or retries >= task.max_retries:
        msg.status = OutboxStatus.FAILED
        if send_dlq:
            _enqueue_dead_letter(task_name, str(exc), msg.id)
    msg.save(update_fields=["retry_count", "error_message", "status", "updated_at"])


def _enqueue_dead_letter(task_name: str, error_message: str, outbox_id: int | None = None) -> None:
    try:
        record_dead_letter_task.delay(task_name=task_name, error_message=error_message, outbox_id=outbox_id)
    except Exception:
        pass


@shared_task(
    bind=True, max_retries=3, default_retry_delay=5,
    autoretry_for=(Exception,), retry_backoff=True, retry_jitter=True,
    acks_late=True, time_limit=120, soft_time_limit=90,
)
def send_order_confirmation_email_task(self, order_id: int, outbox_id: int | None = None):
    """Send an order confirmation email asynchronously."""
    outbox, done = _start_outbox(outbox_id, self.request.retries)
    if done:
        return {"status": "already_processed", "order_id": order_id}

    try:
        order = Order.objects.select_related("user").prefetch_related("items").get(id=order_id)
        shipping = order.shipping_address_snapshot or {}
        name = shipping.get("full_name", order.user.email)
        lines = "\n".join(
            f"  - {i.quantity}x {i.product_name} (SKU: {i.product_sku}) @ ${i.unit_price} = ${i.line_total}"
            for i in order.items.all()
        )
        dest = (
            f"{shipping.get('street_line_1', '')}, {shipping.get('city', '')}, "
            f"{shipping.get('state', '')} {shipping.get('postal_code', '')}, {shipping.get('country', '')}"
        )
        body = (
            f"Hello {name},\n\n"
            f"Thank you for shopping with NovaCart! We received your order {order.order_number}.\n\n"
            f"Payment Method: {order.payment_method} ({order.get_payment_status_display()})\n\n"
            f"Items:\n{lines}\n\n"
            f"Subtotal: ${order.subtotal} | Discount: -${order.discount_amount} | "
            f"Shipping: ${order.shipping_fee} | Tax: ${order.tax_amount} | Total: ${order.grand_total}\n\n"
            f"Shipping To: {dest}\n\nBest regards,\nThe NovaCart Team"
        )
        send_mail(
            subject=f"Order Confirmation — {order.order_number}",
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[order.user.email],
            fail_silently=False,
        )
        _finish_outbox(outbox)
        return {"status": "sent", "order_id": order_id, "recipient": order.user.email}
    except SoftTimeLimitExceeded:
        if outbox:
            outbox.error_message = "Task exceeded soft execution time limit (90s)."
            outbox.save(update_fields=["error_message", "updated_at"])
        raise
    except Exception as exc:
        _fail_outbox(outbox, self, "send_order_confirmation_email_task", exc)
        raise


@shared_task(
    bind=True, max_retries=3, default_retry_delay=5,
    autoretry_for=(Exception,), retry_backoff=True, retry_jitter=True,
    acks_late=True, time_limit=120, soft_time_limit=90,
)
def send_order_status_notification_task(self, order_id: int, new_status: str, outbox_id: int | None = None):
    """Email the customer whenever an order status changes."""
    outbox, done = _start_outbox(outbox_id, self.request.retries)
    if done:
        return {"status": "already_processed", "order_id": order_id}

    try:
        order = Order.objects.select_related("user").get(id=order_id)
        body = (
            f"Hello {order.user.email},\n\n"
            f"Your order {order.order_number} is now {new_status.upper()}.\n"
            f"Fulfillment: {order.get_status_display()} | Payment: {order.get_payment_status_display()}\n\n"
            f"NovaCart Team"
        )
        send_mail(
            subject=f"Order Status Update: {order.order_number} is now {new_status.upper()}",
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[order.user.email],
            fail_silently=False,
        )
        _finish_outbox(outbox)
        return {"status": "notified", "order_id": order_id, "new_status": new_status}
    except Exception as exc:
        _fail_outbox(outbox, self, "send_order_status_notification_task", exc)
        raise


@shared_task(
    bind=True, max_retries=3, default_retry_delay=5,
    autoretry_for=(Exception,), retry_backoff=True, acks_late=True,
)
def process_post_order_work_task(self, order_id: int, outbox_id: int | None = None):
    """Update customer lifetime spend & order count in Redis (String + Hash)."""
    outbox, done = _start_outbox(outbox_id, self.request.retries)
    if done:
        return {"status": "already_processed"}

    try:
        order = Order.objects.select_related("user", "user__profile").get(id=order_id)
        user = order.user
        orders_count = Order.objects.filter(user=user).count()
        total_spend = Order.objects.filter(user=user).aggregate(total=Sum("grand_total"))["total"] or order.grand_total

        metrics = {
            "lifetime_spend": str(total_spend),
            "total_orders_placed": orders_count,
            "last_order_number": order.order_number,
        }
        cache.set(f"user_metrics:{user.id}", metrics, timeout=86400)

        # Also store in a Redis Hash when Redis backend is active
        try:
            client = getattr(cache, "client", None)
            if client and hasattr(client, "get_client"):
                raw = client.get_client()
                hash_key = f"novacart:user_stats:{user.id}"
                raw.hset(hash_key, mapping={k: str(v) for k, v in metrics.items()})
                raw.expire(hash_key, 86400)
        except Exception:
            pass

        _finish_outbox(outbox)
        return {"status": "post_order_work_completed", "order_id": order_id, "user_id": user.id}
    except Exception as exc:
        _fail_outbox(outbox, self, "process_post_order_work_task", exc, send_dlq=False)
        raise


@shared_task(bind=True, max_retries=2, time_limit=180, soft_time_limit=150)
def generate_order_sales_report_task(self, user_id: int | None = None):
    """Build a summary report of total orders, revenue, tax, shipping, and statuses."""
    agg = Order.objects.filter(payment_status="paid").aggregate(
        total_revenue=Sum("grand_total"),
        total_tax=Sum("tax_amount"),
        total_shipping=Sum("shipping_fee"),
    )
    status_counts = list(Order.objects.values("status").annotate(count=Count("id")).order_by("-count"))
    return {
        "generated_at": timezone.now().isoformat(),
        "total_orders": Order.objects.count(),
        "total_revenue": str(agg["total_revenue"] or Decimal("0.00")),
        "total_tax_collected": str(agg["total_tax"] or Decimal("0.00")),
        "total_shipping_collected": str(agg["total_shipping"] or Decimal("0.00")),
        "status_breakdown": status_counts,
    }


def dispatch_single_outbox_message(msg: OutboxMessage):
    """Send one outbox row to its matching Celery task."""
    payload = msg.payload
    order_id = payload.get("order_id")
    if msg.event_type == "order.confirmation_email":
        send_order_confirmation_email_task.delay(order_id, outbox_id=msg.id)
    elif msg.event_type == "order.status_notification":
        send_order_status_notification_task.delay(order_id, payload.get("new_status"), outbox_id=msg.id)
    elif msg.event_type == "order.post_processing":
        process_post_order_work_task.delay(order_id, outbox_id=msg.id)
    elif msg.event_type == "order.invoice_requested":
        generate_order_invoice_task.delay(order_id, outbox_id=msg.id)
    else:
        logger.warning("Unknown outbox event type: %s", msg.event_type)


@shared_task(bind=True, max_retries=1, time_limit=60)
def process_pending_outbox_messages_task(self, batch_size: int = 50):
    """Beat job that retries pending outbox rows using SKIP LOCKED."""
    with transaction.atomic():
        pending = list(
            OutboxMessage.objects.select_for_update(skip_locked=True)
            .filter(status=OutboxStatus.PENDING)
            .order_by("created_at")[:batch_size]
        )
        dispatched = 0
        for msg in pending:
            try:
                dispatch_single_outbox_message(msg)
                dispatched += 1
            except Exception as exc:
                msg.retry_count += 1
                msg.error_message = str(exc)
                if msg.retry_count >= msg.max_retries:
                    msg.status = OutboxStatus.FAILED
                    _enqueue_dead_letter("outbox_relay", str(exc), msg.id)
                msg.save(update_fields=["retry_count", "error_message", "status", "updated_at"])
        return {"processed_count": dispatched}


@shared_task(bind=True, max_retries=0, time_limit=30)
def record_dead_letter_task(self, task_name: str, error_message: str, outbox_id: int | None = None):
    """Dead-letter sink that logs permanently failed background jobs."""
    logger.error("[DLQ] task='%s' outbox_id=%s error='%s'", task_name, outbox_id, error_message)
    return {
        "status": "dead_letter_recorded",
        "task_name": task_name,
        "outbox_id": outbox_id,
        "error_message": error_message,
    }


def render_invoice_document(order: Order) -> str:
    """Format a plain-text tax invoice for an order."""
    shipping = order.shipping_address_snapshot or {}
    recipient = shipping.get("full_name", order.user.email)
    address = ", ".join(
        part
        for part in (
            shipping.get("street_line_1", ""),
            shipping.get("city", ""),
            shipping.get("state", ""),
            shipping.get("postal_code", ""),
            shipping.get("country", ""),
        )
        if part
    )
    items = "\n".join(
        f"  {idx}. {i.product_name} (SKU: {i.product_sku}) | Qty: {i.quantity} x ${i.unit_price} = ${i.line_total}"
        for idx, i in enumerate(order.items.all(), start=1)
    )
    return (
        f"============================================================\n"
        f"                   NOVACART TAX INVOICE                     \n"
        f"============================================================\n"
        f"Invoice Number : {order.invoice_number}\n"
        f"Order Number   : {order.order_number}\n"
        f"Issued At (UTC): {timezone.now().strftime('%Y-%m-%d %H:%M:%S UTC')}\n"
        f"Customer       : {recipient} <{order.user.email}>\n"
        f"Ship To        : {address}\n"
        f"Payment Status : {order.get_payment_status_display()} ({order.payment_method})\n"
        f"Transaction ID : {order.transaction_id or 'N/A'}\n"
        f"------------------------------------------------------------\n"
        f"LINE ITEMS:\n{items}\n"
        f"------------------------------------------------------------\n"
        f"Subtotal       : ${order.subtotal}\n"
        f"Discount       : -${order.discount_amount}\n"
        f"Shipping Fee   : ${order.shipping_fee}\n"
        f"Tax (8%)       : ${order.tax_amount}\n"
        f"GRAND TOTAL    : ${order.grand_total}\n"
        f"============================================================\n"
    )


@shared_task(
    bind=True, max_retries=3, default_retry_delay=5,
    autoretry_for=(Exception,), retry_backoff=True, retry_jitter=True,
    acks_late=True, time_limit=120, soft_time_limit=90,
)
def generate_order_invoice_task(self, order_id: int, outbox_id: int | None = None):
    """Generate and save a tax invoice on the order (idempotent)."""
    outbox, done = _start_outbox(outbox_id, self.request.retries)
    if done:
        return {"status": "already_processed", "order_id": order_id}

    try:
        order = Order.objects.select_related("user").prefetch_related("items").get(id=order_id)
        if not order.invoice_number or not order.invoice_content:
            order.invoice_number = f"INV-{order.order_number}"
            order.invoice_generated_at = timezone.now()
            order.invoice_content = render_invoice_document(order)
            order.save(update_fields=["invoice_number", "invoice_generated_at", "invoice_content", "updated_at"])
        _finish_outbox(outbox)
        return {"status": "generated", "order_id": order.id, "invoice_number": order.invoice_number}
    except Exception as exc:
        _fail_outbox(outbox, self, "generate_order_invoice_task", exc)
        raise


def _cancel_unpaid_order_and_restock(order_id: int, min_age_seconds: int = 0) -> bool:
    """Cancel a stale unpaid order and put its stock back."""
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(id=order_id).first()
        if not order or order.status != OrderStatus.PENDING or order.payment_status != PaymentStatus.UNPAID:
            return False
        if min_age_seconds > 0 and order.created_at > timezone.now() - timedelta(seconds=min_age_seconds):
            return False

        items = list(order.items.all())
        product_ids = sorted(i.product_id for i in items)
        locked = {p.id: p for p in Product.objects.select_for_update().filter(id__in=product_ids)}
        for item in items:
            prod = locked.get(item.product_id)
            if prod:
                prod.stock_quantity += item.quantity
                prod.version += 1
                prod.save(update_fields=["stock_quantity", "version", "updated_at"])

        order.status = OrderStatus.CANCELLED
        order.version += 1
        order.save(update_fields=["status", "version", "updated_at"])
        return True


@shared_task(bind=True, max_retries=2, acks_late=True, time_limit=60)
def check_unpaid_order_expiry_task(self, order_id: int, min_age_seconds: int = 1800):
    cancelled = _cancel_unpaid_order_and_restock(order_id, min_age_seconds=min_age_seconds)
    return {"status": "expired_and_cancelled" if cancelled else "no_action_needed", "order_id": order_id}


@shared_task(bind=True, max_retries=1, time_limit=120)
def expire_unpaid_orders_task(self, expiry_minutes: int = 30):
    cutoff = timezone.now() - timedelta(minutes=expiry_minutes)
    stale_ids = list(
        Order.objects.filter(
            status=OrderStatus.PENDING, payment_status=PaymentStatus.UNPAID, created_at__lt=cutoff
        ).values_list("id", flat=True)[:100]
    )
    cancelled = sum(1 for oid in stale_ids if _cancel_unpaid_order_and_restock(oid))
    return {"expired_cancelled_count": cancelled}


@shared_task(bind=True, max_retries=1, time_limit=120)
def cleanup_stale_guest_carts_task(self, older_than_days: int = 7):
    cutoff = timezone.now() - timedelta(days=older_than_days)
    deleted, _ = Cart.objects.filter(user__isnull=True, updated_at__lt=cutoff).delete()
    return {"deleted_rows": deleted}


def replay_outbox_message(outbox_msg: OutboxMessage) -> dict:
    """Re-queue a FAILED or PENDING outbox event (blocks already PROCESSED rows)."""
    if outbox_msg.status == OutboxStatus.PROCESSED:
        return {
            "replayed": False,
            "reason": "Event is already PROCESSED (idempotent replay blocked).",
            "public_id": str(outbox_msg.public_id),
        }

    with transaction.atomic():
        locked = OutboxMessage.objects.select_for_update().get(id=outbox_msg.id)
        locked.status = OutboxStatus.PENDING
        locked.retry_count = 0
        locked.error_message = ""
        locked.save(update_fields=["status", "retry_count", "error_message", "updated_at"])

    dispatched = True
    try:
        dispatch_single_outbox_message(locked)
    except Exception:
        dispatched = False

    return {
        "replayed": True,
        "dispatched_immediately": dispatched,
        "public_id": str(locked.public_id),
        "event_type": locked.event_type,
        "status": locked.status,
    }
