"""
Database Models for Phase 1:
1. User: Custom email-based authentication & RBAC roles.
2. UserProfile: 1-to-1 personal details separated from auth credentials (3NF).
3. Address: 1-to-Many shipping/billing addresses with a PostgreSQL partial unique
   constraint ensuring at most one default address per user.
"""
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models, transaction
from django.db.models import Q

from common.models import TimeStampedModel
from .managers import UserManager


class User(AbstractBaseUser, PermissionsMixin, TimeStampedModel):
    """
    Core Authentication Model.
    Kept lean because this table is queried on almost every authenticated API request.
    """

    class Role(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Customer"
        STAFF = "STAFF", "Staff"
        ADMIN = "ADMIN", "Admin"

    email = models.EmailField(
        unique=True,
        db_index=True,
        max_length=255,
        help_text="Primary login identifier (unique & B-Tree indexed).",
    )
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CUSTOMER,
        db_index=True,
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Designates whether this user can log in. Unselect instead of deleting accounts.",
    )
    is_staff = models.BooleanField(
        default=False,
        help_text="Designates whether the user can log into the Django admin site.",
    )
    is_verified = models.BooleanField(
        default=False,
        help_text="Designates whether the user has verified their email address.",
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        db_table = "users"
        verbose_name = "User"
        verbose_name_plural = "Users"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.email} ({self.role})"


class UserProfile(TimeStampedModel):
    """
    Extended profile details in a 1-to-1 relationship with User.
    Separating profile fields keeps the core `users` table narrow and fast.
    """

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    first_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100, blank=True)
    phone_number = models.CharField(max_length=20, blank=True, db_index=True)
    avatar_url = models.URLField(max_length=500, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "user_profiles"
        verbose_name = "User Profile"
        verbose_name_plural = "User Profiles"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip() or self.user.email

    def __str__(self) -> str:
        return f"Profile of {self.user.email}"


class Address(TimeStampedModel):
    """
    User shipping/billing addresses (1 User -> Many Addresses).
    Uses a PostgreSQL Partial Unique Index to guarantee a user can have
    many addresses, but at most ONE default address (`is_default=True`).
    """

    class AddressType(models.TextChoices):
        HOME = "HOME", "Home"
        WORK = "WORK", "Work"
        OTHER = "OTHER", "Other"

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="addresses",
    )
    full_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=20)
    street_line_1 = models.CharField(max_length=255)
    street_line_2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=20, db_index=True)
    country = models.CharField(max_length=100, default="India")
    address_type = models.CharField(
        max_length=10,
        choices=AddressType.choices,
        default=AddressType.HOME,
    )
    is_default = models.BooleanField(default=False)

    class Meta:
        db_table = "user_addresses"
        verbose_name = "Address"
        verbose_name_plural = "Addresses"
        ordering = ["-is_default", "-created_at"]
        indexes = [
            models.Index(fields=["user", "-is_default"], name="idx_address_user_default"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(is_default=True),
                name="unique_default_address_per_user",
            )
        ]

    def save(self, *args, **kwargs):
        """
        Ensure atomic consistency when saving an address:
        1. Lock the parent User row (`select_for_update`) to prevent concurrent race conditions.
        2. If this is the user's first address, automatically mark it as default.
        3. If `self.is_default` is True, unset any previous default address for this user.
        """
        with transaction.atomic():
            User.objects.select_for_update().filter(pk=self.user_id).first()
            existing_defaults = Address.objects.filter(
                user_id=self.user_id, is_default=True
            ).exclude(pk=self.pk)

            if self.is_default:
                existing_defaults.update(is_default=False)
            elif not existing_defaults.exists():
                self.is_default = True

            super().save(*args, **kwargs)

    def __str__(self) -> str:
        default_tag = " [DEFAULT]" if self.is_default else ""
        return f"{self.full_name} - {self.city}, {self.postal_code}{default_tag}"
