"""Auth (JWT register/login), user profile, and address book API views."""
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
    """Create JWT access + refresh tokens with email and role claims."""
    refresh = RefreshToken.for_user(user)
    refresh["email"] = user.email
    refresh["role"] = user.role
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


class RegisterView(APIView):
    """Create a customer account and return JWT tokens."""
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {"message": "User registered successfully.", "user": UserSerializer(user).data, "tokens": get_tokens_for_user(user)},
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    """Verify email/password and return JWT tokens."""
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        return Response(
            {"message": "Login successful.", "user": UserSerializer(user).data, "tokens": get_tokens_for_user(user)}
        )


class UserProfileView(APIView):
    """Get or update the logged-in user's profile."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        serializer = UserProfileUpdateSerializer(request.user.profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"message": "Profile updated successfully.", "user": UserSerializer(request.user).data})


class AddressListCreateView(generics.ListCreateAPIView):
    """List or add saved addresses for the logged-in user."""
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = AddressSerializer

    def get_queryset(self):
        return Address.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class AddressDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update, or delete one of the user's addresses."""
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = AddressSerializer
    lookup_field = "public_id"

    def get_queryset(self):
        return Address.objects.filter(user=self.request.user)
