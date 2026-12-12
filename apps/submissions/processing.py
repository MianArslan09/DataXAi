"""Fixed processing inputs and failure codes (api-10a-v1 §7.1 and §7.5).

The profile and version are exactly those of the owner-verified Gate 4 demo
ingestion (scripts/run_presentation_ingestion.py); a test pins the profile to it.
"""

from etl.transforms.date_contract import SourceDateProfile

TRANSFORMATION_VERSION = "interpretation-v2"
BATCH_SIZE = 50_000

PROFILES = {
    "pk-presentation": SourceDateProfile(
        name="pk-presentation",
        date_order="DMY",
        timezone="Asia/Karachi",
        provenance=(
            "Synthetic presentation data (docs/presentation-dataset-spec.md). Invoice times were "
            "generated as Pakistan Standard Time (UTC+05:00, no daylight saving). This is a "
            "stated design assumption, not an observation."
        ),
    ),
}

CONTENT = "CONTENT"
CONFIGURATION = "CONFIGURATION"
INTEGRITY = "INTEGRITY"
TRANSIENT = "TRANSIENT"
INTERNAL = "INTERNAL"

# code -> (category, retryable, fixed message). Raw exception text never leaves the logs.
FAILURES = {
    "missing_columns": (
        CONTENT,
        False,
        "The file is missing one or more required columns.",
    ),
    "malformed_source": (
        CONTENT,
        False,
        "The file could not be read as a valid CSV or Excel workbook.",
    ),
    "ambiguous_columns": (
        CONTENT,
        False,
        "The file has more than one column for the same field.",
    ),
    "type_conversion_error": (
        CONTENT,
        False,
        "A value in the file could not be converted to its expected type.",
    ),
    "etl_not_activated": (
        CONFIGURATION,
        False,
        "Processing is not activated on this server yet.",
    ),
    "upload_missing": (
        CONFIGURATION,
        False,
        "The uploaded file could not be found on the server.",
    ),
    "upload_changed": (
        CONFIGURATION,
        False,
        "The uploaded file changed after it was received.",
    ),
    "snapshot_unavailable": (
        CONFIGURATION,
        False,
        "The server could not keep a safe copy of the file for processing.",
    ),
    "staging_integrity_error": (
        INTEGRITY,
        False,
        "A data integrity check failed while the file was being stored.",
    ),
    "attempt_integrity_error": (
        INTEGRITY,
        False,
        "A data integrity check failed while the file was being interpreted.",
    ),
    "serialization_error": (
        INTEGRITY,
        False,
        "A batch of the file could not be stored faithfully.",
    ),
    "staging_conflict": (
        INTEGRITY,
        False,
        "Stored data for this file conflicts with what was read.",
    ),
    "staging_ingestion_error": (
        INTEGRITY,
        False,
        "The processing record for this file is not in a usable state.",
    ),
    "attempt_registration_error": (
        INTEGRITY,
        False,
        "The interpretation step for this file could not be registered.",
    ),
    "attempt_failed": (
        INTEGRITY,
        False,
        "A batch of the file could not be interpreted.",
    ),
    "receipt_missing": (
        INTEGRITY,
        False,
        "Processing finished without a sealed receipt.",
    ),
    "attempt_conflict": (
        TRANSIENT,
        True,
        "Another process was working on this file at the same time.",
    ),
    "database_unavailable": (
        TRANSIENT,
        True,
        "The database was unavailable during processing.",
    ),
    "worker_lost": (
        TRANSIENT,
        True,
        "The worker stopped responding before processing finished.",
    ),
    "internal_error": (
        INTERNAL,
        False,
        "An unexpected error stopped processing.",
    ),
}


def failure(code):
    """(code, category, retryable, message); an unknown code is reported as internal_error."""
    if code not in FAILURES:
        code = "internal_error"
    category, retryable, message = FAILURES[code]
    return code, category, retryable, message
