from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class UserProfile(models.Model):
    ROLE_ADMIN = "admin"
    ROLE_AUDITOR = "auditor"
    ROLE_TECHNICIAN = "technician"

    ROLE_CHOICES = [
        (ROLE_ADMIN, "Admin"),
        (ROLE_AUDITOR, "Auditor"),
        (ROLE_TECHNICIAN, "Technician"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_TECHNICIAN)

    def __str__(self) -> str:
        return f"{self.user.username} ({self.role})"


class Location(models.Model):
    COLUMNS = ["A", "B", "C", "D", "E"]
    ROWS = [1, 2, 3, 4, 5]
    TRANSFER_CODE = "A1"

    code = models.CharField(max_length=2, unique=True)
    column = models.CharField(max_length=1)
    row = models.PositiveSmallIntegerField()
    is_transfer_point = models.BooleanField(default=False)

    class Meta:
        ordering = ["row", "column"]

    def __str__(self) -> str:
        return f"{self.code} ({'Transfer' if self.is_transfer_point else 'Storage'})"


class Pallet(models.Model):
    pallet_number = models.CharField(max_length=64, unique=True)
    barcode = models.CharField(max_length=64, unique=True)
    item_name = models.CharField(max_length=150)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    location = models.OneToOneField(
        Location,
        on_delete=models.PROTECT,
        related_name="pallet",
    )
    loaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loaded_pallets",
    )
    loaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["location__row", "location__column"]

    def __str__(self) -> str:
        return f"{self.pallet_number} @ {self.location.code}"


class Shuttle(models.Model):
    identifier = models.CharField(max_length=32, unique=True)
    status = models.CharField(max_length=32, default="READY")
    battery_percentage = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        default=100,
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.identifier} ({self.status}, {self.battery_percentage}%)"


class DailyOccupancyHistory(models.Model):
    date = models.DateField(unique=True)
    occupied_count = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(24)]
    )
    free_count = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(24)]
    )
    is_sample = models.BooleanField(default=False)

    class Meta:
        ordering = ["date"]

    def __str__(self) -> str:
        return f"{self.date}: {self.occupied_count}/24 occupied"
