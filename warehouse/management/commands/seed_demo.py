import os
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from warehouse.models import (
    DailyOccupancyHistory,
    Location,
    Pallet,
    Shuttle,
    UserProfile,
)

User = get_user_model()

SAMPLE_PALLETS = [
    ("PLT-1001", "BC-89010001", "M12 Hex Bolts (Case)", 240, "B1"),
    ("PLT-1002", "BC-89010002", "24V Servo Drives", 18, "D1"),
    ("PLT-1003", "BC-89010003", "Corrugated Cartons 40x30", 120, "A2"),
    ("PLT-1004", "BC-89010004", "Pneumatic Valves 1/2in", 64, "C2"),
    ("PLT-1005", "BC-89010005", "Industrial Barcode Labels", 300, "E3"),
    ("PLT-1006", "BC-89010006", "Copper Busbar 10mm", 45, "B4"),
    ("PLT-1007", "BC-89010007", "Thermal Transfer Ribbons", 96, "D4"),
    ("PLT-1008", "BC-89010008", "Safety Gloves (L)", 180, "C5"),
]

# Deterministic 6-day prior occupancy history (out of 24 storage bays)
PRIOR_SIX_DAY_OCCUPIED = [10, 12, 11, 14, 13, 9]


class Command(BaseCommand):
    help = (
        "Idempotently seed warehouse grid, shuttle, 7-day sample history, "
        "initial sample pallets (only when warehouse is unseeded), and demo users."
    )

    def handle(self, *args, **options):
        with transaction.atomic():
            self._ensure_locations()
            self._ensure_shuttle()
            self._ensure_demo_users()
            self._ensure_initial_pallets_and_history()

        self.stdout.write(self.style.SUCCESS("Warehouse demo setup completed."))

    def _ensure_locations(self):
        for row in Location.ROWS:
            for col in Location.COLUMNS:
                code = f"{col}{row}"
                Location.objects.get_or_create(
                    code=code,
                    defaults={
                        "column": col,
                        "row": row,
                        "is_transfer_point": (code == Location.TRANSFER_CODE),
                    },
                )

    def _ensure_shuttle(self):
        if not Shuttle.objects.exists():
            Shuttle.objects.create(
                identifier="SH-01",
                status="READY",
                battery_percentage=88,
            )

    def _ensure_demo_users(self):
        specs = [
            (
                UserProfile.ROLE_ADMIN,
                "EVAL_ADMIN_USERNAME",
                "EVAL_ADMIN_PASSWORD",
                "demo_admin",
                True,
            ),
            (
                UserProfile.ROLE_AUDITOR,
                "EVAL_AUDITOR_USERNAME",
                "EVAL_AUDITOR_PASSWORD",
                "demo_auditor",
                False,
            ),
            (
                UserProfile.ROLE_TECHNICIAN,
                "EVAL_TECHNICIAN_USERNAME",
                "EVAL_TECHNICIAN_PASSWORD",
                "demo_technician",
                False,
            ),
        ]

        for role, user_env, pass_env, default_username, is_staff in specs:
            username = os.environ.get(user_env, default_username).strip()
            password = os.environ.get(pass_env, "")

            if not username:
                raise CommandError(f"{user_env} must not be blank.")

            user = User.objects.filter(username=username).first()
            if user is None:
                if not password:
                    raise CommandError(
                        f"{pass_env} must be set to create demo user '{username}'."
                    )
                user = User.objects.create_user(
                    username=username,
                    password=password,
                    is_active=True,
                    is_staff=is_staff,
                )
            else:
                updated_fields = []
                if not user.is_active:
                    user.is_active = True
                    updated_fields.append("is_active")
                if is_staff and not user.is_staff:
                    user.is_staff = True
                    updated_fields.append("is_staff")
                if password:
                    user.set_password(password)
                    updated_fields.append("password")
                if updated_fields:
                    user.save(update_fields=updated_fields)

            UserProfile.objects.update_or_create(user=user, defaults={"role": role})

    def _ensure_initial_pallets_and_history(self):
        today = timezone.localdate()

        # Seed sample pallets only on an unseeded warehouse so repeated setup
        # never destroys or duplicates active stock.
        if (
            Pallet.objects.count() == 0
            and DailyOccupancyHistory.objects.count() == 0
        ):
            for pallet_number, barcode, item_name, quantity, loc_code in SAMPLE_PALLETS:
                location = Location.objects.get(code=loc_code)
                Pallet.objects.create(
                    pallet_number=pallet_number,
                    barcode=barcode,
                    item_name=item_name,
                    quantity=quantity,
                    location=location,
                )

        # Ensure the preceding 6 days exist in history without overwriting user runs.
        for idx, occ_count in enumerate(PRIOR_SIX_DAY_OCCUPIED):
            day = today - timedelta(days=6 - idx)
            DailyOccupancyHistory.objects.get_or_create(
                date=day,
                defaults={
                    "occupied_count": occ_count,
                    "free_count": 24 - occ_count,
                    "is_sample": True,
                },
            )

        occupied_now = Pallet.objects.count()
        DailyOccupancyHistory.objects.update_or_create(
            date=today,
            defaults={
                "occupied_count": occupied_now,
                "free_count": max(0, 24 - occupied_now),
                "is_sample": False,
            },
        )
