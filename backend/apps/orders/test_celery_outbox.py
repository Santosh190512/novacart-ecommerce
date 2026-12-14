"""
Automated Test Suite for Celery Background Tasks, Transactional Outbox Pattern,
Dual-Write Protection, and Idempotent Worker Processing.
"""
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.db import transaction
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product
from apps.users.models import Address
from .models import Order, OrderItem, OrderStatus, OutboxMessage, OutboxStatus, PaymentStatus
from .services import cancel_order, confirm_order_payment, create_order_from_cart
from .tasks import (
    dispatch_single_outbox_message,
    generate_order_sales_report_task,
    process_pending_outbox_messages_task,
    process_post_order_work_task,
    send_order_confirmation_email_task,
    send_order_status_notification_task,
)

User = get_user_model()


@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class CeleryAndTransactionalOutboxTests(TestCase):
    """
    Tests proving Celery background task execution, Transactional Outbox atomicity,
    at-least-once delivery recovery, and task idempotency.
    """

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="developer@novacart.dev",
            password="StrongPassword123!",
        )
        self.address = Address.objects.create(
            user=self.user,
            full_name="Alex River",
            street_line_1="456 Distributed Way",
            city="Cloud City",
            state="CA",
            postal_code="94016",
            country="US",
            is_default=True,
        )
        self.category = Category.objects.create(name="Servers", slug="servers")
        self.product = Product.objects.create(
            category=self.category,
            name="Rackmount Server 1U",
            slug="rackmount-server-1u",
            sku="SRV-1U-001",
            base_price=Decimal("1200.00"),
            stock_quantity=10,
        )
        self.cart = Cart.objects.create(user=self.user)
        self.cart_item = CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            quantity=2,
        )
        mail.outbox = []

    def test_outbox_messages_created_atomically_with_order(self):
        """
        Verifies that OutboxMessage records (for email and post-processing)
        are created in the database during order placement.
        """
        order, created = create_order_from_cart(user=self.user)
        self.assertTrue(created)

        # Check OutboxMessage records
        email_msg = OutboxMessage.objects.filter(
            event_type="order.confirmation_email",
            payload__order_id=order.id,
        ).first()
        self.assertIsNotNone(email_msg)
        self.assertEqual(email_msg.idempotency_key, f"outbox-email-{order.order_number}")

        post_msg = OutboxMessage.objects.filter(
            event_type="order.post_processing",
            payload__order_id=order.id,
        ).first()
        self.assertIsNotNone(post_msg)

    def test_dual_write_rollback_safety(self):
        """
        Dual-Write Problem Defense:
        If an order creation fails and rolls back, NO OutboxMessage or Celery task
        should ever be committed. Prevents phantom background notifications.
        """
        initial_outbox_count = OutboxMessage.objects.count()

        # Intentionally request quantity higher than available stock to trigger rollback
        self.product.stock_quantity = 1
        self.product.save(update_fields=["stock_quantity"])

        with self.assertRaises(ValidationError):
            create_order_from_cart(user=self.user)

        # Outbox table must NOT have grown
        self.assertEqual(OutboxMessage.objects.count(), initial_outbox_count)
        self.assertEqual(len(mail.outbox), 0)

    def test_broker_failure_resilience_outbox_relay_recovers_messages(self):
        """
        Failure Scenario: If the Celery/Redis broker is completely down when an order
        is placed, the OutboxMessage remains safely stored as PENDING in PostgreSQL.
        The Outbox Relay Worker recovers it and successfully executes the tasks once recovered.
        """
        # Place order while simulating Celery broker connection crash during on_commit dispatch
        with patch("apps.orders.tasks.send_order_confirmation_email_task.delay") as mock_delay:
            mock_delay.side_effect = ConnectionError("Redis broker is unreachable at localhost:6379")

            order, created = create_order_from_cart(user=self.user)
            self.assertTrue(created)

        # The OutboxMessage MUST still exist in PostgreSQL with status PENDING
        outbox_email = OutboxMessage.objects.get(
            event_type="order.confirmation_email",
            payload__order_id=order.id,
        )
        self.assertEqual(outbox_email.status, OutboxStatus.PENDING)

        # Now simulate the Outbox Relay running when the broker/network is restored
        with patch("apps.orders.tasks.send_order_confirmation_email_task.delay") as mock_retry_delay:
            result = process_pending_outbox_messages_task(batch_size=10)
            self.assertGreaterEqual(result["processed_count"], 1)
            mock_retry_delay.assert_called()

    def test_send_order_confirmation_email_task_execution_and_idempotency(self):
        """
        Tests that send_order_confirmation_email_task dispatches an email,
        updates outbox status to PROCESSED, and is strictly idempotent on replay.
        """
        order, _ = create_order_from_cart(user=self.user)
        outbox_msg = OutboxMessage.objects.get(
            event_type="order.confirmation_email",
            payload__order_id=order.id,
        )

        # First run: Should send email
        res1 = send_order_confirmation_email_task(order.id, outbox_id=outbox_msg.id)
        self.assertEqual(res1["status"], "sent")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(order.order_number, mail.outbox[0].subject)
        self.assertIn("$2400.00", mail.outbox[0].body)

        outbox_msg.refresh_from_db()
        self.assertEqual(outbox_msg.status, OutboxStatus.PROCESSED)
        self.assertIsNotNone(outbox_msg.processed_at)

        # Second run (Idempotency Replay): Must detect PROCESSED and NOT send duplicate email
        res2 = send_order_confirmation_email_task(order.id, outbox_id=outbox_msg.id)
        self.assertEqual(res2["status"], "already_processed")
        self.assertEqual(len(mail.outbox), 1)  # Still exactly 1 email!

    def test_transient_failure_and_retry_exhaustion_dead_letter(self):
        """
        Tests that when an unrecoverable failure occurs and retries reach max_retries,
        the OutboxMessage transitions to FAILED status (Dead-Letter state).
        """
        order, _ = create_order_from_cart(user=self.user)
        outbox_msg = OutboxMessage.objects.get(
            event_type="order.confirmation_email",
            payload__order_id=order.id,
        )
    def test_transient_failure_and_retry_exhaustion_dead_letter(self):
        """
        Tests that when an unrecoverable failure occurs and retries reach max_retries,
        the OutboxMessage transitions to FAILED status (Dead-Letter state).
        """
        order, _ = create_order_from_cart(user=self.user)
        outbox_msg = OutboxMessage.objects.get(
            event_type="order.confirmation_email",
            payload__order_id=order.id,
        )
        outbox_msg.max_retries = 1
        outbox_msg.save(update_fields=["max_retries"])

        with patch("apps.orders.tasks.send_mail", side_effect=RuntimeError("SMTP Server down")):
            with self.assertRaises(RuntimeError):
                send_order_confirmation_email_task(order.id, outbox_id=outbox_msg.id)

        outbox_msg.refresh_from_db()
        self.assertEqual(outbox_msg.status, OutboxStatus.FAILED)
        self.assertIn("SMTP Server down", outbox_msg.error_message)

    def test_post_order_work_updates_profile_lifetime_metrics(self):
        """
        Tests that process_post_order_work_task updates customer lifetime metrics in Redis
        without blocking the checkout HTTP response.
        """
        order, _ = create_order_from_cart(user=self.user)
        outbox_msg = OutboxMessage.objects.get(
            event_type="order.post_processing",
            payload__order_id=order.id,
        )

        res = process_post_order_work_task(order.id, outbox_id=outbox_msg.id)
        self.assertEqual(res["status"], "post_order_work_completed")

        from django.core.cache import cache
        cached_metrics = cache.get(f"user_metrics:{self.user.id}")
        self.assertIsNotNone(cached_metrics)
        self.assertEqual(cached_metrics["lifetime_spend"], str(order.grand_total))
        self.assertEqual(cached_metrics["total_orders_placed"], 1)
        self.assertEqual(cached_metrics["last_order_number"], order.order_number)

        outbox_msg.refresh_from_db()
        self.assertEqual(outbox_msg.status, OutboxStatus.PROCESSED)

    def test_order_status_notification_task_on_payment_and_cancel(self):
        """
        Tests order status notifications for payment confirmation and cancellation.
        """
        order, _ = create_order_from_cart(user=self.user)

        # Confirm payment
        confirm_order_payment(order, {"mock_token": "valid_token"})
        notif_paid = OutboxMessage.objects.filter(
            event_type="order.status_notification",
            payload__new_status="paid",
        ).first()
        self.assertIsNotNone(notif_paid)

        # Execute notification task
        res = send_order_status_notification_task(order.id, "paid", outbox_id=notif_paid.id)
        self.assertEqual(res["status"], "notified")
        self.assertTrue(any("PAID" in m.subject for m in mail.outbox))

    def test_generate_order_sales_report_task(self):
        """
        Tests asynchronous generation of order sales and revenue analytics.
        """
        order, _ = create_order_from_cart(user=self.user)
        confirm_order_payment(order, {"mock_token": "valid_token"})

        report = generate_order_sales_report_task(user_id=self.user.id)
        self.assertGreaterEqual(report["total_orders"], 1)
        self.assertEqual(report["total_revenue"], str(order.grand_total))
        self.assertIn("status_breakdown", report)
