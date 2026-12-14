"""
API Views for Authentication, Profile Management, and Address Book.
"""
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from common.throttling import AuthRateThrottle
from .models import Address, User
from .serializers import (
    AddressSerializer,
    LoginSerializer,
    RegisterSerializer,
    UserProfileUpdateSerializer,
    UserSerializer,
)


def get_tokens_for_user(user: User) -> dict:
    """
    Generates a cryptographically signed JWT Access and Refresh token pair.
    """
    refresh = RefreshToken.for_user(user)
    # Include custom user claim in access token payload
    refresh["email"] = user.email
    refresh["role"] = user.role
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }


class RegisterView(APIView):
    """
    POST /api/v1/auth/register/
    Registers a new customer account, creates user profile, and returns JWT tokens.
    Rate limited via AuthRateThrottle (10/min).
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        tokens = get_tokens_for_user(user)
        user_data = UserSerializer(user).data
        return Response(
            {
                "message": "User registered successfully.",
                "user": user_data,
                "tokens": tokens,
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    """
    POST /api/v1/auth/login/
    Authenticates user credentials and issues a JWT token pair.
    Rate limited via AuthRateThrottle (10/min).
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        tokens = get_tokens_for_user(user)
        user_data = UserSerializer(user).data
        return Response(
            {
                "message": "Login successful.",
                "user": user_data,
                "tokens": tokens,
            },
            status=status.HTTP_200_OK,
        )


class UserProfileView(APIView):
    """
    GET /api/v1/auth/me/
    PATCH /api/v1/auth/me/
    Retrieves or updates the authenticated user's profile.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        serializer = UserSerializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request):
        profile = request.user.profile
        serializer = UserProfileUpdateSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        full_user = UserSerializer(request.user)
        return Response(
            {
                "message": "Profile updated successfully.",
                "user": full_user.data,
            },
            status=status.HTTP_200_OK,
        )


class AddressListCreateView(generics.ListCreateAPIView):
    """
    GET /api/v1/users/addresses/
    POST /api/v1/users/addresses/
    List or create shipping/billing addresses for the authenticated user.
    """
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = AddressSerializer

    def get_queryset(self):
        return Address.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class AddressDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET /api/v1/users/addresses/<uuid:public_id>/
    PUT /api/v1/users/addresses/<uuid:public_id>/
    PATCH /api/v1/users/addresses/<uuid:public_id>/
    DELETE /api/v1/users/addresses/<uuid:public_id>/
    Retrieve, update, or remove a specific address belonging to the user.
    """
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = AddressSerializer
    lookup_field = "public_id"

    def get_queryset(self):
        return Address.objects.filter(user=self.request.user)
