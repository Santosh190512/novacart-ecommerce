"""
Django Admin configuration for User, UserProfile, and Address.
Allows visual inspection of database tables during development.
"""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import Address, User, UserProfile


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = "Profile Details"


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ["-created_at"]
    list_display = ["email", "role", "public_id", "is_active", "is_verified", "created_at"]
    list_filter = ["role", "is_active", "is_verified", "is_staff"]
    search_fields = ["email", "public_id"]
    readonly_fields = ["public_id", "created_at", "updated_at", "last_login"]
    inlines = [UserProfileInline]

    fieldsets = (
        ("Credentials", {"fields": ("email", "password")}),
        ("Identity & Role", {"fields": ("public_id", "role", "is_verified")}),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Timestamps", {"fields": ("last_login", "created_at", "updated_at")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "role", "password1", "password2", "is_active", "is_staff"),
            },
        ),
    )


@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):
    list_display = [
        "full_name",
        "user",
        "city",
        "state",
        "postal_code",
        "address_type",
        "is_default",
    ]
    list_filter = ["address_type", "is_default", "state", "country"]
    search_fields = ["full_name", "user__email", "city", "postal_code"]
    readonly_fields = ["public_id", "created_at", "updated_at"]
