"""Role-based DRF permission classes."""
from rest_framework.permissions import BasePermission


def has_role(user, role):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if role == "admin":
        return user.is_staff or user.role == "admin"
    return user.role == role


class IsStudent(BasePermission):
    message = "This action is only available to student accounts."

    def has_permission(self, request, view):
        return has_role(request.user, "student") and hasattr(request.user, "student_profile")


class IsCompany(BasePermission):
    message = "This action is only available to company accounts."

    def has_permission(self, request, view):
        return has_role(request.user, "company") and hasattr(request.user, "company_profile")


class IsPlatformAdmin(BasePermission):
    message = "Admin access required."

    def has_permission(self, request, view):
        return has_role(request.user, "admin")
