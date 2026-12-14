"""
Comprehensive Automated Tests for Phase 2 (apps.catalog):
1. Database Models, Constraints, and Referential Integrity (`PROTECT`).
2. Serializers & Input Validation.
3. REST API Endpoints (Categories, Products, Search, Filtering, Sorting, Pagination).
4. Role-Based Access Control (RBAC) Security (Customer vs. Admin).
5. N+1 Query Prevention verification using `assertNumQueries`.
"""
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APITestCase

from apps.users.models import User
from .models import Category, Product, ProductImage
from .serializers import ProductDetailSerializer


class CatalogModelTests(TestCase):
    def setUp(self):
        self.parent_cat = Category.objects.create(
            name="Computer Peripherals",
            description="Keyboards, mice, and desk gear",
        )
        self.child_cat = Category.objects.create(
            name="Mechanical Keyboards",
            parent=self.parent_cat,
        )

    def test_category_auto_slug_and_hierarchy(self):
        self.assertEqual(self.parent_cat.slug, "computer-peripherals")
        self.assertEqual(self.child_cat.slug, "mechanical-keyboards")
        self.assertEqual(self.child_cat.parent, self.parent_cat)
        self.assertIn(self.child_cat, self.parent_cat.subcategories.all())

    def test_category_cannot_be_its_own_parent(self):
        self.parent_cat.parent = self.parent_cat
        with self.assertRaises(ValidationError):
            self.parent_cat.save()

    def test_product_pricing_validation_and_properties(self):
        product = Product.objects.create(
            category=self.child_cat,
            name="Keychron Q1 Pro Wireless",
            sku="  nv-kb-001 ",
            base_price=Decimal("199.99"),
            discount_price=Decimal("179.99"),
            stock_quantity=15,
            attributes={"switch": "Tactile Brown", "layout": "75%"},
        )
        # SKU normalized to uppercase, slug auto-generated
        self.assertEqual(product.sku, "NV-KB-001")
        self.assertEqual(product.slug, "keychron-q1-pro-wireless")
        self.assertEqual(product.effective_price, Decimal("179.99"))
        self.assertTrue(product.in_stock)

        # Discount price greater than base_price must fail validation
        invalid_product = Product(
            category=self.child_cat,
            name="Invalid Discount Keyboard",
            sku="NV-KB-999",
            base_price=Decimal("100.00"),
            discount_price=Decimal("120.00"),
        )
        with self.assertRaises(ValidationError):
            invalid_product.save()

    def test_product_image_single_primary_enforcement(self):
        product = Product.objects.create(
            category=self.child_cat,
            name="Studio Condenser Mic",
            sku="NV-MIC-01",
            base_price=Decimal("149.00"),
        )
        # First image is automatically marked is_primary=True
        img1 = ProductImage.objects.create(
            product=product,
            image_url="https://example.com/mic-1.jpg",
            is_primary=False,
        )
        self.assertTrue(img1.is_primary)

        # Creating second image with is_primary=True unsets img1
        img2 = ProductImage.objects.create(
            product=product,
            image_url="https://example.com/mic-2.jpg",
            is_primary=True,
        )
        img1.refresh_from_db()
        img2.refresh_from_db()
        self.assertFalse(img1.is_primary)
        self.assertTrue(img2.is_primary)
        self.assertEqual(
            ProductImage.objects.filter(product=product, is_primary=True).count(), 1
        )

    def test_category_deletion_protected_when_products_exist(self):
        Product.objects.create(
            category=self.child_cat,
            name="Protected Product",
            sku="NV-PROT-01",
            base_price=Decimal("50.00"),
        )
        with self.assertRaises(ProtectedError):
            self.child_cat.delete()


class CatalogSerializerTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Monitors")

    def test_product_serializer_rejects_invalid_discount(self):
        data = {
            "name": "4K OLED Gaming Monitor",
            "sku": "NV-MON-001",
            "category_slug": self.category.slug,
            "base_price": "500.00",
            "discount_price": "650.00",
            "stock_quantity": 5,
        }
        serializer = ProductDetailSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn("discount_price", serializer.errors)

    def test_product_serializer_creates_product_and_images(self):
        data = {
            "name": "Ultrawide Curved Monitor",
            "sku": "NV-MON-002",
            "category_slug": self.category.slug,
            "base_price": "799.00",
            "discount_price": "699.00",
            "stock_quantity": 8,
            "attributes": {"refresh_rate": "240Hz", "panel": "OLED"},
            "uploaded_images": [
                {"image_url": "https://example.com/mon-front.jpg", "is_primary": True},
                {"image_url": "https://example.com/mon-side.jpg", "is_primary": False},
            ],
        }
        serializer = ProductDetailSerializer(data=data)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        product = serializer.save()
        self.assertEqual(product.images.count(), 2)
        self.assertEqual(product.effective_price, Decimal("699.00"))


class CatalogAPITests(APITestCase):
    def setUp(self):
        # Create Customer and Admin users
        self.customer = User.objects.create_user(
            email="customer@example.com",
            password="Password123!",
            role=User.Role.CUSTOMER,
        )
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="AdminPassword123!",
        )

        # Create Categories
        self.hardware_cat = Category.objects.create(
            name="Hardware",
            slug="hardware",
            description="Core computing hardware",
        )
        self.keyboards_cat = Category.objects.create(
            name="Keyboards",
            slug="keyboards",
            parent=self.hardware_cat,
        )
        self.audio_cat = Category.objects.create(
            name="Studio Audio",
            slug="studio-audio",
        )

        # Create Products
        self.prod_kb = Product.objects.create(
            category=self.keyboards_cat,
            name="Nova Pro Mechanical Keyboard",
            slug="nova-pro-mechanical-keyboard",
            sku="NV-KB-100",
            description="Hot-swappable aluminum wireless mechanical keyboard",
            base_price=Decimal("180.00"),
            discount_price=Decimal("150.00"),
            stock_quantity=20,
            is_featured=True,
        )
        ProductImage.objects.create(
            product=self.prod_kb,
            image_url="https://example.com/kb.jpg",
            is_primary=True,
        )

        self.prod_headphones = Product.objects.create(
            category=self.audio_cat,
            name="Nova Studio ANC Headphones",
            slug="nova-studio-anc-headphones",
            sku="NV-AUD-200",
            description="Lossless studio reference headphones",
            base_price=Decimal("250.00"),
            stock_quantity=0,  # Out of stock
            is_featured=False,
        )

    def test_public_can_list_and_retrieve_categories(self):
        response = self.client.get("/api/v1/catalog/categories/?root_only=true")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)

        detail_res = self.client.get(f"/api/v1/catalog/categories/{self.hardware_cat.slug}/")
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.data["name"], "Hardware")
        self.assertEqual(len(detail_res.data["subcategories"]), 1)

    def test_public_can_search_filter_and_sort_products(self):
        # 1. Search by keyword
        search_res = self.client.get("/api/v1/catalog/products/search/?q=mechanical")
        self.assertEqual(search_res.status_code, status.HTTP_200_OK)
        self.assertEqual(search_res.data["count"], 1)
        self.assertEqual(search_res.data["results"][0]["sku"], "NV-KB-100")

        # 2. Filter by parent category slug (includes child category products!)
        cat_res = self.client.get("/api/v1/catalog/products/?category=hardware")
        self.assertEqual(cat_res.status_code, status.HTTP_200_OK)
        self.assertEqual(cat_res.data["count"], 1)

        # 3. Filter by price range (uses effective price: 150.00 vs 250.00)
        price_res = self.client.get("/api/v1/catalog/products/?min_price=100&max_price=200")
        self.assertEqual(price_res.status_code, status.HTTP_200_OK)
        self.assertEqual(price_res.data["count"], 1)
        self.assertEqual(price_res.data["results"][0]["slug"], "nova-pro-mechanical-keyboard")

        # 4. Invalid price query returns 400 Bad Request
        bad_price_res = self.client.get("/api/v1/catalog/products/?min_price=not-a-number")
        self.assertEqual(bad_price_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 5. Filter by in_stock=true
        stock_res = self.client.get("/api/v1/catalog/products/?in_stock=true")
        self.assertEqual(stock_res.status_code, status.HTTP_200_OK)
        self.assertEqual(stock_res.data["count"], 1)

        # 6. Sort by price descending
        sort_res = self.client.get("/api/v1/catalog/products/?sort=price_desc")
        self.assertEqual(sort_res.status_code, status.HTTP_200_OK)
        skus = [item["sku"] for item in sort_res.data["results"]]
        self.assertEqual(skus, ["NV-AUD-200", "NV-KB-100"])

    def test_rbac_prevents_unauthenticated_and_ordinary_customers_from_modifying_catalog(self):
        payload = {
            "name": "Unauthorized GPU",
            "sku": "NV-GPU-4090",
            "category_slug": self.hardware_cat.slug,
            "base_price": "1599.00",
            "stock_quantity": 3,
        }

        # Unauthenticated POST -> 401/403
        unauth_res = self.client.post("/api/v1/catalog/products/", payload, format="json")
        self.assertIn(
            unauth_res.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

        # Authenticated CUSTOMER POST -> 403 Forbidden
        self.client.force_authenticate(user=self.customer)
        cust_post_res = self.client.post("/api/v1/catalog/products/", payload, format="json")
        self.assertEqual(cust_post_res.status_code, status.HTTP_403_FORBIDDEN)

        # Authenticated CUSTOMER DELETE -> 403 Forbidden
        cust_del_res = self.client.delete(
            f"/api/v1/catalog/products/{self.prod_kb.slug}/"
        )
        self.assertEqual(cust_del_res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_create_update_and_delete_products_and_protected_category_check(self):
        self.client.force_authenticate(user=self.admin)

        # 1. Create Product (201 Created)
        payload = {
            "name": "Nova Ultrawide Monitor",
            "sku": "NV-MON-500",
            "category_slug": self.hardware_cat.slug,
            "base_price": "899.99",
            "discount_price": "799.99",
            "stock_quantity": 10,
            "is_featured": True,
            "attributes": {"resolution": "3440x1440"},
            "uploaded_images": [
                {"image_url": "https://example.com/monitor.jpg", "is_primary": True}
            ],
        }
        create_res = self.client.post("/api/v1/catalog/products/", payload, format="json")
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        created_slug = create_res.data["slug"]
        self.assertEqual(create_res.data["effective_price"], "799.99")

        # 2. Partial Update Product (200 OK)
        patch_res = self.client.patch(
            f"/api/v1/catalog/products/{created_slug}/",
            {"stock_quantity": 25},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data["stock_quantity"], 25)

        # 3. Deleting a Category that still has products returns 400 Bad Request
        cat_del_res = self.client.delete(
            f"/api/v1/catalog/categories/{self.keyboards_cat.slug}/"
        )
        self.assertEqual(cat_del_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Delete Product (204 No Content)
        del_res = self.client.delete(f"/api/v1/catalog/products/{created_slug}/")
        self.assertEqual(del_res.status_code, status.HTTP_204_NO_CONTENT)

    def test_product_list_avoids_n_plus_1_queries(self):
        """
        Verify that listing multiple products with categories and images executes a
        constant O(1) number of SQL queries (3 queries: COUNT + SELECT JOIN + PREFETCH).
        """
        for i in range(6):
            p = Product.objects.create(
                category=self.keyboards_cat,
                name=f"Batch Keyboard {i}",
                sku=f"NV-BATCH-{i}",
                base_price=Decimal("99.00"),
                stock_quantity=5,
            )
            ProductImage.objects.create(
                product=p,
                image_url=f"https://example.com/batch-{i}.jpg",
                is_primary=True,
            )

        # Unauthenticated request executes exactly 3 queries regardless of how many products exist:
        # 1. SELECT COUNT(*) for pagination
        # 2. SELECT products INNER JOIN categories
        # 3. SELECT product_images WHERE product_id IN (...)
        with self.assertNumQueries(3):
            res = self.client.get("/api/v1/catalog/products/")
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(len(res.data["results"]), 8)
