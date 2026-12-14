"""
Custom UserManager supporting email-based authentication instead of username.
"""
from django.contrib.auth.base_user import BaseUserManager
from django.db import transaction


class UserManager(BaseUserManager):
    """
    Custom user model manager where email is the unique login identifier.
    """

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        if not email:
            raise ValueError("An email address is required to create a user.")

        normalized_email = self.normalize_email(email).strip().lower()

        # Use an atomic transaction so User and UserProfile are always created together
        with transaction.atomic():
            user = self.model(email=normalized_email, **extra_fields)
            user.set_password(password)  # Hashes password with PBKDF2-SHA256 + salt
            user.save(using=self._db)

            # Explicitly create the 1-to-1 UserProfile here instead of hiding it in a Django signal
            from .models import UserProfile
            UserProfile.objects.get_or_create(user=user)

        return user

    def create_superuser(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("is_verified", True)
        extra_fields.setdefault("role", "ADMIN")

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(email=email, password=password, **extra_fields)
