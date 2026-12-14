from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import F, Q

from common.models import TimeStampedModel


class Cart(TimeStampedModel):
    """
    Persistent shopping cart model supporting both authenticated users
    and anonymous guest sessions.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="carts",
        help_text="Associated user account (null for guest carts).",
    )
    session_key = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        db_index=True,
        help_text="Guest session identifier (for unauthenticated carts).",
    )
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Inactive carts are archived or converted to completed orders.",
    )

    class Meta:
        db_table = "cart_carts"
        verbose_name = "Cart"
        verbose_name_plural = "Carts"
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(user__isnull=False, is_active=True),
                name="unique_active_user_cart",
            ),
            models.UniqueConstraint(
                fields=["session_key"],
                condition=Q(session_key__isnull=False, is_active=True),
                name="unique_active_session_cart",
            ),
            models.CheckConstraint(
                condition=Q(user__isnull=False) | Q(session_key__isnull=False),
                name="chk_cart_has_user_or_session",
            ),
        ]

    def __str__(self):
        owner = self.user.email if self.user else f"Guest ({self.session_key})"
        return f"Cart #{self.id} for {owner}"

    @property
    def total_items(self) -> int:
        return sum(item.quantity for item in self.items.all())

    @property
    def subtotal(self) -> Decimal:
        return sum((item.line_total for item in self.items.all()), Decimal("0.00"))

    @property
    def shipping_fee(self) -> Decimal:
        # Free shipping for subtotal > $150.00, otherwise $15.00 flat fee (or $0 if empty)
        sub = self.subtotal
        if sub == Decimal("0.00"):
            return Decimal("0.00")
        return Decimal("0.00") if sub >= Decimal("150.00") else Decimal("15.00")

    @property
    def estimated_tax(self) -> Decimal:
        # 8% estimated standard sales tax
        return (self.subtotal * Decimal("0.08")).quantize(Decimal("0.01"))

    @property
    def grand_total(self) -> Decimal:
        return (self.subtotal + self.shipping_fee + self.estimated_tax).quantize(Decimal("0.01"))


class CartItem(TimeStampedModel):
    """
    Individual product line item contained inside a shopping cart.
    Price is evaluated dynamically from Product.effective_price to prevent price tampering.
    """
    cart = models.ForeignKey(
        Cart,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="cart_items",
    )
    quantity = models.PositiveIntegerField(
        default=1,
        help_text="Number of units added to cart.",
    )

    class Meta:
        db_table = "cart_items"
        verbose_name = "Cart Item"
        verbose_name_plural = "Cart Items"
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["cart", "product"],
                name="unique_product_per_cart",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="chk_cart_item_quantity_positive",
            ),
        ]

    def __str__(self):
        return f"{self.quantity}x {self.product.name} (Cart #{self.cart_id})"

    @property
    def unit_price(self) -> Decimal:
        return self.product.effective_price

    @property
    def line_total(self) -> Decimal:
        return (self.unit_price * self.quantity).quantize(Decimal("0.01"))
