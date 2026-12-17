"""Role-Based Access Control (RBAC) helpers for DRF views."""
from rest_framework.permissions import SAFE_METHODS, BasePermission


def is_admin_user(user) -> bool:
    """Return True if the user is logged in as an admin/staff member."""
    return bool(
        user
        and user.is_authenticated
        and (user.is_staff or user.is_superuser or getattr(user, "role", None) == "ADMIN")
    )


class IsAdminRoleOrReadOnly(BasePermission):
    """Allow anyone to read; only admins can create, update, or delete."""
    message = "Only authorized administrators can create, modify, or delete catalog items."

    def has_permission(self, request, view) -> bool:
        return True if request.method in SAFE_METHODS else is_admin_user(request.user)


class IsAdminRoleOnly(BasePermission):
    """Allow access only to admin users."""
    message = "Only authorized administrators can perform this operation."

    def has_permission(self, request, view) -> bool:
        return is_admin_user(request.user)
