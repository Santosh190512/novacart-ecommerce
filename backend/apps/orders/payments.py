"""
Payment Gateway Integration Layer (LLD — Strategy, Adapter, Decorator, Factory & Singleton).

Design Patterns Demonstrated:
1. Strategy Pattern:  `BasePaymentGateway` defines a unified contract; concrete gateways
   (`MockCardGateway`, `UpiPaymentGateway`, `RazorpayGatewayAdapter`, `StripeGatewayAdapter`)
   are interchangeable at runtime without changing Order service logic (Open/Closed Principle).
2. Adapter Pattern:   `RazorpayGatewayAdapter` and `StripeGatewayAdapter` translate
   provider-specific request/response schemas and HMAC-SHA256 signature schemes into our
   standardized `PaymentIntentResult` and `PaymentResult` dataclasses.
3. Decorator Pattern: `RetryAndLoggingGatewayDecorator` wraps any `BasePaymentGateway` to add
   structured latency logging and exponential-backoff retries on transient failures.
4. Singleton Pattern: `PaymentGatewayRegistry` maintains a single thread-safe registry of
   supported payment gateway classes.
5. Factory Pattern:   `PaymentGatewayFactory.create(...)` instantiates and optionally decorates
   the requested gateway cleanly (Dependency Inversion).
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal
import hashlib
import hmac
import logging
import re
import threading
import time
from typing import Any, Dict, Type
import uuid

from django.conf import settings

logger = logging.getLogger(__name__)

UPI_VPA_REGEX = re.compile(r"^[a-zA-Z0-9._-]{2,64}@[a-zA-Z]{2,32}$")


class TransientPaymentGatewayError(Exception):
    """Raised when an external payment gateway experiences a transient timeout or 5xx error."""


@dataclass
class PaymentIntentResult:
    """Standardized payment intent/session returned when initiating checkout payment."""
    provider: str
    gateway_order_id: str
    amount: Decimal
    currency: str
    client_payload: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PaymentResult:
    """Standardized verification or refund result returned by every payment gateway."""
    success: bool
    transaction_id: str
    status: str
    amount: Decimal
    provider: str = ""
    error_message: str = ""
    raw_response: Dict[str, Any] = field(default_factory=dict)


# ==============================================================================
# 1. STRATEGY INTERFACE
# ==============================================================================
class BasePaymentGateway(ABC):
    """Abstract Strategy interface for payment gateway integrations."""

    provider_name: str = "base"

    @abstractmethod
    def create_payment_intent(self, order) -> PaymentIntentResult:
        """Creates a gateway payment session/order before customer confirmation."""

    @abstractmethod
    def verify_payment(self, order, payload: Dict[str, Any]) -> PaymentResult:
        """Verifies payment authorization/signature with the gateway."""

    @abstractmethod
    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        """Issues a full or partial refund for a previously captured payment."""

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        """Verifies cryptographic webhook HMAC-SHA256 signature."""
        return False


# Backward-compatible alias
BasePaymentProvider = BasePaymentGateway


# ==============================================================================
# 2. CONCRETE STRATEGIES & EXTERNAL ADAPTERS
# ==============================================================================
class MockCardGateway(BasePaymentGateway):
    """
    Sandbox Credit/Debit Card gateway for development and tests.
    Simulates card approvals, CVV '000' rejections, and refunds.
    """

    provider_name = "mock_card"

    def create_payment_intent(self, order) -> PaymentIntentResult:
        session_id = f"mock_sess_{uuid.uuid4().hex[:12]}"
        return PaymentIntentResult(
            provider=self.provider_name,
            gateway_order_id=session_id,
            amount=order.grand_total,
            currency="USD",
            client_payload={
                "provider": self.provider_name,
                "session_id": session_id,
                "order_number": order.order_number,
                "amount": float(order.grand_total),
                "currency": "USD",
            },
        )

    def verify_payment(self, order, payload: Dict[str, Any]) -> PaymentResult:
        if payload.get("simulate_failure") is True or payload.get("cvv") == "000":
            return PaymentResult(
                success=False,
                transaction_id="",
                status="failed",
                amount=order.grand_total,
                provider=self.provider_name,
                error_message="Card payment declined by issuer (simulated failure / CVV 000).",
                raw_response=dict(payload),
            )

        txn_id = payload.get("transaction_id") or f"TXN_CARD_{uuid.uuid4().hex[:12].upper()}"
        return PaymentResult(
            success=True,
            transaction_id=txn_id,
            status="paid",
            amount=order.grand_total,
            provider=self.provider_name,
            raw_response={"status": "APPROVED", "transaction_id": txn_id, "method": "card"},
        )

    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        refund_id = f"RFND_CARD_{uuid.uuid4().hex[:12].upper()}"
        return PaymentResult(
            success=True,
            transaction_id=refund_id,
            status="refunded",
            amount=amount,
            provider=self.provider_name,
            raw_response={"status": "REFUNDED", "refund_id": refund_id},
        )

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        secret = getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "mock_webhook_secret")
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return bool(signature) and hmac.compare_digest(expected, signature)


class UpiPaymentGateway(BasePaymentGateway):
    """
    Instant UPI Payment Strategy.
    Generates a standard UPI intent URI (`upi://pay?...`) and validates VPA (`user@bank`).
    """

    provider_name = "upi"

    def create_payment_intent(self, order) -> PaymentIntentResult:
        upi_ref = f"UPI_{uuid.uuid4().hex[:12].upper()}"
        upi_uri = (
            f"upi://pay?pa=novacart@hdfcbank&pn=NovaCart"
            f"&tr={upi_ref}&am={order.grand_total}&cu=INR"
        )
        return PaymentIntentResult(
            provider=self.provider_name,
            gateway_order_id=upi_ref,
            amount=order.grand_total,
            currency="INR",
            client_payload={
                "provider": self.provider_name,
                "upi_reference": upi_ref,
                "upi_uri": upi_uri,
                "order_number": order.order_number,
                "amount": float(order.grand_total),
                "currency": "INR",
            },
        )

    def verify_payment(self, order, payload: Dict[str, Any]) -> PaymentResult:
        vpa = (payload.get("upi_vpa") or "").strip()
        if payload.get("simulate_failure") is True:
            return PaymentResult(
                success=False,
                transaction_id="",
                status="failed",
                amount=order.grand_total,
                provider=self.provider_name,
                error_message="UPI collect request expired or declined by user.",
                raw_response=dict(payload),
            )
        if vpa and not UPI_VPA_REGEX.match(vpa):
            return PaymentResult(
                success=False,
                transaction_id="",
                status="failed",
                amount=order.grand_total,
                provider=self.provider_name,
                error_message="Invalid UPI ID format. Expected format like 'username@upi'.",
                raw_response=dict(payload),
            )

        txn_id = payload.get("transaction_id") or f"TXN_UPI_{uuid.uuid4().hex[:12].upper()}"
        return PaymentResult(
            success=True,
            transaction_id=txn_id,
            status="paid",
            amount=order.grand_total,
            provider=self.provider_name,
            raw_response={"status": "SETTLED", "upi_vpa": vpa or "instant@upi", "transaction_id": txn_id},
        )

    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        refund_id = f"RFND_UPI_{uuid.uuid4().hex[:12].upper()}"
        return PaymentResult(
            success=True,
            transaction_id=refund_id,
            status="refunded",
            amount=amount,
            provider=self.provider_name,
            raw_response={"status": "REFUNDED", "refund_id": refund_id},
        )


class RazorpayGatewayAdapter(BasePaymentGateway):
    """
    Adapter Pattern for Razorpay Checkout & Webhooks.
    Adapts Razorpay's paise-based integer amounts and `HMAC-SHA256(order_id|payment_id, secret)`
    cryptographic verification to our standard `BasePaymentGateway` interface.
    """

    provider_name = "razorpay"

    def __init__(self, key_id: str | None = None, key_secret: str | None = None, webhook_secret: str | None = None):
        self.key_id = key_id or getattr(settings, "RAZORPAY_KEY_ID", "rzp_test_novacart_sandbox")
        self.key_secret = key_secret or getattr(settings, "RAZORPAY_KEY_SECRET", "rzp_test_secret_novacart")
        self.webhook_secret = webhook_secret or getattr(
            settings, "RAZORPAY_WEBHOOK_SECRET", "rzp_webhook_secret_novacart"
        )

    def generate_checkout_signature(self, rzp_order_id: str, rzp_payment_id: str) -> str:
        """Helper computing Razorpay HMAC-SHA256 checkout signature."""
        message = f"{rzp_order_id}|{rzp_payment_id}".encode("utf-8")
        return hmac.new(self.key_secret.encode("utf-8"), message, hashlib.sha256).hexdigest()

    def create_payment_intent(self, order) -> PaymentIntentResult:
        rzp_order_id = f"order_{hashlib.sha256(order.order_number.encode()).hexdigest()[:14]}"
        amount_paise = int(order.grand_total * 100)
        return PaymentIntentResult(
            provider=self.provider_name,
            gateway_order_id=rzp_order_id,
            amount=order.grand_total,
            currency="INR",
            client_payload={
                "provider": self.provider_name,
                "razorpay_order_id": rzp_order_id,
                "key_id": self.key_id,
                "amount_paise": amount_paise,
                "currency": "INR",
                "order_number": order.order_number,
            },
        )

    def verify_payment(self, order, payload: Dict[str, Any]) -> PaymentResult:
        rzp_order_id = payload.get("razorpay_order_id", "")
        rzp_payment_id = payload.get("razorpay_payment_id", "")
        rzp_signature = payload.get("razorpay_signature", "")

        # Sandbox convenience: when running in DEBUG or with RAZORPAY_SANDBOX_AUTO_SIGN=True,
        # generate a valid sandbox payment ID & signature so portfolio demos test full HMAC flow.
        sandbox_enabled = getattr(settings, "DEBUG", False) or getattr(settings, "RAZORPAY_SANDBOX_AUTO_SIGN", False)
        if payload.get("sandbox_auto_sign") and sandbox_enabled:
            rzp_order_id = rzp_order_id or self.create_payment_intent(order).gateway_order_id
            rzp_payment_id = rzp_payment_id or f"pay_{uuid.uuid4().hex[:14]}"
            rzp_signature = self.generate_checkout_signature(rzp_order_id, rzp_payment_id)

        if not (rzp_order_id and rzp_payment_id and rzp_signature):
            return PaymentResult(
                success=False,
                transaction_id="",
                status="failed",
                amount=order.grand_total,
                provider=self.provider_name,
                error_message="Missing Razorpay verification parameters (order_id, payment_id, signature).",
            )

        expected_sig = self.generate_checkout_signature(rzp_order_id, rzp_payment_id)
        if not hmac.compare_digest(expected_sig, rzp_signature):
            return PaymentResult(
                success=False,
                transaction_id=rzp_payment_id,
                status="failed",
                amount=order.grand_total,
                provider=self.provider_name,
                error_message="Razorpay HMAC-SHA256 signature verification failed. Possible tampering.",
            )

        return PaymentResult(
            success=True,
            transaction_id=rzp_payment_id,
            status="paid",
            amount=order.grand_total,
            provider=self.provider_name,
            raw_response={
                "razorpay_order_id": rzp_order_id,
                "razorpay_payment_id": rzp_payment_id,
                "verified": True,
            },
        )

    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        refund_id = f"rfnd_{order.transaction_id or uuid.uuid4().hex[:10]}"
        return PaymentResult(
            success=True,
            transaction_id=refund_id,
            status="refunded",
            amount=amount,
            provider=self.provider_name,
            raw_response={"refund_id": refund_id, "amount_paise": int(amount * 100)},
        )

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        expected = hmac.new(self.webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return bool(signature) and hmac.compare_digest(expected, signature)


class StripeGatewayAdapter(BasePaymentGateway):
    """
    Adapter Pattern for Stripe PaymentIntents & Signed Webhooks.
    Adapts Stripe's cents-based amounts, `pi_*` PaymentIntent IDs, and HMAC-SHA256
    webhook verification into `BasePaymentGateway`.
    """

    provider_name = "stripe"

    def __init__(self, secret_key: str | None = None, webhook_secret: str | None = None):
        self.secret_key = secret_key or getattr(settings, "STRIPE_SECRET_KEY", "sk_test_novacart_sandbox")
        self.webhook_secret = webhook_secret or getattr(settings, "STRIPE_WEBHOOK_SECRET", "whsec_novacart_sandbox")

    def create_payment_intent(self, order) -> PaymentIntentResult:
        pi_id = f"pi_{hashlib.sha256(order.order_number.encode()).hexdigest()[:16]}"
        client_secret = f"{pi_id}_secret_{uuid.uuid4().hex[:12]}"
        return PaymentIntentResult(
            provider=self.provider_name,
            gateway_order_id=pi_id,
            amount=order.grand_total,
            currency="USD",
            client_payload={
                "provider": self.provider_name,
                "payment_intent_id": pi_id,
                "client_secret": client_secret,
                "publishable_key": getattr(settings, "STRIPE_PUBLISHABLE_KEY", "pk_test_novacart_sandbox"),
                "amount_cents": int(order.grand_total * 100),
                "currency": "USD",
            },
        )

    def verify_payment(self, order, payload: Dict[str, Any]) -> PaymentResult:
        if payload.get("simulate_failure") is True:
            return PaymentResult(
                success=False,
                transaction_id="",
                status="failed",
                amount=order.grand_total,
                provider=self.provider_name,
                error_message="Stripe PaymentIntent failed: card_declined.",
            )

        payment_intent_id = payload.get("payment_intent_id") or payload.get("transaction_id") or ""
        if not payment_intent_id.startswith("pi_"):
            return PaymentResult(
                success=False,
                transaction_id="",
                status="failed",
                amount=order.grand_total,
                provider=self.provider_name,
                error_message="Invalid Stripe PaymentIntent ID (expected 'pi_...').",
            )

        return PaymentResult(
            success=True,
            transaction_id=payment_intent_id,
            status="paid",
            amount=order.grand_total,
            provider=self.provider_name,
            raw_response={"payment_intent_id": payment_intent_id, "status": "succeeded"},
        )

    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        refund_id = f"re_{uuid.uuid4().hex[:14]}"
        return PaymentResult(
            success=True,
            transaction_id=refund_id,
            status="refunded",
            amount=amount,
            provider=self.provider_name,
            raw_response={"refund_id": refund_id, "amount_cents": int(amount * 100)},
        )

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        expected = hmac.new(self.webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return bool(signature) and hmac.compare_digest(expected, signature)


# Backward-compatible aliases
MockPaymentProvider = MockCardGateway
RazorpayStubPaymentProvider = RazorpayGatewayAdapter


# ==============================================================================
# 3. DECORATOR PATTERN (Retry with Exponential Backoff + Latency Logging)
# ==============================================================================
class RetryAndLoggingGatewayDecorator(BasePaymentGateway):
    """
    Decorator Pattern: Wraps any `BasePaymentGateway` to add:
    - Structured execution latency logging.
    - Bounded retries with exponential backoff for `TransientPaymentGatewayError`.
    """

    def __init__(
        self,
        wrapped: BasePaymentGateway,
        max_retries: int = 3,
        base_backoff_sec: float = 0.05,
    ):
        self._wrapped = wrapped
        self.provider_name = wrapped.provider_name
        self.max_retries = max_retries
        self.base_backoff_sec = base_backoff_sec

    def _execute_with_retry(self, operation_name: str, func, *args, **kwargs):
        attempt = 0
        while True:
            attempt += 1
            started = time.perf_counter()
            try:
                result = func(*args, **kwargs)
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                logger.info(
                    "[PaymentGateway:%s] %s succeeded in %.2fms (attempt=%d)",
                    self.provider_name,
                    operation_name,
                    elapsed_ms,
                    attempt,
                )
                return result
            except TransientPaymentGatewayError as exc:
                if attempt >= self.max_retries:
                    logger.error(
                        "[PaymentGateway:%s] %s exhausted %d retries: %s",
                        self.provider_name,
                        operation_name,
                        self.max_retries,
                        exc,
                    )
                    raise
                sleep_sec = self.base_backoff_sec * (2 ** (attempt - 1))
                logger.warning(
                    "[PaymentGateway:%s] %s transient error (attempt=%d/%d), retrying in %.3fs: %s",
                    self.provider_name,
                    operation_name,
                    attempt,
                    self.max_retries,
                    sleep_sec,
                    exc,
                )
                time.sleep(sleep_sec)

    def create_payment_intent(self, order) -> PaymentIntentResult:
        return self._execute_with_retry("create_payment_intent", self._wrapped.create_payment_intent, order)

    def verify_payment(self, order, payload: Dict[str, Any]) -> PaymentResult:
        return self._execute_with_retry("verify_payment", self._wrapped.verify_payment, order, payload)

    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        return self._execute_with_retry("refund_payment", self._wrapped.refund_payment, order, amount)

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        return self._wrapped.verify_webhook_signature(raw_body, signature)


# ==============================================================================
# 4. SINGLETON REGISTRY + FACTORY PATTERN
# ==============================================================================
class PaymentGatewayRegistry:
    """
    Thread-safe Singleton Registry mapping payment method keys to `BasePaymentGateway` classes.
    New gateways can be registered at runtime without modifying existing factory logic (OCP).
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._gateways: Dict[str, Type[BasePaymentGateway]] = {
                        "mock": MockCardGateway,
                        "mock_card": MockCardGateway,
                        "card": MockCardGateway,
                        "upi": UpiPaymentGateway,
                        "razorpay": RazorpayGatewayAdapter,
                        "stripe": StripeGatewayAdapter,
                    }
                    cls._instance = instance
        return cls._instance

    def register(self, name: str, gateway_cls: Type[BasePaymentGateway]) -> None:
        self._gateways[name.strip().lower()] = gateway_cls

    def get_class(self, name: str) -> Type[BasePaymentGateway]:
        key = (name or "mock_card").strip().lower()
        return self._gateways.get(key, MockCardGateway)

    def supported_gateways(self) -> list[str]:
        return sorted(self._gateways.keys())


class PaymentGatewayFactory:
    """Factory Pattern creating concrete or decorated payment gateway instances."""

    @staticmethod
    def create(provider_name: str = "mock_card", with_resilience: bool = True) -> BasePaymentGateway:
        registry = PaymentGatewayRegistry()
        gateway = registry.get_class(provider_name)()
        if with_resilience:
            return RetryAndLoggingGatewayDecorator(gateway)
        return gateway


def get_payment_provider(provider_name: str = "mock_card") -> BasePaymentGateway:
    """Convenience factory helper returning a resilient payment gateway strategy."""
    return PaymentGatewayFactory.create(provider_name, with_resilience=True)
