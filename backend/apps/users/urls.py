"""
URL routing for Authentication and User management.
"""
from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    AddressDetailView,
    AddressListCreateView,
    LoginView,
    RegisterView,
    UserProfileView,
)

app_name = "users"

urlpatterns = [
    # Authentication & JWT
    path("auth/register/", RegisterView.as_view(), name="register"),
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("auth/me/", UserProfileView.as_view(), name="me"),

    # Address Book
    path("users/addresses/", AddressListCreateView.as_view(), name="address-list-create"),
    path("users/addresses/<uuid:public_id>/", AddressDetailView.as_view(), name="address-detail"),
]
