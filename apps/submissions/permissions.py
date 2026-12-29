"""Role rules for submissions and executions (api-10a-v1 §2, owner decision R-B).

R-B is a recorded project-level exception (docs/backend-api-integration.md §2.1):
for these two write actions the thesis roles apply exactly, so the Admin
superset rule of core.permissions.HasRole does NOT apply here.

- Upload a file: Seller (`business_analyst`) only.
- Start processing: Manager (`data_engineer`) only (thesis NFR-13, UC-04).
- Read submissions, executions and receipts: Seller (own only), Manager and
  Admin (all). Objects outside the reader's scope are reported as not found.

Import mapping (S1.2) follows the same rule: the Seller creates import sources and
previews and confirms the mapping of their own submissions; the Manager approves by
starting processing; the Manager and Admin read everything.

core.permissions is left unchanged; every other part of the project keeps the
Admin superset rule.
"""

from rest_framework.permissions import BasePermission

SELLER = "business_analyst"
MANAGER = "data_engineer"
ADMIN = "admin"
READER_ROLES = (SELLER, MANAGER, ADMIN)


def _role(request):
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and user.is_active):
        return None
    return getattr(user, "role", None)


class _ExactRole(BasePermission):
    """Allows exactly one role; deliberately no Admin superset."""

    required_role = None
    message = "Your role does not have access to this action."

    def has_permission(self, request, view):
        return _role(request) == self.required_role


class CanUploadSubmission(_ExactRole):
    """Seller only (R-B)."""

    required_role = SELLER


class CanMapSubmission(_ExactRole):
    """Seller only (R-B): create import sources, preview and confirm mappings."""

    required_role = SELLER


class CanStartProcessing(_ExactRole):
    """Manager only (R-B, thesis NFR-13)."""

    required_role = MANAGER


class CanReadSubmissions(BasePermission):
    """Seller, Manager or Admin; the queryset scope decides which records."""

    message = "Your role does not have access to this action."

    def has_permission(self, request, view):
        return _role(request) in READER_ROLES


def visible_submissions(queryset, user):
    """Restrict a Submission queryset to what `user` may read.

    Seller: only their own submissions. Manager and Admin: all of them (single
    business). Anyone else: none.
    """
    role = getattr(user, "role", None)
    if not (getattr(user, "is_authenticated", False) and getattr(user, "is_active", False)):
        return queryset.none()
    if role == SELLER:
        return queryset.filter(submitted_by=user)
    if role in (MANAGER, ADMIN):
        return queryset
    return queryset.none()


def visible_executions(queryset, user):
    """Restrict an Execution queryset by the same rule, through its submission."""
    role = getattr(user, "role", None)
    if not (getattr(user, "is_authenticated", False) and getattr(user, "is_active", False)):
        return queryset.none()
    if role == SELLER:
        return queryset.filter(submission__submitted_by=user)
    if role in (MANAGER, ADMIN):
        return queryset
    return queryset.none()
