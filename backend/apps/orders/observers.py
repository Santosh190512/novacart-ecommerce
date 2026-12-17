"""Observer pattern for post-commit order events (emails, invoices, analytics)."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import logging

logger = logging.getLogger(__name__)


def _safe_call(label: str, fn, *args, **kwargs) -> None:
    """Dispatch a background task without crashing the HTTP request if Redis is down."""
    try:
        fn(*args, **kwargs)
    except Exception as exc:
        logger.warning("[%s] Task deferred to Outbox/Beat: %s", label, exc)


@dataclass(frozen=True)
class OrderDomainEvent:
    """Event emitted after an order transaction commits."""
    event_name: str
    order_id: int
    order_number: str
    metadata: dict = field(default_factory=dict)


class OrderObserver(ABC):
    """Base interface for listeners reacting to order events."""

    @abstractmethod
    def handle(self, event: OrderDomainEvent) -> None:
        """Handle an order lifecycle event."""


class AsyncNotificationObserver(OrderObserver):
    """Queues order confirmation, status emails, and unpaid-order expiry checks."""

    def handle(self, event: OrderDomainEvent) -> None:
        from .tasks import (
            check_unpaid_order_expiry_task,
            send_order_confirmation_email_task,
            send_order_status_notification_task,
        )

        if event.event_name == "order.placed":
            _safe_call(
                "Email",
                send_order_confirmation_email_task.delay,
                event.order_id,
                outbox_id=event.metadata.get("outbox_email_id"),
            )
            _safe_call(
                "Expiry",
                check_unpaid_order_expiry_task.apply_async,
                args=[event.order_id],
                kwargs={"min_age_seconds": 1800},
                countdown=1800,
            )
        elif event.event_name in ("order.paid", "order.cancelled", "order.status_updated"):
            _safe_call(
                "StatusEmail",
                send_order_status_notification_task.delay,
                event.order_id,
                event.metadata.get("new_status", "updated"),
                outbox_id=event.metadata.get("outbox_notif_id"),
            )


class InvoiceGenerationObserver(OrderObserver):
    """Queues tax invoice generation when an order is paid."""

    def handle(self, event: OrderDomainEvent) -> None:
        if event.event_name != "order.paid":
            return
        from .tasks import generate_order_invoice_task

        _safe_call(
            "Invoice",
            generate_order_invoice_task.delay,
            event.order_id,
            outbox_id=event.metadata.get("outbox_invoice_id"),
        )


class PostOrderAnalyticsObserver(OrderObserver):
    """Queues customer lifetime spend/order stats update in Redis."""

    def handle(self, event: OrderDomainEvent) -> None:
        if event.event_name != "order.placed":
            return
        from .tasks import process_post_order_work_task

        _safe_call(
            "Analytics",
            process_post_order_work_task.delay,
            event.order_id,
            outbox_id=event.metadata.get("outbox_post_id"),
        )


class OrderEventDispatcher:
    """Holds subscribed observers and notifies them on each order event."""

    def __init__(self, observers: list[OrderObserver] | None = None):
        self._observers: list[OrderObserver] = list(observers or [])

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
                logger.warning("[OrderEventDispatcher] %s failed: %s", observer.__class__.__name__, exc)


default_order_dispatcher = OrderEventDispatcher(
    observers=[
        AsyncNotificationObserver(),
        InvoiceGenerationObserver(),
        PostOrderAnalyticsObserver(),
    ]
)
