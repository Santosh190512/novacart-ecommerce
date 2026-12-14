from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Product
from .models import Cart, CartItem
from .serializers import (
    CartItemAddSerializer,
    CartItemUpdateSerializer,
    CartMergeSerializer,
    CartSerializer,
)
from .services import (
    add_item_to_cart,
    get_or_create_cart,
    merge_guest_cart_into_user_cart,
    update_cart_item_quantity,
)


def get_cart_for_request(request) -> Cart:
    """
    Extracts the authenticated user or session identifier from request headers.
    Header format: 'X-Session-Key: <unique-client-session-string>'
    """
    if request.user and request.user.is_authenticated:
        return get_or_create_cart(user=request.user)

    session_key = request.headers.get("X-Session-Key") or request.query_params.get("session_key")
    return get_or_create_cart(session_key=session_key)


def get_optimized_cart(cart_id: int) -> Cart:
    """
    Prefetches items and their associated product details + images
    to prevent N+1 queries when calculating cart totals.
    """
    return (
        Cart.objects.filter(id=cart_id)
        .prefetch_related(
            "items__product__images",
            "items__product__category",
        )
        .first()
    )


class CartDetailView(APIView):
    """
    GET /api/v1/cart/
    Fetches the active cart and authoritative server-computed totals.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        cart = get_cart_for_request(request)
        optimized = get_optimized_cart(cart.id)
        serializer = CartSerializer(optimized)
        response = Response(serializer.data, status=status.HTTP_200_OK)
        if not request.user.is_authenticated and cart.session_key:
            response["X-Session-Key"] = cart.session_key
        return response


class CartItemAddView(APIView):
    """
    POST /api/v1/cart/items/
    Adds an item to the user or guest cart with inventory validation.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = CartItemAddSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        product_id = serializer.validated_data["product_public_id"]
        quantity = serializer.validated_data["quantity"]

        product = get_object_or_404(Product, public_id=product_id, is_active=True)
        cart = get_cart_for_request(request)

        try:
            add_item_to_cart(cart=cart, product=product, quantity=quantity)
        except ValidationError as err:
            return Response(
                {"error": err.message if hasattr(err, "message") else str(err)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        optimized = get_optimized_cart(cart.id)
        response = Response(
            {
                "message": f"Added '{product.name}' to cart.",
                "cart": CartSerializer(optimized).data,
            },
            status=status.HTTP_200_OK,
        )
        if not request.user.is_authenticated and cart.session_key:
            response["X-Session-Key"] = cart.session_key
        return response


class CartItemDetailView(APIView):
    """
    PATCH /api/v1/cart/items/<uuid:public_id>/
    DELETE /api/v1/cart/items/<uuid:public_id>/
    Updates item quantity or removes item from active cart.
    """
    permission_classes = [permissions.AllowAny]

    def patch(self, request, public_id):
        cart = get_cart_for_request(request)
        cart_item = get_object_or_404(CartItem, public_id=public_id, cart=cart)

        serializer = CartItemUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quantity = serializer.validated_data["quantity"]

        try:
            update_cart_item_quantity(cart_item=cart_item, quantity=quantity)
        except ValidationError as err:
            return Response(
                {"error": err.message if hasattr(err, "message") else str(err)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        optimized = get_optimized_cart(cart.id)
        return Response(
            {
                "message": "Cart item quantity updated.",
                "cart": CartSerializer(optimized).data,
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request, public_id):
        cart = get_cart_for_request(request)
        cart_item = get_object_or_404(CartItem, public_id=public_id, cart=cart)
        cart_item.delete()

        optimized = get_optimized_cart(cart.id)
        return Response(
            {
                "message": "Item removed from cart.",
                "cart": CartSerializer(optimized).data,
            },
            status=status.HTTP_200_OK,
        )


class CartClearView(APIView):
    """
    POST /api/v1/cart/clear/
    Empties all items from the current cart.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        cart = get_cart_for_request(request)
        cart.items.all().delete()
        optimized = get_optimized_cart(cart.id)
        return Response(
            {
                "message": "Cart cleared successfully.",
                "cart": CartSerializer(optimized).data,
            },
            status=status.HTTP_200_OK,
        )


class CartMergeView(APIView):
    """
    POST /api/v1/cart/merge/
    Merges a guest session cart into the authenticated user's cart upon login.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = CartMergeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session_key = serializer.validated_data["session_key"]

        user_cart = merge_guest_cart_into_user_cart(session_key=session_key, user=request.user)
        optimized = get_optimized_cart(user_cart.id)
        return Response(
            {
                "message": "Guest cart successfully merged into user account.",
                "cart": CartSerializer(optimized).data,
            },
            status=status.HTTP_200_OK,
        )
