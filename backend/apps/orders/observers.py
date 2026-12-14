"""
Order Lifecycle Observer Pattern (LLD — Observer / Event Dispatcher).

Decouples core order state mutations from asynchronous side effects:
- Email confirmation & status notifications (Celery)
- Async tax invoice generation (Celery)
- Post-order user analytics cache update (Redis)

All observers are executed via `transaction.on_commit()` AFTER PostgreSQL commits
successfully, backed by `OutboxMessage` rows for at-least-once reliability.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import logging
from typing import Any, Dict, List

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OrderDomainEvent:
    """Immutable domain event passed to all subscribed `OrderObserver` instances."""
    event_name: str
    order_id: int
    order_number: str
    metadata: Dict[str, Any] = field(default_factory=dict)


class OrderObserver(ABC):
    """Observer interface reacting to Order lifecycle events."""

    @abstractmethod
    def handle(self, event: OrderDomainEvent) -> None:
        """Handles a domain event (must be non-blocking & fault-tolerant)."""


class AsyncNotificationObserver(OrderObserver):
    """Dispatches Celery email & status notification tasks on order lifecycle transitions."""

    def handle(self, event: OrderDomainEvent) -> None:
        from .tasks import (
            check_unpaid_order_expiry_task,
            send_order_confirmation_email_task,
            send_order_status_notification_task,
        )

        if event.event_name == "order.placed":
            outbox_email_id = event.metadata.get("outbox_email_id")
            try:
                send_order_confirmation_email_task.delay(event.order_id, outbox_id=outbox_email_id)
            except Exception as exc:
                logger.warning("[Observer:Email] Broker dispatch deferred to Outbox Relay: %s", exc)
            try:
                check_unpaid_order_expiry_task.apply_async(
                    args=[event.order_id],
                    kwargs={"min_age_seconds": 1800},
                    countdown=1800,
                )
            except Exception as exc:
                logger.warning("[Observer:Expiry] Delayed expiry task deferred to Beat sweeper: %s", exc)

        elif event.event_name in ("order.paid", "order.cancelled", "order.status_updated"):
            new_status = event.metadata.get("new_status", "updated")
            outbox_notif_id = event.metadata.get("outbox_notif_id")
            try:
                send_order_status_notification_task.delay(event.order_id, new_status, outbox_id=outbox_notif_id)
            except Exception as exc:
                logger.warning("[Observer:StatusEmail] Deferred to Outbox Relay: %s", exc)


class InvoiceGenerationObserver(OrderObserver):
    """Triggers asynchronous tax invoice generation once an order is paid."""

    def handle(self, event: OrderDomainEvent) -> None:
        if event.event_name != "order.paid":
            return
        from .tasks import generate_order_invoice_task

        outbox_invoice_id = event.metadata.get("outbox_invoice_id")
        try:
            generate_order_invoice_task.delay(event.order_id, outbox_id=outbox_invoice_id)
        except Exception as exc:
            logger.warning("[Observer:Invoice] Deferred to Outbox Relay: %s", exc)


class PostOrderAnalyticsObserver(OrderObserver):
    """Dispatches non-blocking customer lifetime metrics aggregation to Redis."""

    def handle(self, event: OrderDomainEvent) -> None:
        if event.event_name != "order.placed":
            return
        from .tasks import process_post_order_work_task

        outbox_post_id = event.metadata.get("outbox_post_id")
        try:
            process_post_order_work_task.delay(event.order_id, outbox_id=outbox_post_id)
        except Exception as exc:
            logger.warning("[Observer:Analytics] Deferred to Outbox Relay: %s", exc)


class OrderEventDispatcher:
    """Subject maintaining a list of subscribed `OrderObserver` instances."""

    def __init__(self, observers: List[OrderObserver] | None = None):
        self._observers: List[OrderObserver] = list(observers or [])

    def subscribe(self, observer: OrderObserver) -> None:
        if observer not in self._observers:
            self._observers.append(observer)

    def unsubscribe(self, observer: OrderObserver) -> None:
        if observer in self._observers:
            self._observers.remove(observer)

    def notify(self, event: OrderDomainEvent) -> None:
        for observer in self._observers:
            try:
                observer.handle(event)
            except Exception as exc:
                logger.warning("[OrderEventDispatcher] Observer %s failed: %s", observer.__class__.__name__, exc)


default_order_dispatcher = OrderEventDispatcher(
    observers=[
        AsyncNotificationObserver(),
        InvoiceGenerationObserver(),
        PostOrderAnalyticsObserver(),
    ]
)
