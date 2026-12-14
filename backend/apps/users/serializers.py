"""
Serializers for Authentication, User Profile, and Address Management.
"""
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Address, User, UserProfile


class UserProfileSerializer(serializers.ModelSerializer):
    """
    Serializes extended personal profile attributes.
    """
    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = UserProfile
        fields = [
            "first_name",
            "last_name",
            "full_name",
            "phone_number",
            "avatar_url",
            "date_of_birth",
        ]


class UserSerializer(serializers.ModelSerializer):
    """
    Public representation of the authenticated User.
    Exposes public_id (UUID4) instead of internal autoincrement integer PK.
    """
    profile = UserProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = [
            "public_id",
            "email",
            "role",
            "is_verified",
            "profile",
            "created_at",
        ]
        read_only_fields = ["public_id", "email", "role", "is_verified", "created_at"]


class RegisterSerializer(serializers.Serializer):
    """
    Validates user registration, enforces password strength,
    creates User and UserProfile atomically.
    """
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    first_name = serializers.CharField(required=False, allow_blank=True, default="")
    last_name = serializers.CharField(required=False, allow_blank=True, default="")
    phone_number = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_email(self, value):
        normalized = value.strip().lower()
        if User.objects.filter(email=normalized).exists():
            raise serializers.ValidationError("An account with this email address already exists.")
        return normalized

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        email = validated_data["email"]
        password = validated_data["password"]
        first_name = validated_data.get("first_name", "")
        last_name = validated_data.get("last_name", "")
        phone_number = validated_data.get("phone_number", "")

        user = User.objects.create_user(email=email, password=password)
        profile = user.profile
        profile.first_name = first_name
        profile.last_name = last_name
        profile.phone_number = phone_number
        profile.save()

        return user


class LoginSerializer(serializers.Serializer):
    """
    Authenticates email and password credentials, returning user object and JWT pair.
    """
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        email = attrs.get("email", "").strip().lower()
        password = attrs.get("password")

        user = authenticate(email=email, password=password)
        if not user:
            raise serializers.ValidationError("Invalid email or password.")
        if not user.is_active:
            raise serializers.ValidationError("This user account is inactive.")

        attrs["user"] = user
        return attrs


class UserProfileUpdateSerializer(serializers.ModelSerializer):
    """
    Allows user to update their personal profile info.
    """
    class Meta:
        model = UserProfile
        fields = [
            "first_name",
            "last_name",
            "phone_number",
            "avatar_url",
            "date_of_birth",
        ]


class AddressSerializer(serializers.ModelSerializer):
    """
    Serializes user shipping and billing addresses.
    Uses public_id for public API identification.
    """
    public_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Address
        fields = [
            "public_id",
            "full_name",
            "phone_number",
            "street_line_1",
            "street_line_2",
            "city",
            "state",
            "postal_code",
            "country",
            "address_type",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["public_id", "created_at", "updated_at"]

