"""Who may use validation on the website (validation-api-v1 §2, owner decision 2026-12-24).

- Start a validation and read the flagged rows: Manager only.
- Read the status and the counts: Manager and Admin.
- The Seller has no access in this version.
"""

from rest_framework.permissions import BasePermission

from submissions.permissions import ADMIN, MANAGER


def _role(request):
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and user.is_active):
        return None
    return getattr(user, "role", None)


class IsValidationManager(BasePermission):
    message = "Your role does not have access to this action."

    def has_permission(self, request, view):
        return _role(request) == MANAGER


class CanReadValidation(BasePermission):
    message = "Your role does not have access to this action."

    def has_permission(self, request, view):
        return _role(request) in (MANAGER, ADMIN)
