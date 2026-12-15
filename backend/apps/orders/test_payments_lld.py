"""
Automated Tests for Payment Gateways, Signed Webhooks, Coupon Pricing,
Optimistic Locking, and LLD Design Patterns (Strategy, Factory, Adapter,
Decorator, Singleton, Repository, Observer).
"""
from decimal import Decimal
import hashlib
import hmac
import json
from unittest.mock import MagicMock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.cart.services import add_item_to_cart, get_or_create_cart
from apps.catalog.models import Category, Product
from apps.users.models import Address
from .models import (
    Order,
    OrderStatus,
    PaymentStatus,
    PaymentTransaction,
    PaymentTransactionStatus,
    PaymentWebhookEvent,
)
from .payments import (
    BasePaymentGateway,
    PaymentGatewayFactory,
    PaymentGatewayRegistry,
    PaymentResult,
    RazorpayGatewayAdapter,
    RetryAndLoggingGatewayDecorator,
    TransientPaymentGatewayError,
)
from .repositories import OptimisticLockConflictError, ProductRepository
from .services import cancel_order, create_order_from_cart

User = get_user_model()


class PaymentAndLLDTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(email="buyer@novacart.dev", password="Password123!")
        self.admin = User.objects.create_superuser(email="admin@novacart.dev", password="AdminPassword123!")
        self.address = Address.objects.create(
            user=self.user,
            full_name="Buyer One",
            phone_number="9999999999",
            street_line_1="100 Cloud Ave",
            city="Bengaluru",
            state="KA",
            postal_code="560001",
            country="India",
            is_default=True,
        )
        self.category = Category.objects.create(name="Audio", slug="audio")
        self.product = Product.objects.create(
            category=self.category,
            name="Studio Headphones Pro",
            slug="studio-headphones-pro",
            sku="NV-AUD-001",
            base_price=Decimal("200.00"),
            stock_quantity=10,
        )

    def _create_order(self, payment_method="mock_card", coupon_code=None):
        cart = get_or_create_cart(user=self.user)
        add_item_to_cart(cart=cart, product=self.product, quantity=1)
        order, _ = create_order_from_cart(
            user=self.user,
            shipping_address_id=str(self.address.public_id),
            payment_method=payment_method,
            coupon_code=coupon_code,
        )
        return order

    def test_singleton_registry_and_factory_strategies(self):
        reg1 = PaymentGatewayRegistry()
        reg2 = PaymentGatewayRegistry()
        self.assertIs(reg1, reg2)
        for name in ("mock_card", "upi", "razorpay", "stripe"):
            gw = PaymentGatewayFactory.create(name)
            self.assertIsInstance(gw, RetryAndLoggingGatewayDecorator)

    def test_retry_decorator_recovers_from_transient_gateway_errors(self):
        flaky_gateway = MagicMock(spec=BasePaymentGateway)
        flaky_gateway.provider_name = "flaky"
        expected = PaymentResult(
            success=True, transaction_id="TXN_RETRY_OK", status="paid", amount=Decimal("200.00"), provider="flaky"
        )
        flaky_gateway.verify_payment.side_effect = [
            TransientPaymentGatewayError("Gateway 503 timeout"),
            expected,
        ]
        decorated = RetryAndLoggingGatewayDecorator(flaky_gateway, max_retries=3, base_backoff_sec=0.001)
        order = self._create_order()

        result = decorated.verify_payment(order, {})
        self.assertTrue(result.success)
        self.assertEqual(result.transaction_id, "TXN_RETRY_OK")
        self.assertEqual(flaky_gateway.verify_payment.call_count, 2)

    def test_two_step_upi_payment_intent_and_verification(self):
        order = self._create_order(payment_method="upi")
        self.client.force_authenticate(user=self.user)

        # Step 1: Create UPI intent (with idempotency key)
        intent_res = self.client.post(
            f"/api/v1/orders/{order.public_id}/payment-intent/",
            {"payment_method": "upi"},
            HTTP_IDEMPOTENCY_KEY="pay-intent-upi-1",
            format="json",
        )
        self.assertEqual(intent_res.status_code, status.HTTP_201_CREATED)
        self.assertIn("upi_uri", intent_res.data["intent"])

        # Idempotent replay returns same PaymentTransaction
        replay_res = self.client.post(
            f"/api/v1/orders/{order.public_id}/payment-intent/",
            {"payment_method": "upi"},
            HTTP_IDEMPOTENCY_KEY="pay-intent-upi-1",
            format="json",
        )
        self.assertEqual(replay_res.data["payment"]["public_id"], intent_res.data["payment"]["public_id"])

        # Invalid VPA fails cleanly
        bad_vpa_res = self.client.post(
            f"/api/v1/orders/{order.public_id}/pay/",
            {"payment_method": "upi", "upi_vpa": "invalid-upi-id"},
            format="json",
        )
        self.assertEqual(bad_vpa_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid VPA succeeds
        ok_res = self.client.post(
            f"/api/v1/orders/{order.public_id}/pay/",
            {"payment_method": "upi", "upi_vpa": "buyer@okaxis"},
            format="json",
        )
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, PaymentStatus.PAID)
        self.assertEqual(
            PaymentTransaction.objects.filter(order=order, status=PaymentTransactionStatus.SUCCEEDED).count(), 1
        )

    def test_failed_card_attempt_allows_clean_retry_with_same_idempotency_key(self):
        order = self._create_order(payment_method="mock_card")
        self.client.force_authenticate(user=self.user)

        # Attempt 1: CVV 000 fails cleanly with 400 (must NOT burn idempotency key)
        fail_res = self.client.post(
            f"/api/v1/orders/{order.public_id}/pay/",
            {"payment_method": "mock_card", "cvv": "000"},
            HTTP_IDEMPOTENCY_KEY="retry-card-key-1",
            format="json",
        )
        self.assertEqual(fail_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Attempt 2: Retry with CVV 999 and SAME Idempotency-Key succeeds with 200 OK (never 500!)
        ok_res = self.client.post(
            f"/api/v1/orders/{order.public_id}/pay/",
            {"payment_method": "mock_card", "cvv": "999"},
            HTTP_IDEMPOTENCY_KEY="retry-card-key-1",
            format="json",
        )
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, PaymentStatus.PAID)

    def test_razorpay_hmac_signature_verification_and_refund_on_cancel(self):
        order = self._create_order(payment_method="razorpay")
        adapter = RazorpayGatewayAdapter()
        rzp_order_id = adapter.create_payment_intent(order).gateway_order_id
        rzp_payment_id = "pay_RzpValid123456"
        valid_sig = adapter.generate_checkout_signature(rzp_order_id, rzp_payment_id)

        self.client.force_authenticate(user=self.user)

        # Tampered signature rejected
        bad_res = self.client.post(
            f"/api/v1/orders/{order.public_id}/pay/",
            {
                "payment_method": "razorpay",
                "razorpay_order_id": rzp_order_id,
                "razorpay_payment_id": rzp_payment_id,
                "razorpay_signature": "tampered_sig",
            },
            format="json",
        )
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid HMAC signature accepted
        good_res = self.client.post(
            f"/api/v1/orders/{order.public_id}/pay/",
            {
                "payment_method": "razorpay",
                "razorpay_order_id": rzp_order_id,
                "razorpay_payment_id": rzp_payment_id,
                "razorpay_signature": valid_sig,
            },
            format="json",
        )
        self.assertEqual(good_res.status_code, status.HTTP_200_OK)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, PaymentStatus.PAID)

        # Cancel paid order -> restores stock & issues refund PaymentTransaction
        cancel_order(order, self.user)
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.CANCELLED)
        self.assertEqual(order.payment_status, PaymentStatus.REFUNDED)
        self.assertEqual(
            PaymentTransaction.objects.filter(order=order, status=PaymentTransactionStatus.REFUNDED).count(), 1
        )

    def test_signed_payment_webhook_verification_and_idempotency(self):
        order = self._create_order(payment_method="razorpay")
        payload = {
            "event_id": "evt_rzp_001",
            "event_type": "payment.captured",
            "order_number": order.order_number,
            "razorpay_payment_id": "pay_WebhookCaptured01",
        }
        raw_body = json.dumps(payload).encode("utf-8")
        secret = settings.RAZORPAY_WEBHOOK_SECRET
        valid_sig = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()

        # 1. Invalid signature -> HTTP 401 Unauthorized
        bad_res = self.client.post(
            "/api/v1/orders/webhooks/payment/razorpay/",
            data=raw_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE="invalid_signature",
        )
        self.assertEqual(bad_res.status_code, status.HTTP_401_UNAUTHORIZED)

        # 2. Valid signature -> marks order PAID
        res1 = self.client.post(
            "/api/v1/orders/webhooks/payment/razorpay/",
            data=raw_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=valid_sig,
        )
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertFalse(res1.data["duplicate"])
        order.refresh_from_db()
        self.assertEqual(order.payment_status, PaymentStatus.PAID)
        self.assertEqual(order.transaction_id, "pay_WebhookCaptured01")

        # 3. Duplicate webhook replay -> safely deduplicated
        res2 = self.client.post(
            "/api/v1/orders/webhooks/payment/razorpay/",
            data=raw_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=valid_sig,
        )
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertTrue(res2.data["duplicate"])
        self.assertEqual(PaymentWebhookEvent.objects.count(), 1)

    def test_coupon_pricing_strategy(self):
        # Product is $200.00; WELCOME10 => 10% = $20.00 discount -> taxable = $180.00 (>= $150 free shipping)
        # Tax = 8% of $180.00 = $14.40 -> Grand Total = $194.40
        order = self._create_order(coupon_code="WELCOME10")
        self.assertEqual(order.coupon_code, "WELCOME10")
        self.assertEqual(order.discount_amount, Decimal("20.00"))
        self.assertEqual(order.shipping_fee, Decimal("0.00"))
        self.assertEqual(order.tax_amount, Decimal("14.40"))
        self.assertEqual(order.grand_total, Decimal("194.40"))

    def test_optimistic_locking_detects_concurrent_conflicts(self):
        # Product optimistic locking
        initial_version = self.product.version
        updated = ProductRepository.update_stock_optimistically(
            product_id=self.product.id, expected_version=initial_version, new_stock=8
        )
        self.assertEqual(updated.stock_quantity, 8)
        self.assertEqual(updated.version, initial_version + 1)

        with self.assertRaises(OptimisticLockConflictError):
            ProductRepository.update_stock_optimistically(
                product_id=self.product.id, expected_version=initial_version, new_stock=5
            )

        # Order status update API optimistic locking -> 409 Conflict on stale version
        order = self._create_order()
        self.client.force_authenticate(user=self.admin)
        stale_res = self.client.patch(
            f"/api/v1/orders/{order.public_id}/status/",
            {"status": "processing", "expected_version": 999},
            format="json",
        )
        self.assertEqual(stale_res.status_code, status.HTTP_409_CONFLICT)

        ok_res = self.client.patch(
            f"/api/v1/orders/{order.public_id}/status/",
            {"status": "processing", "expected_version": order.version},
            format="json",
        )
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK)
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.PROCESSING)
