"""Gate B3: fixed processing inputs and the failure table (api-10a-v1 §7.1, §7.5)."""

from scripts import run_presentation_ingestion as verified_run

from submissions.processing import BATCH_SIZE, FAILURES, PROFILES, TRANSFORMATION_VERSION, failure

CONTRACT_TABLE = {
    "CONTENT": (
        False,
        {
            "missing_columns",
            "malformed_source",
            "ambiguous_columns",
            "type_conversion_error",
            # Import mapping S1.2: a file that does not match its confirmed mapping.
            "mapping_mismatch",
            "order_id_prefix_c",
        },
    ),
    "CONFIGURATION": (
        False,
        {"etl_not_activated", "upload_missing", "upload_changed", "snapshot_unavailable"},
    ),
    "INTEGRITY": (
        False,
        {
            "staging_integrity_error",
            "attempt_integrity_error",
            "serialization_error",
            "staging_conflict",
            "staging_ingestion_error",
            "attempt_registration_error",
            "attempt_failed",
            "receipt_missing",
        },
    ),
    "TRANSIENT": (True, {"attempt_conflict", "database_unavailable", "worker_lost"}),
    "INTERNAL": (False, {"internal_error"}),
}


def test_the_inputs_are_those_of_the_verified_demo_ingestion():
    assert PROFILES["pk-presentation"] == verified_run.PROFILE
    assert TRANSFORMATION_VERSION == verified_run.VERSION
    assert BATCH_SIZE == verified_run.BATCH_SIZE


def test_the_failure_table_matches_the_contract():
    expected = {
        code: (category, retryable)
        for category, (retryable, codes) in CONTRACT_TABLE.items()
        for code in codes
    }
    assert {code: (c, r) for code, (c, r, _) in FAILURES.items()} == expected
    assert all(message.endswith(".") for _, _, message in FAILURES.values())


def test_an_unknown_code_is_reported_as_internal():
    assert failure("something_else")[:3] == ("internal_error", "INTERNAL", False)
    assert failure("worker_lost")[:3] == ("worker_lost", "TRANSIENT", True)
