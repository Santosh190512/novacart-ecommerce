"""
Custom reusable DRF permissions for Role-Based Access Control (RBAC).
"""
from rest_framework.permissions import SAFE_METHODS, BasePermission


def is_admin_user(user) -> bool:
    """
    Returns True if the user is authenticated and has administrator privileges.
    """
    return bool(
        user
        and user.is_authenticated
        and (user.is_staff or user.is_superuser or getattr(user, "role", None) == "ADMIN")
    )


class IsAdminRoleOrReadOnly(BasePermission):
    """
    Allows public read-only access (GET, HEAD, OPTIONS) to everyone.
    Restricts write operations (POST, PUT, PATCH, DELETE) strictly to
    authenticated administrators.
    """

    message = "Only authorized administrators can create, modify, or delete catalog items."

    def has_permission(self, request, view) -> bool:
        if request.method in SAFE_METHODS:
            return True
        return is_admin_user(request.user)


class IsAdminRoleOnly(BasePermission):
    """
    Restricts access strictly to authenticated administrators and staff members.
    """

    message = "Only authorized administrators can perform this operation."

    def has_permission(self, request, view) -> bool:
        return is_admin_user(request.user)

