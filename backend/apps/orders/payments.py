"""Payment gateways (Strategy, Adapter, Decorator, Singleton & Factory patterns)."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal
import hashlib
import hmac
import logging
import re
import threading
import time
import uuid

from django.conf import settings

logger = logging.getLogger(__name__)
UPI_VPA_REGEX = re.compile(r"^[a-zA-Z0-9._-]{2,64}@[a-zA-Z]{2,32}$")


class TransientPaymentGatewayError(Exception):
    """Raised on temporary gateway timeouts or 5xx errors."""


@dataclass
class PaymentIntentResult:
    """Payment session returned in step 1 of checkout."""
    provider: str
    gateway_order_id: str
    amount: Decimal
    currency: str
    client_payload: dict = field(default_factory=dict)


@dataclass
class PaymentResult:
    """Result returned when verifying or refunding a payment."""
    success: bool
    transaction_id: str
    status: str
    amount: Decimal
    provider: str = ""
    error_message: str = ""
    raw_response: dict = field(default_factory=dict)


def _hmac_hex(secret: str, payload: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def _verify_hmac(secret: str, raw_body: bytes, signature: str) -> bool:
    return bool(signature) and hmac.compare_digest(_hmac_hex(secret, raw_body), signature)


def _failed(provider: str, amount: Decimal, message: str, txn_id: str = "", raw: dict | None = None) -> PaymentResult:
    return PaymentResult(
        success=False,
        transaction_id=txn_id,
        status="failed",
        amount=amount,
        provider=provider,
        error_message=message,
        raw_response=raw or {},
    )


def _succeeded(provider: str, amount: Decimal, txn_id: str, status: str = "paid", raw: dict | None = None) -> PaymentResult:
    return PaymentResult(
        success=True,
        transaction_id=txn_id,
        status=status,
        amount=amount,
        provider=provider,
        raw_response=raw or {},
    )


class BasePaymentGateway(ABC):
    """Common interface for all payment gateways (Strategy pattern)."""
    provider_name = "base"

    @abstractmethod
    def create_payment_intent(self, order) -> PaymentIntentResult:
        """Start a payment session before customer confirmation."""

    @abstractmethod
    def verify_payment(self, order, payload: dict) -> PaymentResult:
        """Verify payment details or gateway signature."""

    @abstractmethod
    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        """Refund a paid order."""

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        return False


BasePaymentProvider = BasePaymentGateway


class MockCardGateway(BasePaymentGateway):
    """Sandbox card gateway (CVV '000' or simulate_failure=True declines)."""
    provider_name = "mock_card"

    def create_payment_intent(self, order) -> PaymentIntentResult:
        session_id = f"mock_sess_{uuid.uuid4().hex[:12]}"
        payload = {
            "provider": self.provider_name,
            "session_id": session_id,
            "order_number": order.order_number,
            "amount": float(order.grand_total),
            "currency": "USD",
        }
        return PaymentIntentResult(self.provider_name, session_id, order.grand_total, "USD", payload)

    def verify_payment(self, order, payload: dict) -> PaymentResult:
        if payload.get("simulate_failure") is True or payload.get("cvv") == "000":
            return _failed(
                self.provider_name,
                order.grand_total,
                "Card payment declined by issuer (simulated failure / CVV 000).",
                raw=dict(payload),
            )
        txn_id = payload.get("transaction_id") or f"TXN_CARD_{uuid.uuid4().hex[:12].upper()}"
        return _succeeded(
            self.provider_name,
            order.grand_total,
            txn_id,
            raw={"status": "APPROVED", "transaction_id": txn_id, "method": "card"},
        )

    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        refund_id = f"RFND_CARD_{uuid.uuid4().hex[:12].upper()}"
        return _succeeded(
            self.provider_name, amount, refund_id, status="refunded", raw={"status": "REFUNDED", "refund_id": refund_id}
        )

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        secret = getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "mock_webhook_secret")
        return _verify_hmac(secret, raw_body, signature)


class UpiPaymentGateway(BasePaymentGateway):
    """UPI payment gateway generating `upi://pay` URIs and validating VPA IDs."""
    provider_name = "upi"

    def create_payment_intent(self, order) -> PaymentIntentResult:
        upi_ref = f"UPI_{uuid.uuid4().hex[:12].upper()}"
        upi_uri = f"upi://pay?pa=novacart@hdfcbank&pn=NovaCart&tr={upi_ref}&am={order.grand_total}&cu=INR"
        payload = {
            "provider": self.provider_name,
            "upi_reference": upi_ref,
            "upi_uri": upi_uri,
            "order_number": order.order_number,
            "amount": float(order.grand_total),
            "currency": "INR",
        }
        return PaymentIntentResult(self.provider_name, upi_ref, order.grand_total, "INR", payload)

    def verify_payment(self, order, payload: dict) -> PaymentResult:
        vpa = (payload.get("upi_vpa") or "").strip()
        if payload.get("simulate_failure") is True:
            return _failed(
                self.provider_name,
                order.grand_total,
                "UPI collect request expired or declined by user.",
                raw=dict(payload),
            )
        if vpa and not UPI_VPA_REGEX.match(vpa):
            return _failed(
                self.provider_name,
                order.grand_total,
                "Invalid UPI ID format. Expected format like 'username@upi'.",
                raw=dict(payload),
            )
        txn_id = payload.get("transaction_id") or f"TXN_UPI_{uuid.uuid4().hex[:12].upper()}"
        return _succeeded(
            self.provider_name,
            order.grand_total,
            txn_id,
            raw={"status": "SETTLED", "upi_vpa": vpa or "instant@upi", "transaction_id": txn_id},
        )

    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        refund_id = f"RFND_UPI_{uuid.uuid4().hex[:12].upper()}"
        return _succeeded(
            self.provider_name, amount, refund_id, status="refunded", raw={"status": "REFUNDED", "refund_id": refund_id}
        )


class RazorpayGatewayAdapter(BasePaymentGateway):
    """Adapter for Razorpay paise amounts and HMAC-SHA256 signature verification."""
    provider_name = "razorpay"

    def __init__(self, key_id: str | None = None, key_secret: str | None = None, webhook_secret: str | None = None):
        self.key_id = key_id or getattr(settings, "RAZORPAY_KEY_ID", "rzp_test_novacart_sandbox")
        self.key_secret = key_secret or getattr(settings, "RAZORPAY_KEY_SECRET", "rzp_test_secret_novacart")
        self.webhook_secret = webhook_secret or getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "rzp_webhook_secret_novacart")

    def generate_checkout_signature(self, rzp_order_id: str, rzp_payment_id: str) -> str:
        return _hmac_hex(self.key_secret, f"{rzp_order_id}|{rzp_payment_id}".encode("utf-8"))

    def create_payment_intent(self, order) -> PaymentIntentResult:
        rzp_order_id = f"order_{hashlib.sha256(order.order_number.encode()).hexdigest()[:14]}"
        payload = {
            "provider": self.provider_name,
            "razorpay_order_id": rzp_order_id,
            "key_id": self.key_id,
            "amount_paise": int(order.grand_total * 100),
            "currency": "INR",
            "order_number": order.order_number,
        }
        return PaymentIntentResult(self.provider_name, rzp_order_id, order.grand_total, "INR", payload)

    def verify_payment(self, order, payload: dict) -> PaymentResult:
        rzp_order_id = payload.get("razorpay_order_id", "")
        rzp_payment_id = payload.get("razorpay_payment_id", "")
        rzp_signature = payload.get("razorpay_signature", "")

        sandbox_ok = getattr(settings, "DEBUG", False) or getattr(settings, "RAZORPAY_SANDBOX_AUTO_SIGN", False)
        if payload.get("sandbox_auto_sign") and sandbox_ok:
            rzp_order_id = rzp_order_id or self.create_payment_intent(order).gateway_order_id
            rzp_payment_id = rzp_payment_id or f"pay_{uuid.uuid4().hex[:14]}"
            rzp_signature = self.generate_checkout_signature(rzp_order_id, rzp_payment_id)

        if not (rzp_order_id and rzp_payment_id and rzp_signature):
            return _failed(
                self.provider_name,
                order.grand_total,
                "Missing Razorpay verification parameters (order_id, payment_id, signature).",
            )

        expected_sig = self.generate_checkout_signature(rzp_order_id, rzp_payment_id)
        if not hmac.compare_digest(expected_sig, rzp_signature):
            return _failed(
                self.provider_name,
                order.grand_total,
                "Razorpay HMAC-SHA256 signature verification failed. Possible tampering.",
                txn_id=rzp_payment_id,
            )

        return _succeeded(
            self.provider_name,
            order.grand_total,
            rzp_payment_id,
            raw={"razorpay_order_id": rzp_order_id, "razorpay_payment_id": rzp_payment_id, "verified": True},
        )

    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        refund_id = f"rfnd_{order.transaction_id or uuid.uuid4().hex[:10]}"
        return _succeeded(
            self.provider_name,
            amount,
            refund_id,
            status="refunded",
            raw={"refund_id": refund_id, "amount_paise": int(amount * 100)},
        )

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        return _verify_hmac(self.webhook_secret, raw_body, signature)


class StripeGatewayAdapter(BasePaymentGateway):
    """Adapter for Stripe cents amounts, PaymentIntents, and signed webhooks."""
    provider_name = "stripe"

    def __init__(self, secret_key: str | None = None, webhook_secret: str | None = None):
        self.secret_key = secret_key or getattr(settings, "STRIPE_SECRET_KEY", "sk_test_novacart_sandbox")
        self.webhook_secret = webhook_secret or getattr(settings, "STRIPE_WEBHOOK_SECRET", "whsec_novacart_sandbox")

    def create_payment_intent(self, order) -> PaymentIntentResult:
        pi_id = f"pi_{hashlib.sha256(order.order_number.encode()).hexdigest()[:16]}"
        payload = {
            "provider": self.provider_name,
            "payment_intent_id": pi_id,
            "client_secret": f"{pi_id}_secret_{uuid.uuid4().hex[:12]}",
            "publishable_key": getattr(settings, "STRIPE_PUBLISHABLE_KEY", "pk_test_novacart_sandbox"),
            "amount_cents": int(order.grand_total * 100),
            "currency": "USD",
        }
        return PaymentIntentResult(self.provider_name, pi_id, order.grand_total, "USD", payload)

    def verify_payment(self, order, payload: dict) -> PaymentResult:
        if payload.get("simulate_failure") is True:
            return _failed(self.provider_name, order.grand_total, "Stripe PaymentIntent failed: card_declined.")

        pi_id = payload.get("payment_intent_id") or payload.get("transaction_id") or ""
        if not pi_id.startswith("pi_"):
            return _failed(self.provider_name, order.grand_total, "Invalid Stripe PaymentIntent ID (expected 'pi_...').")

        return _succeeded(
            self.provider_name, order.grand_total, pi_id, raw={"payment_intent_id": pi_id, "status": "succeeded"}
        )

    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        refund_id = f"re_{uuid.uuid4().hex[:14]}"
        return _succeeded(
            self.provider_name,
            amount,
            refund_id,
            status="refunded",
            raw={"refund_id": refund_id, "amount_cents": int(amount * 100)},
        )

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        return _verify_hmac(self.webhook_secret, raw_body, signature)


MockPaymentProvider = MockCardGateway
RazorpayStubPaymentProvider = RazorpayGatewayAdapter


class RetryAndLoggingGatewayDecorator(BasePaymentGateway):
    """Decorator adding latency logging and exponential-backoff retries."""

    def __init__(self, wrapped: BasePaymentGateway, max_retries: int = 3, base_backoff_sec: float = 0.05):
        self._wrapped = wrapped
        self.provider_name = wrapped.provider_name
        self.max_retries = max_retries
        self.base_backoff_sec = base_backoff_sec

    def _run(self, action: str, fn, *args, **kwargs):
        for attempt in range(1, self.max_retries + 1):
            start = time.perf_counter()
            try:
                result = fn(*args, **kwargs)
                ms = (time.perf_counter() - start) * 1000.0
                logger.info("[%s] %s ok in %.1fms (try %d)", self.provider_name, action, ms, attempt)
                return result
            except TransientPaymentGatewayError as exc:
                if attempt >= self.max_retries:
                    logger.error("[%s] %s failed after %d tries: %s", self.provider_name, action, attempt, exc)
                    raise
                delay = self.base_backoff_sec * (2 ** (attempt - 1))
                logger.warning("[%s] %s retry %d/%d in %.2fs", self.provider_name, action, attempt, self.max_retries, delay)
                time.sleep(delay)

    def create_payment_intent(self, order) -> PaymentIntentResult:
        return self._run("create_payment_intent", self._wrapped.create_payment_intent, order)

    def verify_payment(self, order, payload: dict) -> PaymentResult:
        return self._run("verify_payment", self._wrapped.verify_payment, order, payload)

    def refund_payment(self, order, amount: Decimal) -> PaymentResult:
        return self._run("refund_payment", self._wrapped.refund_payment, order, amount)

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        return self._wrapped.verify_webhook_signature(raw_body, signature)


class PaymentGatewayRegistry:
    """Thread-safe Singleton registry of payment gateway classes."""
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    obj = super().__new__(cls)
                    obj._gateways = {
                        "mock": MockCardGateway,
                        "mock_card": MockCardGateway,
                        "card": MockCardGateway,
                        "upi": UpiPaymentGateway,
                        "razorpay": RazorpayGatewayAdapter,
                        "stripe": StripeGatewayAdapter,
                    }
                    cls._instance = obj
        return cls._instance

    def register(self, name: str, gateway_cls: type[BasePaymentGateway]) -> None:
        self._gateways[name.strip().lower()] = gateway_cls

    def get_class(self, name: str) -> type[BasePaymentGateway]:
        return self._gateways.get((name or "mock_card").strip().lower(), MockCardGateway)

    def supported_gateways(self) -> list[str]:
        return sorted(self._gateways.keys())


class PaymentGatewayFactory:
    """Factory that builds a gateway (optionally wrapped with retry/logging)."""

    @staticmethod
    def create(provider_name: str = "mock_card", with_resilience: bool = True) -> BasePaymentGateway:
        gateway = PaymentGatewayRegistry().get_class(provider_name)()
        return RetryAndLoggingGatewayDecorator(gateway) if with_resilience else gateway


def get_payment_provider(provider_name: str = "mock_card") -> BasePaymentGateway:
    return PaymentGatewayFactory.create(provider_name, with_resilience=True)
