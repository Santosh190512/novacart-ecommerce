"""
Celery Background Tasks for Order Processing, Transactional Outbox, and Notifications.

SDE-1 Core Celery Concepts Demonstrated:
1. Producer-Consumer Decoupling (HTTP thread never waits on SMTP/PDF/analytics I/O).
2. At-Least-Once Delivery (`acks_late=True`) paired with Idempotent Tasks.
3. Retries + Exponential Backoff + Jitter (`autoretry_for`, `retry_backoff=True`, `retry_jitter=True`).
4. Hard & Soft Time Limits (`time_limit`, `soft_time_limit`) preventing hung workers.
5. Celery Beat Scheduled Jobs (Outbox Relay, Unpaid Order Expiry, Cache Warmer, Cart Cleanup).
6. Dead-Letter Queue (`dead_letter` queue + `OutboxStatus.FAILED`) for exhausted tasks.
"""
from datetime import timedelta
from decimal import Decimal
import logging
from typing import Optional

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


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=5,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    acks_late=True,
    time_limit=120,
    soft_time_limit=90,
)
def send_order_confirmation_email_task(self, order_id: int, outbox_id: Optional[int] = None):
    """Asynchronously formats and sends an idempotent order confirmation receipt."""
    outbox_msg = None
    if outbox_id:
        try:
            outbox_msg = OutboxMessage.objects.get(id=outbox_id)
            if outbox_msg.status == OutboxStatus.PROCESSED:
                return {"status": "already_processed", "order_id": order_id}
            outbox_msg.status = OutboxStatus.PROCESSING
            outbox_msg.retry_count = self.request.retries
            outbox_msg.save(update_fields=["status", "retry_count", "updated_at"])
        except OutboxMessage.DoesNotExist:
            pass

    try:
        order = Order.objects.select_related("user").prefetch_related("items").get(id=order_id)
        recipient_email = order.user.email
        recipient_name = order.shipping_address_snapshot.get("full_name", order.user.email)

        items_summary = "\n".join(
            f"  - {item.quantity}x {item.product_name} (SKU: {item.product_sku}) @ ${item.unit_price} = ${item.line_total}"
            for item in order.items.all()
        )
        shipping = order.shipping_address_snapshot
        dest_str = (
            f"{shipping.get('street_line_1', '')}, {shipping.get('city', '')}, "
            f"{shipping.get('state', '')} {shipping.get('postal_code', '')}, {shipping.get('country', '')}"
        )

        subject = f"Order Confirmation — {order.order_number}"
        body = (
            f"Hello {recipient_name},\n\n"
            f"Thank you for shopping with NovaCart! We received your order {order.order_number}.\n\n"
            f"--- ORDER SUMMARY ---\n"
            f"Order Number: {order.order_number}\n"
            f"Payment Method: {order.payment_method}\n"
            f"Payment Status: {order.get_payment_status_display()}\n\n"
            f"--- ITEMS PURCHASED ---\n"
            f"{items_summary}\n\n"
            f"Subtotal:     ${order.subtotal}\n"
            f"Discount:    -${order.discount_amount}\n"
            f"Shipping Fee: ${order.shipping_fee}\n"
            f"Tax (8%):     ${order.tax_amount}\n"
            f"Grand Total:  ${order.grand_total}\n\n"
            f"--- SHIPPING DESTINATION ---\n"
            f"{dest_str}\n\n"
            f"Best regards,\nThe NovaCart Team"
        )

        send_mail(
            subject=subject,
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient_email],
            fail_silently=False,
        )

        if outbox_msg:
            outbox_msg.status = OutboxStatus.PROCESSED
            outbox_msg.processed_at = timezone.now()
            outbox_msg.error_message = ""
            outbox_msg.save(update_fields=["status", "processed_at", "error_message", "updated_at"])

        return {"status": "sent", "order_id": order_id, "recipient": recipient_email}

    except SoftTimeLimitExceeded:
        if outbox_msg:
            outbox_msg.error_message = "Task exceeded soft execution time limit (90s)."
            outbox_msg.save(update_fields=["error_message", "updated_at"])
        raise

    except Exception as exc:
        if outbox_msg:
            current_retries = getattr(self.request, "retries", 0) + 1
            outbox_msg.retry_count = current_retries
            outbox_msg.error_message = str(exc)
            if current_retries >= outbox_msg.max_retries or current_retries >= self.max_retries:
                outbox_msg.status = OutboxStatus.FAILED
                _enqueue_dead_letter("send_order_confirmation_email_task", str(exc), outbox_msg.id)
            outbox_msg.save(update_fields=["retry_count", "error_message", "status", "updated_at"])
        raise exc


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=5,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    acks_late=True,
    time_limit=120,
    soft_time_limit=90,
)
def send_order_status_notification_task(self, order_id: int, new_status: str, outbox_id: Optional[int] = None):
    """Notifies customer when order transitions to PAID, SHIPPED, DELIVERED, or CANCELLED."""
    outbox_msg = None
    if outbox_id:
        try:
            outbox_msg = OutboxMessage.objects.get(id=outbox_id)
            if outbox_msg.status == OutboxStatus.PROCESSED:
                return {"status": "already_processed", "order_id": order_id}
            outbox_msg.status = OutboxStatus.PROCESSING
            outbox_msg.retry_count = self.request.retries
            outbox_msg.save(update_fields=["status", "retry_count", "updated_at"])
        except OutboxMessage.DoesNotExist:
            pass

    try:
        order = Order.objects.select_related("user").get(id=order_id)
        subject = f"Order Status Update: {order.order_number} is now {new_status.upper()}"
        body = (
            f"Hello {order.user.email},\n\n"
            f"Your order {order.order_number} has been updated to: {new_status.upper()}.\n"
            f"Fulfillment Status: {order.get_status_display()}\n"
            f"Payment Status: {order.get_payment_status_display()}\n\n"
            f"NovaCart Team"
        )
        send_mail(
            subject=subject,
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[order.user.email],
            fail_silently=False,
        )

        if outbox_msg:
            outbox_msg.status = OutboxStatus.PROCESSED
            outbox_msg.processed_at = timezone.now()
            outbox_msg.error_message = ""
            outbox_msg.save(update_fields=["status", "processed_at", "error_message", "updated_at"])

        return {"status": "notified", "order_id": order_id, "new_status": new_status}

    except Exception as exc:
        if outbox_msg:
            current_retries = getattr(self.request, "retries", 0) + 1
            outbox_msg.retry_count = current_retries
            outbox_msg.error_message = str(exc)
            if current_retries >= outbox_msg.max_retries or current_retries >= self.max_retries:
                outbox_msg.status = OutboxStatus.FAILED
                _enqueue_dead_letter("send_order_status_notification_task", str(exc), outbox_msg.id)
            outbox_msg.save(update_fields=["retry_count", "error_message", "status", "updated_at"])
        raise exc


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=5,
    autoretry_for=(Exception,),
    retry_backoff=True,
    acks_late=True,
)
def process_post_order_work_task(self, order_id: int, outbox_id: Optional[int] = None):
    """Updates customer lifetime spend & order count metrics in Redis cache (String + Hash)."""
    outbox_msg = None
    if outbox_id:
        try:
            outbox_msg = OutboxMessage.objects.get(id=outbox_id)
            if outbox_msg.status == OutboxStatus.PROCESSED:
                return {"status": "already_processed"}
            outbox_msg.status = OutboxStatus.PROCESSING
            outbox_msg.save(update_fields=["status", "updated_at"])
        except OutboxMessage.DoesNotExist:
            pass

    try:
        order = Order.objects.select_related("user", "user__profile").get(id=order_id)
        user = order.user

        user_orders_count = Order.objects.filter(user=user).count()
        paid_agg = Order.objects.filter(user=user).aggregate(total=Sum("grand_total"))
        total_spend = paid_agg["total"] or order.grand_total

        metrics_payload = {
            "lifetime_spend": str(total_spend),
            "total_orders_placed": user_orders_count,
            "last_order_number": order.order_number,
        }
        cache.set(f"user_metrics:{user.id}", metrics_payload, timeout=86400)

        # Also persist as a Redis Hash (Phase 10: Redis Hash data type demo) with graceful fallback
        try:
            redis_client = getattr(cache, "client", None)
            if redis_client and hasattr(redis_client, "get_client"):
                raw_redis = redis_client.get_client()
                hash_key = f"novacart:user_stats:{user.id}"
                raw_redis.hset(
                    hash_key,
                    mapping={
                        "lifetime_spend": str(total_spend),
                        "total_orders_placed": str(user_orders_count),
                        "last_order_number": order.order_number,
                    },
                )
                raw_redis.expire(hash_key, 86400)
        except Exception:
            pass

        if outbox_msg:
            outbox_msg.status = OutboxStatus.PROCESSED
            outbox_msg.processed_at = timezone.now()
            outbox_msg.save(update_fields=["status", "processed_at", "updated_at"])

        return {"status": "post_order_work_completed", "order_id": order_id, "user_id": user.id}

    except Exception as exc:
        if outbox_msg:
            outbox_msg.retry_count = self.request.retries + 1
            outbox_msg.error_message = str(exc)
            if self.request.retries >= self.max_retries:
                outbox_msg.status = OutboxStatus.FAILED
            outbox_msg.save(update_fields=["retry_count", "error_message", "status", "updated_at"])
        raise exc


@shared_task(bind=True, max_retries=2, time_limit=180, soft_time_limit=150)
def generate_order_sales_report_task(self, user_id: Optional[int] = None):
    """Aggregates platform order volume, revenue, tax, and status breakdown asynchronously."""
    total_orders = Order.objects.count()
    revenue_agg = Order.objects.filter(payment_status="paid").aggregate(
        total_revenue=Sum("grand_total"),
        total_tax=Sum("tax_amount"),
        total_shipping=Sum("shipping_fee"),
    )
    status_counts = list(Order.objects.values("status").annotate(count=Count("id")).order_by("-count"))
    return {
        "generated_at": timezone.now().isoformat(),
        "total_orders": total_orders,
        "total_revenue": str(revenue_agg["total_revenue"] or Decimal("0.00")),
        "total_tax_collected": str(revenue_agg["total_tax"] or Decimal("0.00")),
        "total_shipping_collected": str(revenue_agg["total_shipping"] or Decimal("0.00")),
        "status_breakdown": status_counts,
    }


@shared_task(bind=True, max_retries=1, time_limit=60)
def process_pending_outbox_messages_task(self, batch_size: int = 50):
    """
    Celery Beat Outbox Relay (every 60s):
    Recovers PENDING outbox rows using `select_for_update(skip_locked=True)` so parallel
    workers never contend on the same rows.
    """
    with transaction.atomic():
        pending_messages = list(
            OutboxMessage.objects.select_for_update(skip_locked=True)
            .filter(status=OutboxStatus.PENDING)
            .order_by("created_at")[:batch_size]
        )
        if not pending_messages:
            return {"processed_count": 0}

        dispatched_count = 0
        for msg in pending_messages:
            try:
                dispatch_single_outbox_message(msg)
                dispatched_count += 1
            except Exception as exc:
                msg.retry_count += 1
                msg.error_message = str(exc)
                if msg.retry_count >= msg.max_retries:
                    msg.status = OutboxStatus.FAILED
                    _enqueue_dead_letter("outbox_relay", str(exc), msg.id)
                msg.save(update_fields=["retry_count", "error_message", "status", "updated_at"])

        return {"processed_count": dispatched_count}


def dispatch_single_outbox_message(msg: OutboxMessage):
    """Routes an OutboxMessage to its target Celery task."""
    event = msg.event_type
    payload = msg.payload

    if event == "order.confirmation_email":
        send_order_confirmation_email_task.delay(payload.get("order_id"), outbox_id=msg.id)
    elif event == "order.status_notification":
        send_order_status_notification_task.delay(
            payload.get("order_id"), payload.get("new_status"), outbox_id=msg.id
        )
    elif event == "order.post_processing":
        process_post_order_work_task.delay(payload.get("order_id"), outbox_id=msg.id)
    elif event == "order.invoice_requested":
        generate_order_invoice_task.delay(payload.get("order_id"), outbox_id=msg.id)
    else:
        logger.warning("Unrecognized outbox event type: %s", event)


def _enqueue_dead_letter(task_name: str, error_message: str, outbox_id: Optional[int] = None) -> None:
    """Safely routes permanently failed tasks to the `dead_letter` queue."""
    try:
        record_dead_letter_task.delay(task_name=task_name, error_message=error_message, outbox_id=outbox_id)
    except Exception:
        pass


@shared_task(bind=True, max_retries=0, time_limit=30)
def record_dead_letter_task(self, task_name: str, error_message: str, outbox_id: Optional[int] = None):
    """Dead-Letter Queue (DLQ) sink capturing permanently failed tasks for operator review."""
    logger.error("[DLQ] Permanently failed task='%s' outbox_id=%s error='%s'", task_name, outbox_id, error_message)
    return {
        "status": "dead_letter_recorded",
        "task_name": task_name,
        "outbox_id": outbox_id,
        "error_message": error_message,
    }


def render_invoice_document(order: Order) -> str:
    """Renders a clean plain-text tax invoice for an Order."""
    shipping = order.shipping_address_snapshot or {}
    recipient = shipping.get("full_name", order.user.email)
    address_line = ", ".join(
        part
        for part in [
            shipping.get("street_line_1", ""),
            shipping.get("city", ""),
            shipping.get("state", ""),
            shipping.get("postal_code", ""),
            shipping.get("country", ""),
        ]
        if part
    )
    item_lines = "\n".join(
        f"  {idx}. {item.product_name} (SKU: {item.product_sku}) | "
        f"Qty: {item.quantity} x ${item.unit_price} = ${item.line_total}"
        for idx, item in enumerate(order.items.all(), start=1)
    )
    return (
        f"============================================================\n"
        f"                   NOVACART TAX INVOICE                     \n"
        f"============================================================\n"
        f"Invoice Number : {order.invoice_number}\n"
        f"Order Number   : {order.order_number}\n"
        f"Issued At (UTC): {timezone.now().strftime('%Y-%m-%d %H:%M:%S UTC')}\n"
        f"Customer       : {recipient} <{order.user.email}>\n"
        f"Ship To        : {address_line}\n"
        f"Payment Status : {order.get_payment_status_display()} ({order.payment_method})\n"
        f"Transaction ID : {order.transaction_id or 'N/A'}\n"
        f"------------------------------------------------------------\n"
        f"LINE ITEMS:\n"
        f"{item_lines}\n"
        f"------------------------------------------------------------\n"
        f"Subtotal       : ${order.subtotal}\n"
        f"Discount       : -${order.discount_amount}\n"
        f"Shipping Fee   : ${order.shipping_fee}\n"
        f"Tax (8%)       : ${order.tax_amount}\n"
        f"GRAND TOTAL    : ${order.grand_total}\n"
        f"============================================================\n"
    )


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=5,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    acks_late=True,
    time_limit=120,
    soft_time_limit=90,
)
def generate_order_invoice_task(self, order_id: int, outbox_id: Optional[int] = None):
    """Idempotent asynchronous invoice generator storing invoice text in PostgreSQL."""
    outbox_msg = None
    if outbox_id:
        try:
            outbox_msg = OutboxMessage.objects.get(id=outbox_id)
            if outbox_msg.status == OutboxStatus.PROCESSED:
                return {"status": "already_processed", "order_id": order_id}
            outbox_msg.status = OutboxStatus.PROCESSING
            outbox_msg.save(update_fields=["status", "updated_at"])
        except OutboxMessage.DoesNotExist:
            pass

    try:
        order = Order.objects.select_related("user").prefetch_related("items").get(id=order_id)
        if not order.invoice_number or not order.invoice_content:
            order.invoice_number = f"INV-{order.order_number}"
            order.invoice_generated_at = timezone.now()
            order.invoice_content = render_invoice_document(order)
            order.save(
                update_fields=["invoice_number", "invoice_generated_at", "invoice_content", "updated_at"]
            )

        if outbox_msg:
            outbox_msg.status = OutboxStatus.PROCESSED
            outbox_msg.processed_at = timezone.now()
            outbox_msg.error_message = ""
            outbox_msg.save(update_fields=["status", "processed_at", "error_message", "updated_at"])

        return {"status": "generated", "order_id": order.id, "invoice_number": order.invoice_number}

    except Exception as exc:
        if outbox_msg:
            current_retries = getattr(self.request, "retries", 0) + 1
            outbox_msg.retry_count = current_retries
            outbox_msg.error_message = str(exc)
            if current_retries >= outbox_msg.max_retries or current_retries >= self.max_retries:
                outbox_msg.status = OutboxStatus.FAILED
                _enqueue_dead_letter("generate_order_invoice_task", str(exc), outbox_msg.id)
            outbox_msg.save(update_fields=["retry_count", "error_message", "status", "updated_at"])
        raise exc


def _cancel_unpaid_order_and_restock(order_id: int, min_age_seconds: int = 0) -> bool:
    """Atomically cancels a stale PENDING + UNPAID order and restores stock in sorted ID order."""
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(id=order_id).first()
        if not order or order.status != OrderStatus.PENDING or order.payment_status != PaymentStatus.UNPAID:
            return False
        if min_age_seconds > 0 and order.created_at > timezone.now() - timedelta(seconds=min_age_seconds):
            return False

        items = list(order.items.all())
        product_ids = sorted(item.product_id for item in items)
        locked_products = {
            p.id: p for p in Product.objects.select_for_update().filter(id__in=product_ids)
        }
        for item in items:
            prod = locked_products.get(item.product_id)
            if prod:
                prod.stock_quantity = prod.stock_quantity + item.quantity
                prod.version = prod.version + 1
                prod.save(update_fields=["stock_quantity", "version", "updated_at"])

        order.status = OrderStatus.CANCELLED
        order.version = order.version + 1
        order.save(update_fields=["status", "version", "updated_at"])
        return True


@shared_task(bind=True, max_retries=2, acks_late=True, time_limit=60)
def check_unpaid_order_expiry_task(self, order_id: int, min_age_seconds: int = 1800):
    """Delayed task canceling an unpaid order after reservation timeout."""
    cancelled = _cancel_unpaid_order_and_restock(order_id, min_age_seconds=min_age_seconds)
    return {"status": "expired_and_cancelled" if cancelled else "no_action_needed", "order_id": order_id}


@shared_task(bind=True, max_retries=1, time_limit=120)
def expire_unpaid_orders_task(self, expiry_minutes: int = 30):
    """Celery Beat sweeper catching stale unpaid orders every 15 minutes."""
    cutoff = timezone.now() - timedelta(minutes=expiry_minutes)
    stale_order_ids = list(
        Order.objects.filter(
            status=OrderStatus.PENDING,
            payment_status=PaymentStatus.UNPAID,
            created_at__lt=cutoff,
        ).values_list("id", flat=True)[:100]
    )
    cancelled_count = sum(1 for oid in stale_order_ids if _cancel_unpaid_order_and_restock(oid))
    return {"expired_cancelled_count": cancelled_count}


@shared_task(bind=True, max_retries=1, time_limit=120)
def cleanup_stale_guest_carts_task(self, older_than_days: int = 7):
    """Celery Beat daily cleanup pruning abandoned anonymous guest carts."""
    cutoff = timezone.now() - timedelta(days=older_than_days)
    deleted_count, _ = Cart.objects.filter(user__isnull=True, updated_at__lt=cutoff).delete()
    return {"deleted_rows": deleted_count}


def replay_outbox_message(outbox_msg: OutboxMessage) -> dict:
    """Safely replays a FAILED (DLQ) or PENDING outbox event (blocks replay of PROCESSED)."""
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
