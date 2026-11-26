from rest_framework.permissions import BasePermission


class IsAdminExpert(BasePermission):
    """Only admin/expert accounts may review outcomes and label scans."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role == user.Role.ADMIN)
