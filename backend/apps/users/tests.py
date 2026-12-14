"""
Automated tests for Phase 1 Identity, Address models, and Health Check API.
"""
from rest_framework.test import APITestCase

from .models import Address, User, UserProfile


class Phase1UsersModelTests(APITestCase):
    def test_create_user_with_email_and_auto_profile(self):
        user = User.objects.create_user(
            email="Student@Example.com",
            password="StrongPassword123!",
        )
        # 1. Email normalized to lowercase
        self.assertEqual(user.email, "student@example.com")
        # 2. Password hashed, never stored in plain text
        self.assertNotEqual(user.password, "StrongPassword123!")
        self.assertTrue(user.check_password("StrongPassword123!"))
        # 3. Dual-ID check (internal integer id + public UUID)
        self.assertIsNotNone(user.id)
        self.assertIsNotNone(user.public_id)
        # 4. UserProfile explicitly created inside create_user()
        self.assertTrue(UserProfile.objects.filter(user=user).exists())

    def test_first_address_auto_default_and_single_default_enforcement(self):
        user = User.objects.create_user(
            email="buyer@example.com",
            password="StrongPassword123!",
        )
        # First address created with is_default=False should automatically become default
        addr1 = Address.objects.create(
            user=user,
            full_name="Santosh Behera",
            phone_number="9876543210",
            street_line_1="123 MG Road",
            city="Bhubaneswar",
            state="Odisha",
            postal_code="751001",
            address_type=Address.AddressType.HOME,
            is_default=False,
        )
        self.assertTrue(addr1.is_default)

        # Creating a second address with is_default=True must unset addr1
        addr2 = Address.objects.create(
            user=user,
            full_name="Santosh Behera",
            phone_number="9876543210",
            street_line_1="456 Tech Park",
            city="Bengaluru",
            state="Karnataka",
            postal_code="560001",
            address_type=Address.AddressType.WORK,
            is_default=True,
        )

        addr1.refresh_from_db()
        addr2.refresh_from_db()

        self.assertFalse(addr1.is_default)
        self.assertTrue(addr2.is_default)
        self.assertEqual(Address.objects.filter(user=user, is_default=True).count(), 1)

    def test_health_check_endpoint(self):
        response = self.client.get("/api/v1/health/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["database"], "connected")

    def test_user_registration_api(self):
        payload = {
            "email": "newuser@example.com",
            "password": "Password123#Secure",
            "first_name": "Test",
            "last_name": "User",
            "phone_number": "9998887776",
        }
        response = self.client.post("/api/v1/auth/register/", payload, format="json")
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertIn("tokens", data)
        self.assertIn("access", data["tokens"])
        self.assertIn("refresh", data["tokens"])
        self.assertEqual(data["user"]["email"], "newuser@example.com")
        self.assertEqual(data["user"]["profile"]["first_name"], "Test")

    def test_user_login_and_me_api(self):
        User.objects.create_user(
            email="loginuser@example.com",
            password="Password123#Secure",
        )
        login_res = self.client.post(
            "/api/v1/auth/login/",
            {"email": "loginuser@example.com", "password": "Password123#Secure"},
            format="json",
        )
        self.assertEqual(login_res.status_code, 200)
        tokens = login_res.json()["tokens"]
        access_token = tokens["access"]

        # Call /api/v1/auth/me/ with Bearer token
        me_res = self.client.get(
            "/api/v1/auth/me/",
            HTTP_AUTHORIZATION=f"Bearer {access_token}",
        )
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json()["email"], "loginuser@example.com")

    def test_user_address_crud_api(self):
        user = User.objects.create_user(
            email="addressuser@example.com",
            password="Password123#Secure",
        )
        login_res = self.client.post(
            "/api/v1/auth/login/",
            {"email": "addressuser@example.com", "password": "Password123#Secure"},
            format="json",
        )
        access_token = login_res.json()["tokens"]["access"]

        # Create address
        payload = {
            "full_name": "Test Address",
            "phone_number": "9123456789",
            "street_line_1": "Flat 402, Lotus Tower",
            "city": "Mumbai",
            "state": "Maharashtra",
            "postal_code": "400001",
            "country": "India",
            "address_type": "HOME",
            "is_default": True,
        }
        res = self.client.post(
            "/api/v1/users/addresses/",
            payload,
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {access_token}",
        )
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertEqual(data["city"], "Mumbai")
        self.assertTrue(data["is_default"])
        public_id = data["public_id"]

        # List addresses
        list_res = self.client.get(
            "/api/v1/users/addresses/",
            HTTP_AUTHORIZATION=f"Bearer {access_token}",
        )
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(list_res.json()["count"], 1)
        self.assertEqual(len(list_res.json()["results"]), 1)

