import uuid
from django.db import transaction
from django.core.exceptions import ValidationError
from apps.catalog.models import Product
from .models import Cart, CartItem


def get_or_create_cart(user=None, session_key=None) -> Cart:
    """
    Retrieves or creates the active cart for either an authenticated user
    or an anonymous session identifier.
    """
    if user and user.is_authenticated:
        cart, _ = Cart.objects.get_or_create(user=user, is_active=True)
        return cart

    if not session_key:
        session_key = str(uuid.uuid4())

    cart, _ = Cart.objects.get_or_create(session_key=session_key, is_active=True)
    return cart


def add_item_to_cart(cart: Cart, product: Product, quantity: int = 1) -> CartItem:
    """
    Adds a product to the cart with inventory bounds checking.
    If the product already exists in the cart, increases its quantity up to available stock.
    """
    if quantity <= 0:
        raise ValidationError("Quantity must be greater than zero.")

    if product.stock_quantity <= 0:
        raise ValidationError(f"'{product.name}' is currently out of stock.")

    with transaction.atomic():
        # Select cart item with lock if it exists
        cart_item = CartItem.objects.select_for_update().filter(cart=cart, product=product).first()
        
        if cart_item:
            desired_qty = cart_item.quantity + quantity
            if desired_qty > product.stock_quantity:
                raise ValidationError(
                    f"Cannot add {quantity} more unit(s). Stock limit reached ({product.stock_quantity} available)."
                )
            cart_item.quantity = desired_qty
            cart_item.save(update_fields=["quantity", "updated_at"])
            return cart_item

        if quantity > product.stock_quantity:
            raise ValidationError(
                f"Requested quantity ({quantity}) exceeds available stock ({product.stock_quantity})."
            )

        return CartItem.objects.create(cart=cart, product=product, quantity=quantity)


def update_cart_item_quantity(cart_item: CartItem, quantity: int) -> CartItem:
    """
    Updates the quantity for an existing CartItem. If quantity <= 0, deletes the item.
    """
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
    """
    Transfers items from an unauthenticated guest session cart into the authenticated
    user's permanent cart upon login or registration.
    """
    if not session_key or not user or not user.is_authenticated:
        return get_or_create_cart(user=user)

    guest_cart = Cart.objects.filter(session_key=session_key, is_active=True).first()
    if not guest_cart or not guest_cart.items.exists():
        return get_or_create_cart(user=user)

    with transaction.atomic():
        user_cart = get_or_create_cart(user=user)

        for guest_item in guest_cart.items.select_related("product"):
            user_item = CartItem.objects.filter(cart=user_cart, product=guest_item.product).first()
            max_stock = guest_item.product.stock_quantity

            if user_item:
                combined_qty = min(user_item.quantity + guest_item.quantity, max_stock)
                user_item.quantity = max(1, combined_qty)
                user_item.save(update_fields=["quantity", "updated_at"])
            else:
                initial_qty = min(guest_item.quantity, max_stock)
                if initial_qty > 0:
                    CartItem.objects.create(
                        cart=user_cart,
                        product=guest_item.product,
                        quantity=initial_qty,
                    )

        # Deactivate guest cart after merging
        guest_cart.is_active = False
        guest_cart.save(update_fields=["is_active", "updated_at"])

        return user_cart
