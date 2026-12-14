from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.catalog.models import Category, Product
from .models import Cart, CartItem
from .services import (
    add_item_to_cart,
    get_or_create_cart,
    merge_guest_cart_into_user_cart,
    update_cart_item_quantity,
)

User = get_user_model()


class CartDomainAndAPITests(TestCase):
    """
    Automated test suite verifying the persistent shopping cart domain,
    inventory bounds, guest merging, and REST APIs.
    """

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="shopper@novacart.dev",
            password="StrongPassword123!",
        )
        self.category = Category.objects.create(name="Keyboards", slug="keyboards")
        self.product = Product.objects.create(
            category=self.category,
            name="Mechanical Keyboard Pro",
            slug="mechanical-keyboard-pro",
            sku="NV-KB-001",
            base_price=Decimal("100.00"),
            discount_price=Decimal("80.00"),
            stock_quantity=5,
        )

    def test_get_or_create_active_cart_for_user(self):
        cart1 = get_or_create_cart(user=self.user)
        cart2 = get_or_create_cart(user=self.user)
        self.assertEqual(cart1.id, cart2.id)
        self.assertEqual(cart1.user, self.user)
        self.assertTrue(cart1.is_active)

    def test_add_item_to_cart_and_calculate_authoritative_totals(self):
        cart = get_or_create_cart(user=self.user)
        item = add_item_to_cart(cart=cart, product=self.product, quantity=2)

        self.assertEqual(item.quantity, 2)
        # Unit price is the discounted price: $80.00
        self.assertEqual(item.unit_price, Decimal("80.00"))
        self.assertEqual(item.line_total, Decimal("160.00"))

        # Subtotal: $160.00 (> $150 threshold => Free shipping $0.00)
        self.assertEqual(cart.subtotal, Decimal("160.00"))
        self.assertEqual(cart.shipping_fee, Decimal("0.00"))
        # 8% tax on $160.00 = $12.80
        self.assertEqual(cart.estimated_tax, Decimal("12.80"))
        self.assertEqual(cart.grand_total, Decimal("172.80"))

    def test_add_item_exceeding_stock_raises_validation_error(self):
        cart = get_or_create_cart(user=self.user)
        # Available stock is 5
        with self.assertRaises(ValidationError):
            add_item_to_cart(cart=cart, product=self.product, quantity=10)

    def test_update_item_quantity_and_removal_on_zero(self):
        cart = get_or_create_cart(user=self.user)
        item = add_item_to_cart(cart=cart, product=self.product, quantity=2)

        # Update to 4 (within stock limit of 5)
        update_cart_item_quantity(item, 4)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 4)

        # Setting quantity to 0 removes item
        update_cart_item_quantity(item, 0)
        self.assertFalse(CartItem.objects.filter(id=item.id).exists())

    def test_guest_cart_merges_into_authenticated_user_cart(self):
        guest_session_key = "test_guest_session_999"
        guest_cart = get_or_create_cart(session_key=guest_session_key)
        add_item_to_cart(cart=guest_cart, product=self.product, quantity=2)

        # User already had 1 item in cart
        user_cart = get_or_create_cart(user=self.user)
        add_item_to_cart(cart=user_cart, product=self.product, quantity=1)

        merged_cart = merge_guest_cart_into_user_cart(
            session_key=guest_session_key,
            user=self.user,
        )

        item = merged_cart.items.filter(product=self.product).first()
        self.assertIsNotNone(item)
        self.assertEqual(item.quantity, 3)

        guest_cart.refresh_from_db()
        self.assertFalse(guest_cart.is_active)

    def test_cart_api_endpoints_work_for_authenticated_user(self):
        self.client.force_authenticate(user=self.user)

        # 1. Add item via API
        response = self.client.post(
            "/api/v1/cart/items/",
            {"product_public_id": str(self.product.public_id), "quantity": 1},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["cart"]["total_items"], 1)

        # 2. Get Cart
        get_res = self.client.get("/api/v1/cart/")
        self.assertEqual(get_res.status_code, status.HTTP_200_OK)
        cart_data = get_res.data
        item_public_id = cart_data["items"][0]["public_id"]

        # 3. Patch quantity
        patch_res = self.client.patch(
            f"/api/v1/cart/items/{item_public_id}/",
            {"quantity": 3},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data["cart"]["total_items"], 3)

        # 4. Clear cart
        clear_res = self.client.post("/api/v1/cart/clear/")
        self.assertEqual(clear_res.status_code, status.HTTP_200_OK)
        self.assertEqual(clear_res.data["cart"]["total_items"], 0)
