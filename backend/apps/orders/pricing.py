"""
Checkout Pricing & Discount Engine (LLD — Strategy Pattern, Composition & Dependency Injection).

Separates financial calculations (discounts, shipping, sales tax) from Order persistence
so new promotional campaigns or tax rules can be added without modifying checkout services
(Single Responsibility & Open/Closed Principles).
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional


@dataclass(frozen=True)
class PriceBreakdown:
    """Immutable server-authoritative order totals calculated at checkout."""
    subtotal: Decimal
    discount_amount: Decimal
    shipping_fee: Decimal
    tax_amount: Decimal
    grand_total: Decimal
    coupon_code: str = ""


class BaseDiscountStrategy(ABC):
    """Strategy interface for order discount calculation."""

    @abstractmethod
    def calculate_discount(self, subtotal: Decimal) -> Decimal:
        """Returns a non-negative discount amount <= subtotal."""


class NoDiscountStrategy(BaseDiscountStrategy):
    """Default strategy when no coupon is applied."""

    def calculate_discount(self, subtotal: Decimal) -> Decimal:
        return Decimal("0.00")


class PercentageDiscountStrategy(BaseDiscountStrategy):
    """Percentage discount capped at `max_discount` (e.g., 10% off up to $50)."""

    def __init__(self, percentage: Decimal, max_discount: Decimal):
        self.percentage = percentage
        self.max_discount = max_discount

    def calculate_discount(self, subtotal: Decimal) -> Decimal:
        raw = (subtotal * self.percentage / Decimal("100")).quantize(Decimal("0.01"))
        return min(raw, self.max_discount, subtotal)


class FlatDiscountStrategy(BaseDiscountStrategy):
    """Flat dollar discount when subtotal meets `min_subtotal` threshold."""

    def __init__(self, amount: Decimal, min_subtotal: Decimal = Decimal("0.00")):
        self.amount = amount
        self.min_subtotal = min_subtotal

    def calculate_discount(self, subtotal: Decimal) -> Decimal:
        if subtotal < self.min_subtotal:
            return Decimal("0.00")
        return min(self.amount, subtotal)


class DiscountStrategyFactory:
    """Factory resolving a coupon code into its corresponding `BaseDiscountStrategy`."""

    COUPON_STRATEGIES = {
        "WELCOME10": lambda: PercentageDiscountStrategy(percentage=Decimal("10"), max_discount=Decimal("50.00")),
        "SAVE20": lambda: FlatDiscountStrategy(amount=Decimal("20.00"), min_subtotal=Decimal("100.00")),
    }

    @classmethod
    def from_coupon(cls, coupon_code: Optional[str]) -> tuple[BaseDiscountStrategy, str]:
        normalized = (coupon_code or "").strip().upper()
        if not normalized:
            return NoDiscountStrategy(), ""
        builder = cls.COUPON_STRATEGIES.get(normalized)
        if not builder:
            raise ValueError(f"Invalid or expired coupon code: '{normalized}'.")
        return builder(), normalized


class OrderPricingCalculator:
    """
    Composable pricing engine injecting a `BaseDiscountStrategy`.
    Rules:
    - Free shipping when discounted subtotal >= $150.00, else $15.00 flat shipping.
    - 8% sales tax applied on discounted subtotal.
    """

    FREE_SHIPPING_THRESHOLD = Decimal("150.00")
    STANDARD_SHIPPING_FEE = Decimal("15.00")
    TAX_RATE = Decimal("0.08")

    def __init__(self, discount_strategy: Optional[BaseDiscountStrategy] = None, coupon_code: str = ""):
        self.discount_strategy = discount_strategy or NoDiscountStrategy()
        self.coupon_code = coupon_code

    def calculate(self, subtotal: Decimal) -> PriceBreakdown:
        discount = self.discount_strategy.calculate_discount(subtotal).quantize(Decimal("0.01"))
        taxable_subtotal = max(Decimal("0.00"), subtotal - discount).quantize(Decimal("0.01"))
        shipping_fee = (
            Decimal("0.00")
            if taxable_subtotal >= self.FREE_SHIPPING_THRESHOLD or taxable_subtotal == Decimal("0.00")
            else self.STANDARD_SHIPPING_FEE
        )
        tax_amount = (taxable_subtotal * self.TAX_RATE).quantize(Decimal("0.01"))
        grand_total = (taxable_subtotal + shipping_fee + tax_amount).quantize(Decimal("0.01"))

        return PriceBreakdown(
            subtotal=subtotal.quantize(Decimal("0.01")),
            discount_amount=discount,
            shipping_fee=shipping_fee,
            tax_amount=tax_amount,
            grand_total=grand_total,
            coupon_code=self.coupon_code,
        )
