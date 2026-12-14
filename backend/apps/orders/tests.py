from decimal import Decimal
import threading
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.cart.models import Cart, CartItem
from apps.cart.services import add_item_to_cart, get_or_create_cart
from apps.catalog.models import Category, Product
from apps.users.models import Address
from .models import Order, OrderItem, OrderStatus, PaymentStatus
from .services import cancel_order, confirm_order_payment, create_order_from_cart

User = get_user_model()


class OrderDomainAndAPITests(TestCase):
    """
    Standard test cases for order placement, authoritative pricing,
    idempotency, IDOR defenses, and status permissions.
    """

    def setUp(self):
        self.client = APIClient()
        self.user_a = User.objects.create_user(
            email="alice@novacart.dev",
            password="Password123!",
        )
        self.user_b = User.objects.create_user(
            email="bob@novacart.dev",
            password="Password123!",
        )
        self.admin_user = User.objects.create_superuser(
            email="admin@novacart.dev",
            password="AdminPassword123!",
        )

        self.address_a = Address.objects.create(
            user=self.user_a,
            full_name="Alice Tester",
            phone_number="9876543210",
            street_line_1="123 Tech Avenue",
            city="Seattle",
            state="WA",
            postal_code="98101",
            country="US",
            is_default=True,
        )

        self.category = Category.objects.create(name="Displays", slug="displays")
        self.product = Product.objects.create(
            category=self.category,
            name="UltraHD Monitor 4K",
            slug="ultrahd-monitor-4k",
            sku="NV-MON-001",
            base_price=Decimal("400.00"),
            discount_price=Decimal("350.00"),
            stock_quantity=5,
        )

    def test_order_creation_calculates_authoritative_totals(self):
        cart = get_or_create_cart(user=self.user_a)
        add_item_to_cart(cart=cart, product=self.product, quantity=2)

        order, created = create_order_from_cart(
            user=self.user_a,
            shipping_address_id=str(self.address_a.public_id),
        )

        self.assertTrue(created)
        # 2 units * $350.00 = $700.00
        self.assertEqual(order.subtotal, Decimal("700.00"))
        # > $150 threshold => Free shipping
        self.assertEqual(order.shipping_fee, Decimal("0.00"))
        # 8% tax on $700.00 = $56.00
        self.assertEqual(order.tax_amount, Decimal("56.00"))
        self.assertEqual(order.grand_total, Decimal("756.00"))

        # Inventory decremented from 5 to 3
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 3)

        # Cart was emptied
        self.assertEqual(cart.items.count(), 0)

    def test_idempotency_prevents_duplicate_orders_on_retries(self):
        """
        Scenario 2: A request is repeated with the same Idempotency-Key.
        Expected: Second request returns existing order and does NOT re-decrement stock.
        """
        cart = get_or_create_cart(user=self.user_a)
        add_item_to_cart(cart=cart, product=self.product, quantity=1)

        idempotency_key = "idemp-key-test-uuid-12345"

        order_1, created_1 = create_order_from_cart(
            user=self.user_a,
            shipping_address_id=str(self.address_a.public_id),
            idempotency_key=idempotency_key,
        )
        self.assertTrue(created_1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 4)

        # Re-trigger with same idempotency key (simulating network retry)
        order_2, created_2 = create_order_from_cart(
            user=self.user_a,
            shipping_address_id=str(self.address_a.public_id),
            idempotency_key=idempotency_key,
        )
        self.assertFalse(created_2)
        self.assertEqual(order_1.id, order_2.id)

        # Verify stock was NOT decremented a second time
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 4)

    def test_database_operation_failure_rolls_back_atomically(self):
        """
        Scenario 3: Database operation fails midway.
        Expected: Atomic rollback preserves stock, creates no order, leaves cart intact.
        """
        cart = get_or_create_cart(user=self.user_a)
        add_item_to_cart(cart=cart, product=self.product, quantity=2)
        initial_stock = self.product.stock_quantity

        # Simulate unexpected DB failure while inserting OrderItem
        with patch.object(OrderItem.objects, "create", side_effect=Exception("Simulated Database Crash")):
            with self.assertRaises(Exception):
                create_order_from_cart(
                    user=self.user_a,
                    shipping_address_id=str(self.address_a.public_id),
                )

        # Verify atomic consistency:
        # 1. No orders exist
        self.assertEqual(Order.objects.count(), 0)
        # 2. Stock untouched
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, initial_stock)
        # 3. Cart items preserved
        cart.refresh_from_db()
        self.assertEqual(cart.items.count(), 1)

    def test_user_cannot_access_another_users_order_idor_defense(self):
        """
        Scenario 4: User attempts to access another user's order.
        Expected: HTTP 404 Not Found (or 403 Forbidden).
        """
        cart = get_or_create_cart(user=self.user_a)
        add_item_to_cart(cart=cart, product=self.product, quantity=1)
        order_a, _ = create_order_from_cart(
            user=self.user_a,
            shipping_address_id=str(self.address_a.public_id),
        )

        # Authenticate as User B (attacker / unauthorized user)
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get(f"/api/v1/orders/{order_a.public_id}/")

        # Must return 404 Not Found to prevent data enumeration
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_requested_quantity_exceeds_available_stock(self):
        """
        Scenario 5: The requested quantity exceeds available stock.
        Expected: Validation error raised, order rejected, stock untouched.
        """
        cart = get_or_create_cart(user=self.user_a)
        # Force a cart item with quantity > available stock (e.g. stock dropped after adding)
        CartItem.objects.create(cart=cart, product=self.product, quantity=10)

        with self.assertRaises(ValidationError) as ctx:
            create_order_from_cart(
                user=self.user_a,
                shipping_address_id=str(self.address_a.public_id),
            )
        self.assertIn("Insufficient stock", str(ctx.exception))

        # Stock remains untouched at 5
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 5)

    def test_order_cancellation_restores_inventory(self):
        cart = get_or_create_cart(user=self.user_a)
        add_item_to_cart(cart=cart, product=self.product, quantity=2)
        order, _ = create_order_from_cart(
            user=self.user_a,
            shipping_address_id=str(self.address_a.public_id),
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 3)

        # Cancel order
        cancel_order(order, self.user_a)
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.CANCELLED)

        # Inventory is restored back to 5
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 5)

    def test_payment_verification_cannot_be_faked_by_client(self):
        cart = get_or_create_cart(user=self.user_a)
        add_item_to_cart(cart=cart, product=self.product, quantity=1)
        order, _ = create_order_from_cart(
            user=self.user_a,
            shipping_address_id=str(self.address_a.public_id),
        )

        # Simulated failure
        with self.assertRaises(ValidationError):
            confirm_order_payment(order, {"simulate_failure": True})

        order.refresh_from_db()
        self.assertEqual(order.payment_status, PaymentStatus.FAILED)
        self.assertEqual(order.status, OrderStatus.PENDING)

        # Legitimate payment verification
        confirm_order_payment(order, {"transaction_id": "TXN_LEGIT_12345"})
        order.refresh_from_db()
        self.assertEqual(order.payment_status, PaymentStatus.PAID)
        self.assertEqual(order.status, OrderStatus.PAID)

    def test_admin_order_status_update_permissions(self):
        cart = get_or_create_cart(user=self.user_a)
        add_item_to_cart(cart=cart, product=self.product, quantity=1)
        order, _ = create_order_from_cart(
            user=self.user_a,
            shipping_address_id=str(self.address_a.public_id),
        )

        # Customer attempts to change status to SHIPPED -> 403 Forbidden
        self.client.force_authenticate(user=self.user_a)
        res = self.client.patch(
            f"/api/v1/orders/{order.public_id}/status/",
            {"status": "shipped"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Admin updates status -> 200 OK
        self.client.force_authenticate(user=self.admin_user)
        admin_res = self.client.patch(
            f"/api/v1/orders/{order.public_id}/status/",
            {"status": "shipped"},
            format="json",
        )
        self.assertEqual(admin_res.status_code, status.HTTP_200_OK)
        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.SHIPPED)


class ConcurrencyAndRaceConditionTests(TransactionTestCase):
    """
    Scenario 1: Two users buy the final item simultaneously.
    Uses TransactionTestCase to allow real database commits and row locks across threads.
    """

    def setUp(self):
        self.user_1 = User.objects.create_user(
            email="racer1@novacart.dev",
            password="Password123!",
        )
        self.user_2 = User.objects.create_user(
            email="racer2@novacart.dev",
            password="Password123!",
        )
        self.address_1 = Address.objects.create(
            user=self.user_1,
            full_name="Racer One",
            phone_number="9876543211",
            street_line_1="1 Fast Lane",
            city="Speedtown",
            state="CA",
            postal_code="90210",
            country="US",
            is_default=True,
        )
        self.address_2 = Address.objects.create(
            user=self.user_2,
            full_name="Racer Two",
            phone_number="9876543212",
            street_line_1="2 Fast Lane",
            city="Speedtown",
            state="CA",
            postal_code="90210",
            country="US",
            is_default=True,
        )
        self.category = Category.objects.create(name="Consoles", slug="consoles")
        # Exactly 1 unit available in stock
        self.product = Product.objects.create(
            category=self.category,
            name="NextGen Gaming Console",
            slug="nextgen-gaming-console",
            sku="NV-CON-001",
            base_price=Decimal("500.00"),
            stock_quantity=1,
        )

    def test_two_users_buy_final_item_simultaneously(self):
        """
        Two concurrent threads attempt to purchase the single available unit.
        select_for_update() serializes access: exactly ONE succeeds, and ONE fails.
        Final stock must be exactly 0 (never negative).
        """
        # Set up active carts with 1 unit for each user
        cart1 = get_or_create_cart(user=self.user_1)
        CartItem.objects.create(cart=cart1, product=self.product, quantity=1)

        cart2 = get_or_create_cart(user=self.user_2)
        CartItem.objects.create(cart=cart2, product=self.product, quantity=1)

        results = []
        errors = []

        def checkout_worker(user, address_id):
            # Close connection so thread gets its own PostgreSQL connection
            connection.close()
            try:
                order, created = create_order_from_cart(
                    user=user,
                    shipping_address_id=address_id,
                )
                results.append((user.id, order.id))
            except Exception as e:
                errors.append((user.id, str(e)))
            finally:
                connection.close()

        t1 = threading.Thread(target=checkout_worker, args=(self.user_1, str(self.address_1.public_id)))
        t2 = threading.Thread(target=checkout_worker, args=(self.user_2, str(self.address_2.public_id)))

        t1.start()
        t2.start()

        t1.join()
        t2.join()

        # Exactly ONE user succeeded
        self.assertEqual(len(results), 1, f"Expected 1 successful checkout, got {len(results)}")
        # Exactly ONE user failed due to insufficient stock
        self.assertEqual(len(errors), 1, f"Expected 1 failed checkout, got {len(errors)}")
        self.assertIn("Insufficient stock", errors[0][1])

        # Final stock must be exactly 0, never negative
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 0)
        # Exactly 1 Order was created in total
        self.assertEqual(Order.objects.count(), 1)
