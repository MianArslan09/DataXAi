"""Shared receipt and error checks for the owner-run Gate 5.5 scripts."""

from scripts.verify_bound_completion import BATCHES, ROWS, SHA, SIZE, WORKBOOK
from scripts.verify_staging_real_data import VerificationError

# isort: split
from validation import registries
from validation.codes import RefusalCode
from validation.exceptions import ValidationRefused

VERSION = "interpretation-v2"
UCI_PROFILE = ("uci-online-retail-ii", 2)
DEMO_PROFILE = ("pk-presentation", 1)


def profile_matches(configuration, profile):
    """Read the sealed fields through the registry. Reject extra or ambiguous fields."""
    if (
        type(configuration) is not dict
        or configuration.keys() != {"schema", "date_profile"}
        or configuration["schema"] != "interpretation-config-v1"
    ):
        return False
    entries = registries.profiles_matching(configuration["date_profile"])
    return len(entries) == 1 and entries[0] == registries.SOURCE_PROFILES[profile]


def all_sheets(recipe):
    return type(recipe) is dict and "sheets" in recipe and recipe["sheets"] is None


def uci_binding_matches(proof):
    """Shared by the pre-seal retry guard and the post-seal read-only verifier."""
    return (
        proof.snapshot_sha256 == SHA
        and proof.source_reference == WORKBOOK
        and proof.source_kind == "EXCEL"
        and proof.expected_rows == ROWS
        and proof.expected_batches == BATCHES
        and proof.batch_size == SIZE
        and proof.transformation_version == VERSION
        and all_sheets(proof.parser_recipe)
        and profile_matches(proof.configuration, UCI_PROFILE)
    )


def receipt_matches(proof, rows, batches):
    """Require agreement between the completed ingestion and its sealed receipt."""
    return (
        proof is not None
        and proof.sealed_at is not None
        and bool(proof.receipt_digest)
        and proof.ingestion.status == "COMPLETE"
        and proof.ingestion.source_kind == proof.source_kind
        and proof.ingestion.source_reference == proof.source_reference
        and proof.ingestion.final_row_count == proof.source_rows == proof.staged_rows == rows
        and proof.ingestion.final_batch_count == proof.source_batches == proof.staged_batches
        and proof.staged_batches == proof.successful_batches == batches
        and proof.expected_rows == rows
        and proof.expected_batches == batches
        and proof.safe_rows is not None
        and proof.unresolved_rows is not None
        and proof.safe_rows + proof.unresolved_rows == rows
    )


# Only controlled reason codes may be copied from exceptions. Uppercase text alone
# is not evidence of safety. Even a truncated conversion message can contain a cell.
_REASONS = frozenset(
    {
        "BATCH_LAYOUT_MISMATCH",
        "CUSTOMER_COLUMN_MISSING",
        "DATABASE_IDENTITY_MISMATCH",
        "ETL_SNAPSHOT_ROOT_REQUIRED",
        "FILE_ROWS_DIFFER",
        "FORBIDDEN_DATABASE",
        "GX_UNAVAILABLE",
        "GX_VERSION_MISMATCH",
        "INGESTION_BOUND_DIFFERENTLY",
        "INGESTION_EXISTS",
        "INGESTION_FILE_DIFFERS",
        "INGESTION_NOT_SEALED",
        "INPUT_DIGEST_MISMATCH",
        "INPUT_MISSING",
        "LIST_VERSION_UNKNOWN",
        "MANIFEST_CODE_UNKNOWN",
        "MANIFEST_CSV_LINE_MISMATCH",
        "MANIFEST_DIGEST_MISMATCH",
        "MANIFEST_REFERENCE_MISMATCH",
        "MANIFEST_REFERENCE_UNEXPECTED",
        "MANIFEST_ROW_OUTSIDE_FILE",
        "MANIFEST_ROW_OUTSIDE_SHEET",
        "MANIFEST_SHEET_COORDINATES_MISMATCH",
        "MANIFEST_SHEET_UNKNOWN",
        "MANIFEST_TWO_EVENTS_ON_ONE_ROW",
        "NOT_THE_FRESH_UCI_INGESTION",
        "OUTER_TRANSACTION_FORBIDDEN",
        "POSTGRES_REQUIRED",
        "R07_MODE_INVALID",
        "R07_PROFILE_INCOMPLETE",
        "R07_REPLAY_MISMATCH",
        "R07_RUN_NOT_FOUND",
        "R07_TRACING_ALREADY_ACTIVE",
        "SHEETS_DIFFER",
        "UNSAFE_TARGET",
        "UNSUPPORTED_LAYOUT",
        "WRITE_AUTHORIZATION_REQUIRED",
    }
)


def failure_reason(exc):
    if isinstance(exc, ValidationRefused) and isinstance(exc.code, RefusalCode):
        return exc.code.value
    if type(exc) in (ValueError, VerificationError) and len(exc.args) == 1:
        code = exc.args[0]
        if type(code) is str and code in _REASONS:
            return code
    return ""


def record_failure(report, exc):
    """Discard partial output. Never serialize arbitrary exception classes or messages."""
    schema = report["schema"]
    reason = failure_reason(exc)
    report.clear()
    report.update(
        schema=schema,
        status="FAILED",
        failure_type="VerificationError" if reason else "InternalError",
        failure=reason or "VERIFICATION_FAILED",
    )
