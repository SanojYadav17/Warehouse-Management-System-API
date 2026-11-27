from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from warehouse.models import Location, Pallet, Shuttle, UserProfile
from warehouse.permissions import get_user_role

User = get_user_model()


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(trim_whitespace=True)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        username = attrs.get("username", "").strip()
        password = attrs.get("password", "")
        user = authenticate(username=username, password=password)
        if user is None:
            raise serializers.ValidationError("Invalid username or password.")
        if not user.is_active:
            raise serializers.ValidationError("This account has been deactivated.")
        if get_user_role(user) is None:
            raise serializers.ValidationError("Account has no warehouse role assigned.")
        attrs["user"] = user
        return attrs


class PalletSummarySerializer(serializers.ModelSerializer):
    location_code = serializers.CharField(source="location.code", read_only=True)
    loaded_by_username = serializers.CharField(
        source="loaded_by.username", read_only=True, default=None
    )

    class Meta:
        model = Pallet
        fields = [
            "id",
            "pallet_number",
            "barcode",
            "item_name",
            "quantity",
            "location_code",
            "loaded_by_username",
            "loaded_at",
        ]


class LocationSerializer(serializers.ModelSerializer):
    state = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = ["code", "column", "row", "is_transfer_point", "state", "pallet"]

    def get_state(self, obj: Location) -> str:
        if obj.is_transfer_point:
            return "transfer"
        return "occupied" if hasattr(obj, "pallet") else "free"

    def get_pallet(self, obj: Location):
        if obj.is_transfer_point or not hasattr(obj, "pallet"):
            return None
        return PalletSummarySerializer(obj.pallet).data


class LoadPalletSerializer(serializers.Serializer):
    pallet_number = serializers.CharField(max_length=64, trim_whitespace=True)
    barcode = serializers.CharField(max_length=64, trim_whitespace=True)
    item_name = serializers.CharField(max_length=150, trim_whitespace=True)
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000)
    location_code = serializers.CharField(max_length=2, trim_whitespace=True)

    def validate_pallet_number(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Pallet number is required.")
        if Pallet.objects.filter(pallet_number__iexact=cleaned).exists():
            raise serializers.ValidationError(
                f"Pallet number '{cleaned}' is already in warehouse stock."
            )
        return cleaned

    def validate_barcode(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Barcode is required.")
        if Pallet.objects.filter(barcode__iexact=cleaned).exists():
            raise serializers.ValidationError(
                f"Barcode '{cleaned}' is already assigned to a stocked pallet."
            )
        return cleaned

    def validate_item_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Item/product name is required.")
        return cleaned

    def validate_location_code(self, value: str) -> str:
        code = value.strip().upper()
        try:
            location = Location.objects.get(code=code)
        except Location.DoesNotExist:
            raise serializers.ValidationError(f"Unknown warehouse location '{code}'.")
        if location.is_transfer_point:
            raise serializers.ValidationError(
                "A1 is the transfer point and cannot store pallets."
            )
        return code


class UnloadPalletSerializer(serializers.Serializer):
    location_code = serializers.CharField(max_length=2, trim_whitespace=True)

    def validate_location_code(self, value: str) -> str:
        return value.strip().upper()


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "battery_percentage", "updated_at"]


class UserAccountSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "role", "is_active", "date_joined"]

    def get_role(self, obj) -> str:
        return get_user_role(obj) or UserProfile.ROLE_TECHNICIAN


class CreateUserSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150, trim_whitespace=True)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    role = serializers.ChoiceField(choices=UserProfile.ROLE_CHOICES)

    def validate_username(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Username is required.")
        if User.objects.filter(username__iexact=cleaned).exists():
            raise serializers.ValidationError(f"Username '{cleaned}' already exists.")
        return cleaned

    def validate_password(self, value: str) -> str:
        validate_password(value)
        return value


class UpdateUserSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=UserProfile.ROLE_CHOICES, required=False)
    is_active = serializers.BooleanField(required=False)


class ResetPasswordSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_password(self, value: str) -> str:
        validate_password(value)
        return value
