"""Cart business logic: stock validation, updates, and guest-to-user merge."""
import uuid

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.catalog.models import Product
from .models import Cart, CartItem


def get_or_create_cart(user=None, session_key: str | None = None) -> Cart:
    if user and user.is_authenticated:
        cart, _ = Cart.objects.get_or_create(user=user, is_active=True)
        return cart
    cart, _ = Cart.objects.get_or_create(session_key=session_key or str(uuid.uuid4()), is_active=True)
    return cart


def add_item_to_cart(cart: Cart, product: Product, quantity: int = 1) -> CartItem:
    """Add a product to cart or increment quantity without exceeding stock."""
    if quantity <= 0:
        raise ValidationError("Quantity must be greater than zero.")
    if product.stock_quantity <= 0:
        raise ValidationError(f"'{product.name}' is currently out of stock.")

    with transaction.atomic():
        item = CartItem.objects.select_for_update().filter(cart=cart, product=product).first()
        if item:
            new_qty = item.quantity + quantity
            if new_qty > product.stock_quantity:
                raise ValidationError(
                    f"Cannot add {quantity} more unit(s). Stock limit reached ({product.stock_quantity} available)."
                )
            item.quantity = new_qty
            item.save(update_fields=["quantity", "updated_at"])
            return item

        if quantity > product.stock_quantity:
            raise ValidationError(
                f"Requested quantity ({quantity}) exceeds available stock ({product.stock_quantity})."
            )
        return CartItem.objects.create(cart=cart, product=product, quantity=quantity)


def update_cart_item_quantity(cart_item: CartItem, quantity: int) -> CartItem | None:
    """Update item quantity (deletes the item when quantity <= 0)."""
    if quantity <= 0:
        cart_item.delete()
        return None
    if quantity > cart_item.product.stock_quantity:
        raise ValidationError(
            f"Requested quantity ({quantity}) exceeds available stock ({cart_item.product.stock_quantity})."
        )
    cart_item.quantity = quantity
    cart_item.save(update_fields=["quantity", "updated_at"])
    return cart_item


def merge_guest_cart_into_user_cart(session_key: str, user) -> Cart:
    """Move items from a guest cart into the authenticated user's cart."""
    if not session_key or not user or not user.is_authenticated:
        return get_or_create_cart(user=user)

    guest_cart = Cart.objects.filter(session_key=session_key, is_active=True).first()
    if not guest_cart or not guest_cart.items.exists():
        return get_or_create_cart(user=user)

    with transaction.atomic():
        user_cart = get_or_create_cart(user=user)
        for guest_item in guest_cart.items.select_related("product"):
            max_stock = guest_item.product.stock_quantity
            user_item = CartItem.objects.filter(cart=user_cart, product=guest_item.product).first()
            if user_item:
                user_item.quantity = max(1, min(user_item.quantity + guest_item.quantity, max_stock))
                user_item.save(update_fields=["quantity", "updated_at"])
            elif max_stock > 0:
                CartItem.objects.create(
                    cart=user_cart,
                    product=guest_item.product,
                    quantity=min(guest_item.quantity, max_stock),
                )

        guest_cart.is_active = False
        guest_cart.save(update_fields=["is_active", "updated_at"])
        return user_cart
