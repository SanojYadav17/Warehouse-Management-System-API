from rest_framework.permissions import BasePermission
from warehouse.models import UserProfile


def get_user_role(user) -> str | None:
    if not user or not user.is_authenticated or not user.is_active:
        return None
    profile = getattr(user, "profile", None)
    if profile is not None:
        return profile.role
    if user.is_superuser:
        return UserProfile.ROLE_ADMIN
    return None


class HasWarehouseRole(BasePermission):
    allowed_roles: tuple[str, ...] = ()

    def has_permission(self, request, view) -> bool:
        role = get_user_role(request.user)
        return role in self.allowed_roles


class IsAdminRole(HasWarehouseRole):
    allowed_roles = (UserProfile.ROLE_ADMIN,)


class IsAuditorOrAdmin(HasWarehouseRole):
    allowed_roles = (UserProfile.ROLE_AUDITOR, UserProfile.ROLE_ADMIN)


class IsTechnicianOrAdmin(HasWarehouseRole):
    allowed_roles = (UserProfile.ROLE_TECHNICIAN, UserProfile.ROLE_ADMIN)
