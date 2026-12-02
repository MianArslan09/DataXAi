"""Persist interpretation outcomes, not transformed records (Volume 4.4.5).

Configuration identity is SHA-256 of UTF-8 JSON, sorted keys, compact separators,
ensure_ascii=False and allow_nan=False. Logical identity remains (batch, attempt_key).
Only the selected attempt is locked; registration handles its named unique-key race
inside a savepoint. All operations use the application PostgreSQL connection.

Completion consumes an already computed result, never executes transformations.
It verifies represented provenance/accounting, not semantic correctness. Results
contain no ingestion UUID: indistinguishable source metadata cannot prove which
ingestion a caller originally used. Original IDs are always resolved from the
selected attempt. One batch is materialized; this is not constant-memory processing.
An enclosing transaction controls ultimate durability, including outer rollback.

Volume 4.9 Gate 4: versions in ROW_CONVERSION_VERSIONS store
interpretation-outcome-v2 evidence, which adds per-field conversion issues; every
other version keeps date-outcome-v1 exactly. A row-conversion version must be
activated once per database (activate_version) and is then guarded on every run
(activation_time, require_activated_attempt), including inside complete_attempt, the
one place a ledger is written. See docs/etl-row-conversion-outcomes.md.
"""

import hashlib
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID

import pandas as pd
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import DEFAULT_DB_ALIAS, IntegrityError, connections, transaction
from django.utils import timezone

from etl.attempt_claims import ClaimToken, _validate_claim_state, _verify_claim
from etl.attempt_config import _CREDENTIAL as _CREDENTIAL
from etl.attempt_config import _IDENTIFIER as _IDENTIFIER
from etl.attempt_config import _configuration as _configuration
from etl.attempt_config import _hash as _hash
from etl.attempt_config import _identifier as _identifier
from etl.attempt_config import _require as _require
from etl.attempt_config import _stored_profile as _stored_profile
from etl.attempt_config import _text as _text
from etl.exceptions import (
    AttemptConflictError,
    AttemptIntegrityError,
    AttemptRegistrationError,
    ETLError,
    SerializationError,
    StagingBatchNotFoundError,
    StagingIntegrityError,
)
from etl.models import (
    IngestionCompletionProof,
    StagingBatch,
    StagingRecord,
    TransformationAttempt,
    TransformationRecordResult,
    validate_failure_diagnostics,
)
from etl.serialization import _index as _ser_index
from etl.serialization import _scalar as _ser_scalar
from etl.staging_reader import load_source_batch
from etl.transforms.contract import TARGET_COLUMNS, TransformedBatch
from etl.transforms.date_contract import (
    _COLUMN_ORDER,
    CONVERSION_CODE_FIELDS,
    ConversionIssue,
    ConversionIssueCode,
    DateEvidence,
    DateInterpretationResult,
    DateIssue,
    DateIssueCode,
    SourceDateProfile,
    SourceRow,
    TimezoneStatus,
    uses_row_conversion,
)

_INSERT_BATCH_SIZE = 1000
_V2_KEYS = {"schema", "timezone_status", "timezone_origin", "issue_code", "conversion_issues"}
_ORIGINS = {"unspecified", "source_profile", "explicit_offset"}
_ACTIVATION_SCHEMA = "interpretation-activation-v1"
_MAX_ID = 2**63 - 1


def _database():
    _require(
        connections[DEFAULT_DB_ALIAS].vendor == "postgresql",
        "Attempt persistence requires the application PostgreSQL database.",
        AttemptRegistrationError,
    )


def _integer(value, *, minimum=0):
    return type(value) is int and minimum <= value <= _MAX_ID


def _attempts():
    return TransformationAttempt.objects.using(DEFAULT_DB_ALIAS)


def _results(attempt):
    return TransformationRecordResult.objects.using(DEFAULT_DB_ALIAS).filter(attempt_id=attempt.pk)


def _locked(attempt_id):
    _require(
        _integer(attempt_id, minimum=1),
        "A positive attempt ID is required.",
        AttemptRegistrationError,
    )
    try:
        attempt = _attempts().select_for_update().get(pk=attempt_id)
    except TransformationAttempt.DoesNotExist:
        raise AttemptRegistrationError("The requested attempt does not exist.") from None
    _stored_profile(attempt)
    return attempt


def _no_results(attempt):
    _require(not _results(attempt).exists(), "An unfinished or failed attempt has stored results.")


def register_attempt(
    *,
    ingestion_id: UUID,
    batch_number: int,
    attempt_key: UUID,
    profile: SourceDateProfile,
    transformation_version: str,
) -> TransformationAttempt:
    """Register or verify a logical attempt, without running a transformation.

    Profile labels/provenance must be credential-free bounded text. Obvious secret
    assignments/URLs are rejected; callers must never supply opaque secrets as
    labels. Configuration uses the existing 16,384-character model bound.
    """
    _database()
    _require(
        type(ingestion_id) is UUID and type(attempt_key) is UUID and _integer(batch_number),
        "UUID identities and a nonnegative integer batch number are required.",
        AttemptRegistrationError,
    )
    config = _configuration(profile)
    version = _identifier(transformation_version, 128)
    try:
        batch = StagingBatch.objects.using(DEFAULT_DB_ALIAS).get(
            ingestion_id=ingestion_id, batch_number=batch_number
        )
    except StagingBatch.DoesNotExist:
        raise AttemptRegistrationError("The requested staged batch does not exist.") from None
    except ValidationError:
        raise AttemptIntegrityError("The stored staged batch metadata is invalid.") from None
    with transaction.atomic(using=DEFAULT_DB_ALIAS):
        query = _attempts().select_for_update().filter(batch_id=batch.pk, attempt_key=attempt_key)
        attempt = query.first()
        if attempt is None:
            try:
                with transaction.atomic(using=DEFAULT_DB_ALIAS):
                    return _attempts().create(
                        batch_id=batch.pk,
                        attempt_key=attempt_key,
                        configuration=config,
                        configuration_hash=_hash(config),
                        transformation_version=version,
                    )
            except IntegrityError as exc:
                if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) != (
                    "stg_attempt_key_unique"
                ):
                    raise
                attempt = query.get()
        _stored_profile(attempt)
        _require(
            attempt.configuration == config and attempt.transformation_version == version,
            "The attempt key already has a different configuration or version.",
            AttemptConflictError,
        )
        return attempt


def start_attempt(*, attempt_id: int) -> TransformationAttempt:
    """Start unclaimed REGISTERED once; RUNNING retries never acquire ownership."""
    _database()
    with transaction.atomic(using=DEFAULT_DB_ALIAS):
        attempt = _locked(attempt_id)
        _require(
            attempt.status in ("REGISTERED", "RUNNING"),
            "A terminal attempt cannot be started.",
            AttemptConflictError,
        )
        _no_results(attempt)
        _validate_claim_state(attempt)
        if attempt.status == "REGISTERED":
            attempt.status = "RUNNING"
            attempt.started_at = timezone.now()
            attempt.save(
                using=DEFAULT_DB_ALIAS, update_fields=["status", "started_at", "updated_at"]
            )
        return attempt


def _same_index(actual, expected):
    # Reuse SER-v1's representation contract: pandas equality collapses Decimal
    # scale and signed zero, and can reject equivalent supported timezone objects.
    try:
        matches = _ser_index(actual) == _ser_index(expected)
    except SerializationError:
        raise AttemptIntegrityError("Interpretation index representation is invalid.") from None
    _require(matches, "Interpretation index lineage is inconsistent.")


def _row(row, position, source, index_label):
    _require(
        type(row) is SourceRow
        and type(row.source_name) is str
        and row.source_name == source.source_name
        and _integer(row.batch_number)
        and row.batch_number == source.batch_number
        and _integer(row.position)
        and row.position == position,
        "Interpretation source-row identity is inconsistent.",
    )
    try:
        matches = _ser_scalar(row.index_label, "index_label") == _ser_scalar(
            index_label, "index_label"
        )
    except SerializationError:
        raise AttemptIntegrityError("Interpretation index lineage is invalid.") from None
    _require(matches, "Interpretation index lineage is inconsistent.")


def _evidence(evidence, issue, profile):
    status, origin = evidence.timezone_status, evidence.timezone_origin
    _require(
        type(status) is TimezoneStatus
        and type(origin) is str
        and origin in {"explicit_offset", "source_profile", "unspecified"},
        "Invalid date interpretation status or origin.",
    )
    _require(
        (origin == "unspecified" and evidence.source_timezone is None)
        or (
            origin == "source_profile"
            and profile.timezone is not None
            and evidence.source_timezone == profile.timezone
        )
        or (
            origin == "explicit_offset"
            and type(evidence.source_timezone) is str
            and bool(evidence.source_timezone)
        ),
        "Date interpretation timezone provenance is inconsistent.",
    )
    local, utc = evidence.local_datetime, evidence.utc_datetime
    _require(
        local is None or (type(local) is pd.Timestamp and local.tzinfo is None),
        "Invalid local datetime evidence.",
    )
    if issue is not None:
        _require(
            status is TimezoneStatus.UNRESOLVED and utc is None,
            "Unresolved date evidence is inconsistent.",
        )
    elif status is TimezoneStatus.TIMEZONE_UNKNOWN:
        _require(
            origin == "unspecified"
            and profile.timezone is None
            and local is not None
            and utc is None,
            "Unknown-timezone evidence is inconsistent.",
        )
    else:
        _require(
            status is TimezoneStatus.UTC_NORMALIZED
            and origin != "unspecified"
            and local is not None
            and type(utc) is pd.Timestamp
            and str(utc.tzinfo) == "UTC",
            "Safe date evidence is inconsistent.",
        )
    return {
        "schema": "date-outcome-v1",
        "timezone_status": status.value,
        "timezone_origin": origin,
        "issue_code": None if issue is None else issue.code.value,
    }


def _ledger(attempt, result):
    _require(type(result) is DateInterpretationResult, "A DateInterpretationResult is required.")
    profile = _stored_profile(attempt)
    try:
        config = _configuration(result.profile)
    except AttemptRegistrationError:
        raise AttemptIntegrityError("Invalid interpretation profile.") from None
    _require(config == attempt.configuration, "Interpretation profile differs from the attempt.")
    for positions in (result.safe_positions, result.unresolved_positions):
        _require(
            type(positions) is tuple and all(_integer(p) for p in positions),
            "Invalid interpretation positions.",
        )
    _require(
        _integer(result.input_rows)
        and type(result.issues) is tuple
        and type(result.date_evidence) is tuple
        and all(type(e) is DateEvidence and type(e.row) is SourceRow for e in result.date_evidence)
        and all(type(i) is DateIssue and type(i.row) is SourceRow for i in result.issues)
        and type(result.conversion_issues) is tuple
        and all(
            type(c) is ConversionIssue and type(c.row) is SourceRow
            for c in result.conversion_issues
        ),
        "Invalid interpretation structure.",
    )
    row_conversion = uses_row_conversion(attempt.transformation_version)
    _require(
        row_conversion or not result.conversion_issues,
        "A legacy interpretation version cannot carry conversion issues.",
    )
    for split in (result.safe_batch, result.unresolved_batch):
        _require(
            type(split) is TransformedBatch and type(split.data) is pd.DataFrame,
            "Invalid interpretation batch.",
        )
        _require(
            all(list(split.data.columns).count(c) == 1 for c in TARGET_COLUMNS),
            "Interpretation schema is incomplete or ambiguous.",
        )
    try:
        result.check_accounting()
    except ETLError:
        raise AttemptIntegrityError(
            "Interpretation positional accounting is inconsistent."
        ) from None
    try:
        staged = StagingBatch.objects.using(DEFAULT_DB_ALIAS).get(pk=attempt.batch_id)
        source = load_source_batch(
            ingestion_id=staged.ingestion_id, batch_number=staged.batch_number
        )
    except (ValidationError, StagingIntegrityError, StagingBatchNotFoundError):
        raise AttemptIntegrityError("The original staged batch failed verification.") from None
    _require(
        result.input_rows == staged.row_count == len(source),
        "Interpretation input count disagrees with the staged batch.",
    )
    for split, positions in (
        (result.safe_batch, result.safe_positions),
        (result.unresolved_batch, result.unresolved_positions),
    ):
        _require(
            type(split.source_name) is str
            and split.source_name == source.source_name
            and _integer(split.batch_number)
            and split.batch_number == source.batch_number
            and type(split.extracted_at) is type(source.extracted_at)
            and split.extracted_at == source.extracted_at,
            "Interpretation batch metadata disagrees with the staged source.",
        )
        _same_index(split.data.index, source.data.iloc[list(positions)].index)
    # DateNormalizer obtains SourceRow labels by Series.items() index iteration.
    # For some numeric indexes that yields Python scalars while index[position]
    # yields NumPy scalars. Match that accepted convention without coercing labels.
    index_labels = list(source.data.index)
    issues = {}
    if row_conversion:
        # Positions were checked against the unresolved set by check_accounting.
        dated = [(issue, issue.row.position) for issue in result.issues]
    else:
        dated = zip(result.issues, result.unresolved_positions, strict=True)
    for issue, position in dated:
        _row(issue.row, position, source, index_labels[position])
        _require(
            type(issue.code) is DateIssueCode and issue.column == "invoice_date",
            "Invalid date issue classification.",
        )
        issues[position] = issue
    conversions = {}
    for item in result.conversion_issues:
        position = item.row.position
        _row(item.row, position, source, index_labels[position])
        _require(
            type(item.code) is ConversionIssueCode
            and item.column in CONVERSION_CODE_FIELDS[item.code],
            "Invalid conversion issue classification.",
        )
        conversions.setdefault(position, []).append({"field": item.column, "code": item.code.value})
    identities = list(
        StagingRecord.objects.using(DEFAULT_DB_ALIAS)
        .filter(batch_id=attempt.batch_id)
        .order_by("row_position")
        .values_list("row_position", "pk")
        .iterator(chunk_size=1000)
    )
    _require(
        [p for p, _ in identities] == list(range(result.input_rows)),
        "The staged source-record positions are incomplete.",
    )
    ledger = []
    for position, evidence in enumerate(result.date_evidence):
        _row(evidence.row, position, source, index_labels[position])
        issue = issues.get(position)
        stored = _evidence(evidence, issue, profile)
        problems = conversions.get(position, [])
        if row_conversion:
            stored = {
                **stored,
                "schema": "interpretation-outcome-v2",
                "conversion_issues": problems,
            }
        ledger.append(
            (
                identities[position][1],
                "UNRESOLVED" if issue or problems else "SAFE",
                stored,
            )
        )
    return ledger


def _verify_ledger(attempt, expected, *, retry=False):
    # JSONField reads SQL NULL and JSONB null as None; enforce SQL nullness in SQL.
    _require(
        not _results(attempt).filter(result_payload__isnull=False).exists(),
        "Persisted result payloads must be SQL NULL.",
    )
    actual = list(
        _results(attempt)
        .order_by("staged_record__row_position")
        .values_list(
            "batch_id", "staged_record_id", "outcome", "result_payload", "interpretation_evidence"
        )
        .iterator(chunk_size=1000)
    )
    _require(
        [row[1] for row in actual] == [row[0] for row in expected]
        and all(row[0] == attempt.batch_id and row[3] is None for row in actual),
        "The persisted ledger identities or payloads are inconsistent.",
    )
    if uses_row_conversion(attempt.transformation_version):
        for _, _, outcome, _, evidence in actual:
            _verify_outcome_v2(outcome, evidence)
    else:
        _verify_outcomes_v1(actual)
    if retry:
        safe = sum(row[2] == "SAFE" for row in actual)
        _require(
            (attempt.safe_row_count, attempt.unresolved_row_count) == (safe, len(actual) - safe),
            "The successful attempt counts disagree with its stored ledger.",
        )
    _require(
        actual
        == [(attempt.batch_id, pk, outcome, None, evidence) for pk, outcome, evidence in expected],
        "The persisted interpretation ledger is incomplete or conflicting.",
        AttemptConflictError if retry else AttemptIntegrityError,
    )


def _verify_outcome_v2(outcome, evidence):
    """interpretation-outcome-v2: v1's date fields plus ordered per-field conversion issues."""
    _require(
        type(evidence) is dict
        and set(evidence) == _V2_KEYS
        and evidence["schema"] == "interpretation-outcome-v2"
        and type(evidence["timezone_status"]) is str
        and type(evidence["timezone_origin"]) is str
        and evidence["timezone_origin"] in _ORIGINS
        and type(evidence["conversion_issues"]) is list,
        "The stored interpretation evidence is invalid.",
    )
    ranks = []
    for item in evidence["conversion_issues"]:
        _require(
            type(item) is dict
            and set(item) == {"field", "code"}
            and type(item["field"]) is str
            and type(item["code"]) is str
            and item["code"] in ConversionIssueCode._value2member_map_
            and item["field"] in CONVERSION_CODE_FIELDS[ConversionIssueCode(item["code"])],
            "The stored interpretation evidence is invalid.",
        )
        ranks.append(_COLUMN_ORDER.index(item["field"]))
    _require(ranks == sorted(set(ranks)), "The stored interpretation evidence is invalid.")
    status, origin, code = (
        evidence[k] for k in ("timezone_status", "timezone_origin", "issue_code")
    )
    dated = (
        status == "UNRESOLVED" and type(code) is str and code in DateIssueCode._value2member_map_
    ) or (
        code is None
        and (
            (status == "TIMEZONE_UNKNOWN" and origin == "unspecified")
            or (status == "UTC_NORMALIZED" and origin != "unspecified")
        )
    )
    unresolved = code is not None or bool(evidence["conversion_issues"])
    _require(
        dated and outcome == ("UNRESOLVED" if unresolved else "SAFE"),
        "The stored outcome and evidence disagree.",
    )


def _verify_outcomes_v1(actual):
    for _, _, outcome, _, evidence in actual:
        _require(
            type(evidence) is dict
            and set(evidence) == {"schema", "timezone_status", "timezone_origin", "issue_code"}
            and evidence["schema"] == "date-outcome-v1"
            and type(evidence["timezone_status"]) is str
            and type(evidence["timezone_origin"]) is str
            and evidence["timezone_origin"] in {"unspecified", "source_profile", "explicit_offset"},
            "The stored interpretation evidence is invalid.",
        )
        status, origin, code = (
            evidence[k] for k in ("timezone_status", "timezone_origin", "issue_code")
        )
        _require(
            (
                outcome == "UNRESOLVED"
                and status == "UNRESOLVED"
                and type(code) is str
                and code in DateIssueCode._value2member_map_
            )
            or (
                outcome == "SAFE"
                and code is None
                and (
                    (status == "TIMEZONE_UNKNOWN" and origin == "unspecified")
                    or (status == "UTC_NORMALIZED" and origin != "unspecified")
                )
            ),
            "The stored outcome and evidence disagree.",
        )


def complete_attempt(
    *,
    attempt_id: int,
    result: DateInterpretationResult,
    transformation_version: str,
    claim: ClaimToken | None = None,
) -> TransformationAttempt:
    """Atomically persist a complete outcome ledger or verify a successful retry.

    Every result_payload stays SQL NULL. Evidence stores only schema, enum status,
    controlled origin and issue code; original values/reasons/datetimes are omitted.
    Caller must not concurrently mutate the supplied result during this call.
    Managed writes require a live claim before work and immediately before the
    terminal write. Verified terminal retries are read-only and need no claim.
    """
    _database()
    version = _identifier(transformation_version, 128)
    with transaction.atomic(using=DEFAULT_DB_ALIAS):
        attempt = _locked(attempt_id)
        _require(
            attempt.transformation_version == version,
            "The transformation version conflicts with the attempt.",
            AttemptConflictError,
        )
        _require(
            attempt.status in ("RUNNING", "SUCCEEDED"),
            "Only RUNNING attempts can complete; FAILED is terminal.",
            AttemptConflictError,
        )
        # Volume 4.9 Gate 4 (D23): this is where an outcome ledger is written or
        # re-verified, so it checks activation itself, whoever the caller is. It refuses
        # an unactivated row-conversion version, and an attempt or binding older than the
        # activation. Legacy versions get None from activation_time and skip the check.
        require_activated_attempt(attempt, activation_time(attempt.transformation_version))
        if attempt.status == "RUNNING":
            _verify_claim(attempt, claim)
        ledger = _ledger(attempt, result)
        safe = sum(outcome == "SAFE" for _, outcome, _ in ledger)
        unresolved = len(ledger) - safe
        if attempt.status == "SUCCEEDED":
            _verify_ledger(attempt, ledger, retry=True)
            return attempt
        _no_results(attempt)
        for start in range(0, len(ledger), _INSERT_BATCH_SIZE):
            TransformationRecordResult.objects.using(DEFAULT_DB_ALIAS).bulk_create(
                [
                    TransformationRecordResult(
                        batch_id=attempt.batch_id,
                        attempt_id=attempt.pk,
                        staged_record_id=pk,
                        outcome=outcome,
                        result_payload=None,
                        interpretation_evidence=evidence,
                    )
                    for pk, outcome, evidence in ledger[start : start + _INSERT_BATCH_SIZE]
                ],
                batch_size=_INSERT_BATCH_SIZE,
            )
        _verify_ledger(attempt, ledger)
        finished_at = _verify_claim(attempt, claim) or timezone.now()
        attempt.status = "SUCCEEDED"
        attempt.safe_row_count, attempt.unresolved_row_count = safe, unresolved
        attempt.finished_at = finished_at
        attempt.claim_owner = None
        attempt.claim_expires_at = None
        attempt.save(
            using=DEFAULT_DB_ALIAS,
            update_fields=[
                "status",
                "safe_row_count",
                "unresolved_row_count",
                "finished_at",
                "claim_owner",
                "claim_expires_at",
                "updated_at",
            ],
        )
        return attempt


def _diagnostics(value):
    if value is None:
        return None
    _require(
        type(value) is dict,
        "Diagnostics must be a controlled JSON object.",
        AttemptRegistrationError,
    )
    allowed = {"row_position", "column_position", "input_rows", "retryable"}
    _require(
        all(type(k) is str and k in allowed for k in value),
        "Unsupported diagnostic fields.",
        AttemptRegistrationError,
    )
    for key, item in value.items():
        _require(
            type(item) is bool if key == "retryable" else _integer(item),
            "Diagnostics accept only bounded positions/counts and a retryable Boolean.",
            AttemptRegistrationError,
        )
    try:
        validate_failure_diagnostics(value)
    except ValidationError:
        raise AttemptRegistrationError("Failure diagnostics exceed the storage bound.") from None
    return dict(value)


def fail_attempt(
    *,
    attempt_id: int,
    failure_code: str,
    failure_stage: str,
    diagnostics: dict | None = None,
    claim: ClaimToken | None = None,
) -> TransformationAttempt:
    """Record controlled failure without manufacturing outcomes.

    Codes/stages are ASCII identifiers <=64 characters. Optional diagnostics allow
    only nonnegative signed-bigint row_position/column_position/input_rows and a
    Boolean retryable flag. No exception, traceback or free-text values are accepted.
    Managed writes require current ownership; identical terminal retries are read-only.
    """
    _database()
    code, stage = _identifier(failure_code, 64), _identifier(failure_stage, 64)
    details = _diagnostics(diagnostics)
    with transaction.atomic(using=DEFAULT_DB_ALIAS):
        attempt = _locked(attempt_id)
        _require(
            attempt.status in ("REGISTERED", "RUNNING", "FAILED"),
            "A successful attempt cannot be failed.",
            AttemptConflictError,
        )
        if attempt.status != "FAILED":
            _verify_claim(attempt, claim)
        _no_results(attempt)
        if attempt.status == "FAILED":
            _require(
                (attempt.failure_code, attempt.failure_stage, attempt.failure_diagnostics)
                == (code, stage, details),
                "The recorded failure differs from this retry.",
                AttemptConflictError,
            )
            return attempt
        finished_at = _verify_claim(attempt, claim) or timezone.now()
        attempt.status = "FAILED"
        attempt.failure_code, attempt.failure_stage, attempt.failure_diagnostics = (
            code,
            stage,
            details,
        )
        attempt.finished_at = finished_at
        attempt.claim_owner = None
        attempt.claim_expires_at = None
        attempt.save(
            using=DEFAULT_DB_ALIAS,
            update_fields=[
                "status",
                "failure_code",
                "failure_stage",
                "failure_diagnostics",
                "finished_at",
                "claim_owner",
                "claim_expires_at",
                "updated_at",
            ],
        )
        return attempt


# --- Row-conversion version activation (Volume 4.9 Gate 4, D19 and D23) ----------------
#
# A row-conversion version is activated once per database, after a read-only check
# that no stored attempt or completion proof already uses its name. Activation is a
# small JSON record in settings.ETL_ACTIVATION_DIR, outside the repository; no table
# is added. The shared service then refuses the version in a database without a
# matching record, and for any attempt or binding created before the activation time,
# so a historical run can never be reinterpreted under the new rules.


def _database_identity():
    connection = connections[DEFAULT_DB_ALIAS]
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), inet_server_port()")
        name, port = cursor.fetchone()
    return {
        "database": name,
        "host": str(connection.settings_dict.get("HOST") or ""),
        "port": port,
    }


def _activation_directory():
    configured = getattr(settings, "ETL_ACTIVATION_DIR", "")
    _require(
        bool(str(configured or "")),
        "ETL_ACTIVATION_DIR is not configured, so no row-conversion version is activated.",
        AttemptRegistrationError,
    )
    directory = Path(configured)
    _require(
        directory.is_dir(),
        "ETL_ACTIVATION_DIR does not name an existing directory.",
        AttemptRegistrationError,
    )
    return directory


def _activation_path(directory, identity, version):
    key = json.dumps(
        [identity["database"], identity["host"], identity["port"], version],
        separators=(",", ":"),
    )
    return directory / f"activation-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:32]}.json"


def _read_activation(path, identity, version):
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise AttemptRegistrationError("The activation record cannot be read.") from None
    try:
        activated_at = datetime.fromisoformat(record["activated_at"])
    except (KeyError, TypeError, ValueError):
        activated_at = None
    _require(
        type(record) is dict
        and record.get("schema") == _ACTIVATION_SCHEMA
        and all(record.get(key) == value for key, value in identity.items())
        and record.get("version") == version
        and record.get("attempt_matches") == 0
        and record.get("proof_matches") == 0
        and activated_at is not None
        and activated_at.tzinfo is not None,
        "The activation record does not match this database and version.",
        AttemptRegistrationError,
    )
    return record, activated_at


def version_usage(*, transformation_version: str) -> dict:
    """Read-only: how many stored attempts and completion proofs use this version name."""
    _database()
    version = _identifier(transformation_version, 128)
    return {
        "attempts": _attempts().filter(transformation_version=version).count(),
        "proofs": IngestionCompletionProof.objects.using(DEFAULT_DB_ALIAS)
        .filter(transformation_version=version)
        .count(),
    }


def activate_version(*, transformation_version: str) -> dict:
    """First activation of a row-conversion version in the current database.

    Refuses if any stored attempt or completion proof already uses the name: that
    would be a historical run the new rules must never reinterpret. On success,
    writes the activation record and returns it. If the database is already
    activated for this version, returns the existing record unchanged, because the
    version's own records would otherwise look like collisions. Never writes to the
    database.
    """
    _database()
    version = _identifier(transformation_version, 128)
    _require(
        uses_row_conversion(version),
        "Only a registered row-conversion version can be activated.",
        AttemptRegistrationError,
    )
    directory = _activation_directory()
    identity = _database_identity()
    path = _activation_path(directory, identity, version)
    if path.exists():
        record, _ = _read_activation(path, identity, version)
        return {**record, "already_activated": True}
    usage = version_usage(transformation_version=version)
    _require(
        usage == {"attempts": 0, "proofs": 0},
        f"The version name is already used in this database ({usage['attempts']} attempts, "
        f"{usage['proofs']} completion proofs); choose a fresh name.",
        AttemptRegistrationError,
    )
    record = {
        "schema": _ACTIVATION_SCHEMA,
        **identity,
        "version": version,
        "activated_at": timezone.now().isoformat(),
        "attempt_matches": 0,
        "proof_matches": 0,
    }
    try:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(record, handle, sort_keys=True)
    except FileExistsError:
        # A concurrent activation finished first; accept it only if it is valid.
        existing, _ = _read_activation(path, identity, version)
        return {**existing, "already_activated": True}
    return {**record, "already_activated": False}


def activation_time(transformation_version) -> datetime | None:
    """The activation time of a row-conversion version in this database, else None.

    Legacy versions return None and never touch the activation record. A
    row-conversion version without a matching record is refused before anything is
    written.
    """
    if type(transformation_version) is not str or not uses_row_conversion(transformation_version):
        return None
    directory = _activation_directory()
    identity = _database_identity()
    path = _activation_path(directory, identity, transformation_version)
    _require(
        path.is_file(),
        "The interpretation version is not activated for this database.",
        AttemptRegistrationError,
    )
    return _read_activation(path, identity, transformation_version)[1]


def require_activated_attempt(attempt, activated_at) -> None:
    """Refuse an attempt, or its bound ingestion, created before the activation."""
    if activated_at is None:
        return
    _require(
        attempt.registered_at >= activated_at,
        "The attempt was registered before its interpretation version was activated.",
    )
    proof = (
        IngestionCompletionProof.objects.using(DEFAULT_DB_ALIAS)
        .filter(ingestion_id=attempt.batch.ingestion_id)
        .only("bound_at")
        .first()
    )
    _require(
        proof is None or proof.bound_at >= activated_at,
        "The ingestion was bound before its interpretation version was activated.",
    )
