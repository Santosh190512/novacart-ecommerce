"""Shopping cart API views (supports both logged-in users and guest sessions)."""
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Product
from .models import Cart, CartItem
from .serializers import CartItemAddSerializer, CartItemUpdateSerializer, CartMergeSerializer, CartSerializer
from .services import (
    add_item_to_cart,
    get_or_create_cart,
    merge_guest_cart_into_user_cart,
    update_cart_item_quantity,
)


def get_cart_for_request(request) -> Cart:
    if request.user and request.user.is_authenticated:
        return get_or_create_cart(user=request.user)
    session_key = request.headers.get("X-Session-Key") or request.query_params.get("session_key")
    return get_or_create_cart(session_key=session_key)


def get_optimized_cart(cart_id: int) -> Cart:
    return Cart.objects.filter(id=cart_id).prefetch_related("items__product__images", "items__product__category").first()


def _attach_session_header(response: Response, request, cart: Cart) -> Response:
    if not request.user.is_authenticated and cart.session_key:
        response["X-Session-Key"] = cart.session_key
    return response


def _error_response(err: ValidationError) -> Response:
    msg = err.message if hasattr(err, "message") else str(err)
    return Response({"error": msg}, status=status.HTTP_400_BAD_REQUEST)


class CartDetailView(APIView):
    """Fetch the active cart with server-calculated totals."""
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        cart = get_cart_for_request(request)
        response = Response(CartSerializer(get_optimized_cart(cart.id)).data)
        return _attach_session_header(response, request, cart)


class CartItemAddView(APIView):
    """Add a product to the cart after checking stock."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = CartItemAddSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product = get_object_or_404(Product, public_id=serializer.validated_data["product_public_id"], is_active=True)
        cart = get_cart_for_request(request)

        try:
            add_item_to_cart(cart=cart, product=product, quantity=serializer.validated_data["quantity"])
        except ValidationError as err:
            return _error_response(err)

        response = Response({"message": f"Added '{product.name}' to cart.", "cart": CartSerializer(get_optimized_cart(cart.id)).data})
        return _attach_session_header(response, request, cart)


class CartItemDetailView(APIView):
    """Update item quantity or remove an item from the cart."""
    permission_classes = [permissions.AllowAny]

    def patch(self, request, public_id):
        cart = get_cart_for_request(request)
        item = get_object_or_404(CartItem, public_id=public_id, cart=cart)
        serializer = CartItemUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            update_cart_item_quantity(cart_item=item, quantity=serializer.validated_data["quantity"])
        except ValidationError as err:
            return _error_response(err)

        return Response({"message": "Cart item quantity updated.", "cart": CartSerializer(get_optimized_cart(cart.id)).data})

    def delete(self, request, public_id):
        cart = get_cart_for_request(request)
        get_object_or_404(CartItem, public_id=public_id, cart=cart).delete()
        return Response({"message": "Item removed from cart.", "cart": CartSerializer(get_optimized_cart(cart.id)).data})


class CartClearView(APIView):
    """Remove all items from the current cart."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        cart = get_cart_for_request(request)
        cart.items.all().delete()
        return Response({"message": "Cart cleared successfully.", "cart": CartSerializer(get_optimized_cart(cart.id)).data})


class CartMergeView(APIView):
    """Merge a guest session cart into the logged-in user's cart."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = CartMergeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user_cart = merge_guest_cart_into_user_cart(serializer.validated_data["session_key"], request.user)
        return Response(
            {"message": "Guest cart successfully merged into user account.", "cart": CartSerializer(get_optimized_cart(user_cart.id)).data}
        )
