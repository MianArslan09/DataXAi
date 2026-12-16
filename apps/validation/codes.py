"""Fixed vocabularies of the Validation Engine (Volume 5 SRS Draft 5, §4, §5, §8.4).

Every code here is stored in the database or returned to callers, so a value
never changes meaning once released. New codes are added, never renamed.
"""

from django.db import models


class RunStatus(models.TextChoices):
    RUNNING = "RUNNING", "Running"
    COMPLETE = "COMPLETE", "Complete"
    FAILED = "FAILED", "Failed"


class RefusalCode(models.TextChoices):
    """Prerequisite problems found before a run exists (SRS §8.4). Nothing is written."""

    INGESTION_NOT_COMPLETE = "INGESTION_NOT_COMPLETE", "Ingestion not complete"
    SOURCE_NOT_SUPPORTED = "SOURCE_NOT_SUPPORTED", "Source not supported"
    TRANSFORMATION_VERSION_NOT_SUPPORTED = (
        "TRANSFORMATION_VERSION_NOT_SUPPORTED",
        "Transformation version not supported",
    )
    PROFILE_NOT_REGISTERED = "PROFILE_NOT_REGISTERED", "Profile not registered"
    LIST_NOT_FOR_PROFILE = "LIST_NOT_FOR_PROFILE", "List not for profile"
    LIST_VERSION_NOT_PERMITTED = "LIST_VERSION_NOT_PERMITTED", "List version not permitted"
    UNKNOWN_VERSION = "UNKNOWN_VERSION", "Unknown version"


class FailureCode(models.TextChoices):
    """Problems found while a run reads rows (SRS §8.4). The run is kept as FAILED."""

    EVIDENCE_SCHEMA_UNEXPECTED = "EVIDENCE_SCHEMA_UNEXPECTED", "Evidence schema unexpected"
    HANDOFF_RECONCILIATION_FAILED = (
        "HANDOFF_RECONCILIATION_FAILED",
        "Hand-off reconciliation failed",
    )
    REGISTRY_DIGEST_CHANGED = "REGISTRY_DIGEST_CHANGED", "Registry digest changed"
    LEASE_EXPIRED = "LEASE_EXPIRED", "Lease expired"
    INTERNAL_ERROR = "INTERNAL_ERROR", "Internal error"


class CheckCode(models.TextChoices):
    """Row checks R01–R06 and the possible-duplicate check R07 (SRS §5.1, §5.4)."""

    VALUE_UNREADABLE = "VALUE_UNREADABLE", "R01 Value unreadable"
    DATE_UNRESOLVED = "DATE_UNRESOLVED", "R02 Date unresolved"
    INVOICE_NUMBER_REQUIRED = "INVOICE_NUMBER_REQUIRED", "R03 Invoice number required"
    REQUIRED_VALUE_MISSING = "REQUIRED_VALUE_MISSING", "R04 Required value missing"
    UNIT_PRICE_NEGATIVE = "UNIT_PRICE_NEGATIVE", "R05 Unit price negative"
    SIGN_CONFLICT_UNEXPLAINED = "SIGN_CONFLICT_UNEXPLAINED", "R06 Sign conflict unexplained"
    POSSIBLE_DUPLICATE = "POSSIBLE_DUPLICATE", "R07 Possible duplicate"


class CheckStatus(models.TextChoices):
    """Stored row check results. PASSED is never stored; it follows from the counts."""

    FLAGGED = "FLAGGED", "Flagged"
    NOT_ASSESSED = "NOT_ASSESSED", "Not assessed"
    POSSIBLE_DUPLICATE = "POSSIBLE_DUPLICATE", "Possible duplicate"


class DuplicateBasis(models.TextChoices):
    CONFIRMED = "CONFIRMED", "Confirmed"
    NOT_CONFIRMED = "NOT_CONFIRMED", "Not confirmed"


class HoldCode(models.TextChoices):
    HELD_TYPE_UNRESOLVED = "HELD_TYPE_UNRESOLVED", "Held: type unresolved"
    HELD_DATE_UNRESOLVED = "HELD_DATE_UNRESOLVED", "Held: date unresolved"
    HELD_INVOICE_MISSING = "HELD_INVOICE_MISSING", "Held: invoice missing"
    HELD_VALUE_MISSING = "HELD_VALUE_MISSING", "Held: value missing"
    HELD_PRICE_NEGATIVE = "HELD_PRICE_NEGATIVE", "Held: price negative"
    HELD_TIMEZONE_UNKNOWN = "HELD_TIMEZONE_UNKNOWN", "Held: timezone unknown"


class ClassificationCode(models.TextChoices):
    EXCLUDED_NON_PRODUCT = "EXCLUDED_NON_PRODUCT", "X01 Non-product"
    EXCLUDED_UNIDENTIFIED_CUSTOMER = "EXCLUDED_UNIDENTIFIED_CUSTOMER", "X02 Unidentified customer"


class DatasetCheckCode(models.TextChoices):
    RECONCILIATION = "DS01", "DS01 Reconciliation"
    BLANK_CUSTOMER_SHARE = "DS02", "DS02 Blank-customer share"
    FAULT_RATE = "DS03", "DS03 Fault rate per check"


class DatasetCheckStatus(models.TextChoices):
    PASSED = "PASSED", "Passed"
    WARNING = "WARNING", "Warning"
    FAILED = "FAILED", "Failed"
    NOT_ASSESSED = "NOT_ASSESSED", "Not assessed"
