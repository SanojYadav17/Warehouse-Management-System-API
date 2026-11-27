from django.urls import path
from warehouse.views import (
    AuditorDashboardView,
    LoadPalletView,
    LoginView,
    LogoutView,
    MeView,
    ShuttleStatusView,
    UnloadPalletView,
    UserDetailView,
    UserListCreateView,
    UserResetPasswordView,
    WarehouseMapView,
)

urlpatterns = [
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", MeView.as_view(), name="auth-me"),
    path("warehouse/map/", WarehouseMapView.as_view(), name="warehouse-map"),
    path("warehouse/load/", LoadPalletView.as_view(), name="warehouse-load"),
    path("warehouse/unload/", UnloadPalletView.as_view(), name="warehouse-unload"),
    path("shuttle/", ShuttleStatusView.as_view(), name="shuttle-status"),
    path("auditor/dashboard/", AuditorDashboardView.as_view(), name="auditor-dashboard"),
    path("users/", UserListCreateView.as_view(), name="user-list-create"),
    path("users/<int:pk>/", UserDetailView.as_view(), name="user-detail"),
    path(
        "users/<int:pk>/reset-password/",
        UserResetPasswordView.as_view(),
        name="user-reset-password",
    ),
]
