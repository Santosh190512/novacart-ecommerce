"""Server-side order pricing & coupon discounts (Strategy + Factory pattern)."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal

TWO_PLACES = Decimal("0.01")


@dataclass(frozen=True)
class PriceBreakdown:
    """Final order amounts calculated on the server."""
    subtotal: Decimal
    discount_amount: Decimal
    shipping_fee: Decimal
    tax_amount: Decimal
    grand_total: Decimal
    coupon_code: str = ""


class BaseDiscountStrategy(ABC):
    """Common interface for coupon discount rules."""

    @abstractmethod
    def calculate_discount(self, subtotal: Decimal) -> Decimal:
        """Return a non-negative discount <= subtotal."""


class NoDiscountStrategy(BaseDiscountStrategy):
    def calculate_discount(self, subtotal: Decimal) -> Decimal:
        return Decimal("0.00")


class PercentageDiscountStrategy(BaseDiscountStrategy):
    """Percent discount with a max cap (e.g. 10% off up to $50)."""

    def __init__(self, percentage: Decimal, max_discount: Decimal):
        self.percentage = percentage
        self.max_discount = max_discount

    def calculate_discount(self, subtotal: Decimal) -> Decimal:
        raw = (subtotal * self.percentage / Decimal("100")).quantize(TWO_PLACES)
        return min(raw, self.max_discount, subtotal)


class FlatDiscountStrategy(BaseDiscountStrategy):
    """Flat dollar discount when subtotal meets min_subtotal."""

    def __init__(self, amount: Decimal, min_subtotal: Decimal = Decimal("0.00")):
        self.amount = amount
        self.min_subtotal = min_subtotal

    def calculate_discount(self, subtotal: Decimal) -> Decimal:
        return Decimal("0.00") if subtotal < self.min_subtotal else min(self.amount, subtotal)


class DiscountStrategyFactory:
    """Maps a coupon code string to its discount strategy."""

    COUPON_STRATEGIES = {
        "WELCOME10": lambda: PercentageDiscountStrategy(Decimal("10"), Decimal("50.00")),
        "SAVE20": lambda: FlatDiscountStrategy(Decimal("20.00"), min_subtotal=Decimal("100.00")),
    }

    @classmethod
    def from_coupon(cls, coupon_code: str | None) -> tuple[BaseDiscountStrategy, str]:
        code = (coupon_code or "").strip().upper()
        if not code:
            return NoDiscountStrategy(), ""
        builder = cls.COUPON_STRATEGIES.get(code)
        if not builder:
            raise ValueError(f"Invalid or expired coupon code: '{code}'.")
        return builder(), code


class OrderPricingCalculator:
    """Calculates discount, shipping ($0 over $150 else $15), and 8% tax."""

    FREE_SHIPPING_THRESHOLD = Decimal("150.00")
    STANDARD_SHIPPING_FEE = Decimal("15.00")
    TAX_RATE = Decimal("0.08")

    def __init__(self, discount_strategy: BaseDiscountStrategy | None = None, coupon_code: str = ""):
        self.discount_strategy = discount_strategy or NoDiscountStrategy()
        self.coupon_code = coupon_code

    def calculate(self, subtotal: Decimal) -> PriceBreakdown:
        discount = self.discount_strategy.calculate_discount(subtotal).quantize(TWO_PLACES)
        taxable = max(Decimal("0.00"), subtotal - discount).quantize(TWO_PLACES)
        free_shipping = taxable >= self.FREE_SHIPPING_THRESHOLD or taxable == Decimal("0.00")
        shipping = Decimal("0.00") if free_shipping else self.STANDARD_SHIPPING_FEE
        tax = (taxable * self.TAX_RATE).quantize(TWO_PLACES)
        total = (taxable + shipping + tax).quantize(TWO_PLACES)

        return PriceBreakdown(
            subtotal=subtotal.quantize(TWO_PLACES),
            discount_amount=discount,
            shipping_fee=shipping,
            tax_amount=tax,
            grand_total=total,
            coupon_code=self.coupon_code,
        )
