from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from warehouse.models import (
    DailyOccupancyHistory,
    Location,
    Pallet,
    Shuttle,
    UserProfile,
)
from warehouse.permissions import (
    IsAdminRole,
    IsAuditorOrAdmin,
    IsTechnicianOrAdmin,
    get_user_role,
)
from warehouse.serializers import (
    CreateUserSerializer,
    LoadPalletSerializer,
    LocationSerializer,
    LoginSerializer,
    PalletSummarySerializer,
    ResetPasswordSerializer,
    ShuttleSerializer,
    UnloadPalletSerializer,
    UpdateUserSerializer,
    UserAccountSerializer,
)

User = get_user_model()
TOTAL_STORAGE_BAYS = 24


def sync_today_occupancy() -> tuple[int, int]:
    """Update today's occupancy snapshot from live stocked pallets."""
    today = timezone.localdate()
    occupied = Pallet.objects.count()
    free = max(0, TOTAL_STORAGE_BAYS - occupied)
    DailyOccupancyHistory.objects.update_or_create(
        date=today,
        defaults={
            "occupied_count": occupied,
            "free_count": free,
            "is_sample": False,
        },
    )
    return occupied, free


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return Response({"status": "ok"}, status=status.HTTP_200_OK)


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        token, _ = Token.objects.get_or_create(user=user)
        return Response(
            {
                "token": token.key,
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "role": get_user_role(user),
                },
            }
        )


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response({"detail": "Signed out."}, status=status.HTTP_200_OK)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        role = get_user_role(request.user)
        if role is None:
            return Response(
                {"detail": "Account is inactive or has no role."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(
            {
                "id": request.user.id,
                "username": request.user.username,
                "role": role,
            }
        )


class WarehouseMapView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if get_user_role(request.user) is None:
            return Response(status=status.HTTP_403_FORBIDDEN)

        locations = (
            Location.objects.select_related("pallet", "pallet__loaded_by")
            .all()
            .order_by("row", "column")
        )
        shuttle = Shuttle.objects.order_by("id").first()
        occupied_count = sum(
            1 for loc in locations if not loc.is_transfer_point and hasattr(loc, "pallet")
        )
        free_count = TOTAL_STORAGE_BAYS - occupied_count

        return Response(
            {
                "locations": LocationSerializer(locations, many=True).data,
                "summary": {
                    "total_storage": TOTAL_STORAGE_BAYS,
                    "occupied_count": occupied_count,
                    "free_count": free_count,
                },
                "shuttle": ShuttleSerializer(shuttle).data if shuttle else None,
                "server_time": timezone.now().isoformat(),
            }
        )


class LoadPalletView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        serializer = LoadPalletSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            with transaction.atomic():
                location = Location.objects.select_for_update().get(
                    code=data["location_code"]
                )
                if location.is_transfer_point:
                    return Response(
                        {"detail": "A1 is the transfer point and cannot store pallets."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if Pallet.objects.filter(location=location).exists():
                    return Response(
                        {
                            "detail": (
                                f"Storage location {location.code} is already occupied."
                            )
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

                pallet = Pallet.objects.create(
                    pallet_number=data["pallet_number"],
                    barcode=data["barcode"],
                    item_name=data["item_name"],
                    quantity=data["quantity"],
                    location=location,
                    loaded_by=request.user,
                )
                sync_today_occupancy()
        except IntegrityError:
            return Response(
                {
                    "detail": (
                        "Pallet could not be loaded because the bay, pallet number, "
                        "or barcode is already in use."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        return Response(
            {
                "detail": (
                    f"Pallet {pallet.pallet_number} palletized at A1 and transferred "
                    f"to {location.code}."
                ),
                "pallet": PalletSummarySerializer(pallet).data,
            },
            status=status.HTTP_201_CREATED,
        )


class UnloadPalletView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        serializer = UnloadPalletSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = serializer.validated_data["location_code"]

        with transaction.atomic():
            try:
                location = Location.objects.select_for_update().get(code=code)
            except Location.DoesNotExist:
                return Response(
                    {"detail": f"Unknown warehouse location '{code}'."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if location.is_transfer_point:
                return Response(
                    {"detail": "A1 is the transfer point and has no stored pallet."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            pallet = Pallet.objects.filter(location=location).first()
            if pallet is None:
                return Response(
                    {"detail": f"Storage location {location.code} is already free."},
                    status=status.HTTP_409_CONFLICT,
                )

            pallet_number = pallet.pallet_number
            pallet.delete()
            sync_today_occupancy()

        return Response(
            {
                "detail": (
                    f"Shuttle returned pallet {pallet_number} from {code} to A1 "
                    "and removed it from warehouse stock."
                ),
                "location_code": code,
                "pallet_number": pallet_number,
            },
            status=status.HTTP_200_OK,
        )


class ShuttleStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if get_user_role(request.user) is None:
            return Response(status=status.HTTP_403_FORBIDDEN)
        shuttle = Shuttle.objects.order_by("id").first()
        if shuttle is None:
            return Response(
                {"detail": "No shuttle record found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(ShuttleSerializer(shuttle).data)


class AuditorDashboardView(APIView):
    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        today = timezone.localdate()
        start_date = today - timedelta(days=6)

        pallets = (
            Pallet.objects.select_related("location", "loaded_by")
            .all()
            .order_by("location__row", "location__column")
        )
        occupied_count = pallets.count()
        free_count = max(0, TOTAL_STORAGE_BAYS - occupied_count)
        occupancy_rate = round((occupied_count / TOTAL_STORAGE_BAYS) * 100, 1)

        snapshots = {
            row.date: row
            for row in DailyOccupancyHistory.objects.filter(
                date__gte=start_date, date__lte=today
            )
        }

        history = []
        for offset in range(6, -1, -1):
            day = today - timedelta(days=offset)
            if offset == 0:
                occ = occupied_count
                free = free_count
                source = "live"
            else:
                snap = snapshots.get(day)
                occ = snap.occupied_count if snap else 0
                free = snap.free_count if snap else TOTAL_STORAGE_BAYS
                source = "sample_snapshot" if (snap and snap.is_sample) else "recorded"

            history.append(
                {
                    "date": day.isoformat(),
                    "occupied_count": occ,
                    "free_count": free,
                    "source": source,
                }
            )

        return Response(
            {
                "summary": {
                    "total_storage": TOTAL_STORAGE_BAYS,
                    "occupied_count": occupied_count,
                    "free_count": free_count,
                    "occupancy_rate": occupancy_rate,
                },
                "history": history,
                "history_definition": (
                    "The preceding 6 days show seeded end-of-day occupancy snapshots out of "
                    "24 storage bays; today's bar reflects live warehouse pallet stock."
                ),
                "pallets": PalletSummarySerializer(pallets, many=True).data,
            }
        )


class UserListCreateView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        users = User.objects.select_related("profile").order_by("username")
        return Response(UserAccountSerializer(users, many=True).data)

    def post(self, request):
        serializer = CreateUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            user = User.objects.create_user(
                username=data["username"],
                password=data["password"],
                is_active=True,
            )
            UserProfile.objects.create(user=user, role=data["role"])

        return Response(
            UserAccountSerializer(user).data,
            status=status.HTTP_201_CREATED,
        )


class UserDetailView(APIView):
    permission_classes = [IsAdminRole]

    def _get_target(self, pk: int):
        try:
            return User.objects.select_related("profile").get(pk=pk)
        except User.DoesNotExist:
            return None

    def _active_admin_count(self, exclude_user_id: int | None = None) -> int:
        qs = User.objects.filter(
            is_active=True, profile__role=UserProfile.ROLE_ADMIN
        )
        if exclude_user_id is not None:
            qs = qs.exclude(pk=exclude_user_id)
        return qs.count()

    def patch(self, request, pk: int):
        target = self._get_target(pk)
        if target is None:
            return Response({"detail": "User not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = UpdateUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        current_role = get_user_role(target)
        new_role = data.get("role", current_role)
        new_active = data.get("is_active", target.is_active)

        if target.id == request.user.id and (
            new_role != UserProfile.ROLE_ADMIN or not new_active
        ):
            return Response(
                {"detail": "You cannot remove your own admin access."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (
            current_role == UserProfile.ROLE_ADMIN
            and (new_role != UserProfile.ROLE_ADMIN or not new_active)
            and self._active_admin_count(exclude_user_id=target.id) == 0
        ):
            return Response(
                {"detail": "At least one active admin account must remain."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            if "role" in data:
                UserProfile.objects.update_or_create(
                    user=target, defaults={"role": new_role}
                )
            if "is_active" in data:
                target.is_active = new_active
                target.save(update_fields=["is_active"])
                if not new_active:
                    Token.objects.filter(user=target).delete()

        target.refresh_from_db()
        return Response(UserAccountSerializer(target).data)

    def delete(self, request, pk: int):
        target = self._get_target(pk)
        if target is None:
            return Response({"detail": "User not found."}, status=status.HTTP_404_NOT_FOUND)

        if target.id == request.user.id:
            return Response(
                {"detail": "You cannot delete your own active admin account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (
            get_user_role(target) == UserProfile.ROLE_ADMIN
            and self._active_admin_count(exclude_user_id=target.id) == 0
        ):
            return Response(
                {"detail": "At least one active admin account must remain."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        Token.objects.filter(user=target).delete()
        target.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserResetPasswordView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk: int):
        try:
            target = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({"detail": "User not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        target.set_password(serializer.validated_data["password"])
        target.save(update_fields=["password"])
        Token.objects.filter(user=target).delete()
        return Response(
            {"detail": f"Password updated for '{target.username}'."},
            status=status.HTTP_200_OK,
        )
