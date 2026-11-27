import os
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from warehouse.models import DailyOccupancyHistory, Location, Pallet, Shuttle, UserProfile

User = get_user_model()


class WarehouseApiTests(TestCase):
    def setUp(self):
        os.environ["EVAL_ADMIN_USERNAME"] = "test_admin"
        os.environ["EVAL_ADMIN_PASSWORD"] = "AdminPass1234!"
        os.environ["EVAL_AUDITOR_USERNAME"] = "test_auditor"
        os.environ["EVAL_AUDITOR_PASSWORD"] = "AuditorPass1234!"
        os.environ["EVAL_TECHNICIAN_USERNAME"] = "test_tech"
        os.environ["EVAL_TECHNICIAN_PASSWORD"] = "TechPass1234!"
        call_command("seed_demo")
        self.client = APIClient()

    def _auth_as(self, username: str, password: str):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": username, "password": password},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {resp.data['token']}")
        return resp.data

    def test_health_endpoint_unauthenticated(self):
        resp = self.client.get("/health/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "ok")

    def test_seed_demo_is_idempotent(self):
        initial_pallets = Pallet.objects.count()
        self.assertEqual(Location.objects.count(), 25)
        self.assertEqual(Location.objects.filter(is_transfer_point=True).count(), 1)
        self.assertEqual(Shuttle.objects.count(), 1)
        self.assertEqual(initial_pallets, 8)

        # Modify stock and re-run seed_demo: should not duplicate users or wipe active changes
        Pallet.objects.filter(location__code="B1").delete()
        call_command("seed_demo")
        self.assertEqual(User.objects.filter(username="test_admin").count(), 1)
        self.assertEqual(Pallet.objects.count(), initial_pallets - 1)

    def test_role_permissions_enforced_on_backend(self):
        # Auditor: read-only, can view map, shuttle, auditor dashboard; blocked from load/unload/users
        self._auth_as("test_auditor", "AuditorPass1234!")
        self.assertEqual(self.client.get("/api/warehouse/map/").status_code, 200)
        self.assertEqual(self.client.get("/api/shuttle/").status_code, 200)
        self.assertEqual(self.client.get("/api/auditor/dashboard/").status_code, 200)
        self.assertEqual(self.client.get("/api/users/").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/warehouse/load/",
                {
                    "pallet_number": "PLT-9999",
                    "barcode": "BC-9999",
                    "item_name": "Test Item",
                    "quantity": 5,
                    "location_code": "C1",
                },
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/warehouse/unload/", {"location_code": "B1"}, format="json"
            ).status_code,
            403,
        )

        # Technician: can load/unload, view map & shuttle; blocked from auditor dashboard & users
        self._auth_as("test_tech", "TechPass1234!")
        self.assertEqual(self.client.get("/api/warehouse/map/").status_code, 200)
        self.assertEqual(self.client.get("/api/shuttle/").status_code, 200)
        self.assertEqual(self.client.get("/api/auditor/dashboard/").status_code, 403)
        self.assertEqual(self.client.get("/api/users/").status_code, 403)

    def test_load_and_unload_workflow_and_validation(self):
        self._auth_as("test_tech", "TechPass1234!")

        # Cannot load to A1 transfer point
        bad_a1 = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-2001",
                "barcode": "BC-2001",
                "item_name": "Widgets",
                "quantity": 10,
                "location_code": "A1",
            },
            format="json",
        )
        self.assertEqual(bad_a1.status_code, status.HTTP_400_BAD_REQUEST)

        # Cannot load to occupied bay B1
        bad_occ = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-2001",
                "barcode": "BC-2001",
                "item_name": "Widgets",
                "quantity": 10,
                "location_code": "B1",
            },
            format="json",
        )
        self.assertEqual(bad_occ.status_code, status.HTTP_409_CONFLICT)

        # Valid load into free bay C1
        ok_load = self.client.post(
            "/api/warehouse/load/",
            {
                "pallet_number": "PLT-2001",
                "barcode": "BC-2001",
                "item_name": "Precision Bearings",
                "quantity": 40,
                "location_code": "C1",
            },
            format="json",
        )
        self.assertEqual(ok_load.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Pallet.objects.filter(location__code="C1").exists())

        # Today's occupancy snapshot reflects 9 occupied
        today_snap = DailyOccupancyHistory.objects.get(date=timezone.localdate())
        self.assertEqual(today_snap.occupied_count, 9)
        self.assertEqual(today_snap.free_count, 15)

        # Unload C1
        ok_unload = self.client.post(
            "/api/warehouse/unload/", {"location_code": "C1"}, format="json"
        )
        self.assertEqual(ok_unload.status_code, status.HTTP_200_OK)
        self.assertFalse(Pallet.objects.filter(location__code="C1").exists())

        # Unloading empty C1 again yields 409
        repeat_unload = self.client.post(
            "/api/warehouse/unload/", {"location_code": "C1"}, format="json"
        )
        self.assertEqual(repeat_unload.status_code, status.HTTP_409_CONFLICT)

    def test_admin_user_management(self):
        self._auth_as("test_admin", "AdminPass1234!")

        create_resp = self.client.post(
            "/api/users/",
            {
                "username": "new_tech",
                "password": "StrongPassword99!",
                "role": UserProfile.ROLE_TECHNICIAN,
            },
            format="json",
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        user_id = create_resp.data["id"]

        # Reassign role to auditor
        patch_resp = self.client.patch(
            f"/api/users/{user_id}/",
            {"role": UserProfile.ROLE_AUDITOR},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.data["role"], UserProfile.ROLE_AUDITOR)

        # Reset password
        reset_resp = self.client.post(
            f"/api/users/{user_id}/reset-password/",
            {"password": "ResetPassword99!"},
            format="json",
        )
        self.assertEqual(reset_resp.status_code, status.HTTP_200_OK)

        # Delete user access
        del_resp = self.client.delete(f"/api/users/{user_id}/")
        self.assertEqual(del_resp.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(User.objects.filter(id=user_id).exists())
