"""Gate 5.3.1. Read the sealed attempt by position using only hand-off v1 C8."""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)

import pandas as pd
from django.db.models import F
from django.db.models.lookups import IsNull

from etl.exceptions import StagingBatchNotFoundError, StagingIntegrityError, TypeConversionError
from etl.models import IngestionCompletionProof, TransformationAttempt, TransformationRecordResult
from etl.serialization import encode_source_batch
from etl.sources.contract import CANONICAL_COLUMNS
from etl.staging_reader import load_source_batch
from etl.transforms import (
    CONVERSION_CODE_FIELDS,
    TARGET_COLUMNS,
    AliasMapper,
    BusinessRules,
    ConversionIssueCode,
    DateIssueCode,
    DateNormalizer,
    SourceDateProfile,
    TimezoneStatus,
    TypeConverter,
    uses_row_conversion,
)

from . import registries
from .codes import FailureCode

_ORIGINS = ("unspecified", "explicit_offset", "source_profile")
_NON_DATE = tuple(name for name in TARGET_COLUMNS if name != "invoice_date")


class RowStageError(Exception):
    """Safe failure metadata. Never include an input value or provider message."""

    def __init__(
        self,
        batch=None,
        position=None,
        *,
        code=FailureCode.HANDOFF_RECONCILIATION_FAILED,
        internal=None,
    ):
        self.batch = batch
        self.position = position
        self.code = code
        self.internal = internal
        super().__init__(code.value)


@dataclass(frozen=True, slots=True)
class Evidence:
    conversions: tuple[tuple[str, str], ...]
    date_issue: str | None
    timezone_status: str
    timezone_origin: str


def parse_evidence(data, schema, batch, position):
    """Validate the wire shape before comparing its meaning with replay."""
    error = RowStageError(batch, position, code=FailureCode.EVIDENCE_SCHEMA_UNEXPECTED)
    if type(data) is not dict or data.keys() != schema.keys or data["schema"] != schema.name:
        raise error
    issues = data.get("conversion_issues", [])
    if type(issues) is not list or data["timezone_origin"] not in _ORIGINS:
        raise error
    fields = []
    try:
        status = TimezoneStatus(data["timezone_status"]).value
        date = data["issue_code"]
        if date is not None:
            date = DateIssueCode(date).value
        for item in issues:
            if type(item) is not dict or item.keys() != {"field", "code"}:
                raise error
            code = ConversionIssueCode(item["code"])
            if type(item["field"]) is not str or item["field"] not in CONVERSION_CODE_FIELDS[code]:
                raise error
            fields.append((item["field"], code.value))
    except (TypeError, ValueError):
        raise error from None
    return Evidence(tuple(sorted(fields)), date, status, data["timezone_origin"])


def sealed_proof(run):
    """Resolve the immutable receipt again, never a current profile default."""
    try:
        proof = IngestionCompletionProof.objects.select_related("ingestion").get(
            ingestion_id=run.ingestion_id
        )
    except IngestionCompletionProof.DoesNotExist:
        raise RowStageError() from None
    pin = run.pinned_inputs
    profile = pin["source_profile"]
    entry = registries.SOURCE_PROFILES.get((profile["name"], profile["version"]))
    if entry is None or entry.digest != profile["digest"]:
        raise RowStageError(code=FailureCode.REGISTRY_DIGEST_CHANGED)
    target = proof.ingestion
    if (
        registries.sha256_hex(pin) != run.input_digest
        or pin["ingestion_id"] != str(run.ingestion_id)
        or target.status != "COMPLETE"
        or target.source_kind != proof.source_kind
        or proof.sealed_at is None
        or proof.binding_digest != pin["binding_digest"]
        or proof.receipt_digest != pin["receipt_digest"]
        or proof.transformation_version != pin["transformation_version"]
        or proof.configuration.get("date_profile") != entry.date_profile
        or proof.staged_batches != target.final_batch_count
        or proof.source_rows != proof.staged_rows
        or proof.source_batches != proof.staged_batches
        or proof.successful_batches != proof.staged_batches
        or proof.staged_rows != target.final_row_count
        or proof.safe_rows + proof.unresolved_rows != proof.staged_rows
    ):
        raise RowStageError()
    return proof


@dataclass(slots=True, repr=False)
class Batch:
    """One aligned batch. The SER-v1 payload is materialized only on the first finding."""

    source: object
    raw: dict
    typed: dict
    ids: list[int]
    evidence: list[Evidence]
    safe_count: int
    _cells: list | None = field(default=None, init=False)
    _columns: dict = field(default_factory=dict, init=False)

    def input_value(self, position, name):
        if self._cells is None:
            payload = encode_source_batch(self.source)
            self._columns = {
                target: payload["columns"].index(original)
                for original, target in zip(CANONICAL_COLUMNS, TARGET_COLUMNS, strict=True)
            }
            self._cells = payload["records"]
        cell = self._cells[position]["values"][self._columns[name]]
        # JSONB cannot contain NUL. Preserve the exact tagged SER-v1 cell inside
        # an escaped string only for that case. A literal backslash stays distinct.
        if cell["type"] == "str" and "\x00" in cell["value"]:
            return {"ser_v1_json": registries.canonical_json(cell)}
        return cell


def _same(left, right):
    if left is pd.NA or right is pd.NA:
        return left is right
    if type(left) is not type(right) or left != right:
        return False
    return not isinstance(left, Decimal) or left.as_tuple() == right.as_tuple()


def _typed_and_replay(mapped, profile, version):
    # Contract §3.2. Neither transformation may depend on the worker's context.
    context = Context(
        prec=28,
        rounding=ROUND_HALF_EVEN,
        Emin=-999999,
        Emax=999999,
        capitals=1,
        clamp=0,
        flags=[],
        traps=[InvalidOperation, DivisionByZero, Overflow],
    )
    frame = mapped.data.loc[:, list(TARGET_COLUMNS)].copy(deep=True)
    frame["invoice_date"] = pd.array([pd.NaT] * len(frame), dtype="datetime64[ns]")
    with localcontext(context):
        typed, issues = TypeConverter().convert_rows(replace(mapped, data=frame))
        typed = BusinessRules().apply(typed)
    with localcontext(context):
        replay = DateNormalizer(profile, row_conversion=uses_row_conversion(version)).apply(mapped)
    return typed, issues, replay


def _by_position(issues):
    result = defaultdict(list)
    for issue in issues:
        result[issue.row.position].append((issue.column, issue.code.value))
    return {position: tuple(sorted(pairs)) for position, pairs in result.items()}


def reconcile(source, records, *, profile, version):
    """Consume the bound ledger once. Do not align frames on pandas index labels."""
    number = source.batch_number
    schema = registries.EVIDENCE_SCHEMAS.get(version)
    if schema is None:
        raise RowStageError(number, code=FailureCode.REGISTRY_DIGEST_CHANGED)
    ids, evidence = [], []
    for expected, (position, record_id, outcome, data, empty_payload) in enumerate(records):
        if expected != position or position >= len(source) or not empty_payload:
            raise RowStageError(number, expected)
        item = parse_evidence(data, schema, number, position)
        unresolved = bool(item.conversions or item.date_issue)
        if outcome != ("UNRESOLVED" if unresolved else "SAFE"):
            raise RowStageError(number, position)
        ids.append(record_id)
        evidence.append(item)
    if len(ids) != len(source):
        raise RowStageError(number, len(ids))

    mapped = AliasMapper().transform(source)
    try:
        typed, issues, replay = _typed_and_replay(mapped, profile, version)
    except TypeConversionError:
        raise RowStageError(number) from None
    unresolved_positions = tuple(
        position for position, item in enumerate(evidence) if item.conversions or item.date_issue
    )
    converted = _by_position(issues)
    repeated = _by_position(replay.conversion_issues)
    dates = {issue.row.position: issue.code.value for issue in replay.issues}
    for position, item in enumerate(evidence):
        date = replay.date_evidence[position]
        if (
            date.row.position != position
            or item.conversions != converted.get(position, ())
            or item.conversions != repeated.get(position, ())
            or item.date_issue != dates.get(position)
            or item.timezone_status != date.timezone_status.value
            or item.timezone_origin != date.timezone_origin
        ):
            raise RowStageError(number, position)

    if replay.unresolved_positions != unresolved_positions:
        raise RowStageError(number)
    columns = {name: typed.data[name].array for name in (*_NON_DATE, "is_cancellation")}
    for name, values in columns.items():
        safe = replay.safe_batch.data[name].array
        for offset, position in enumerate(replay.safe_positions):
            if not _same(values[position], safe[offset]):
                raise RowStageError(number, position)
    raw = {name: mapped.data[name].array for name in TARGET_COLUMNS}
    return Batch(source, raw, columns, ids, evidence, len(replay.safe_positions))


def read_batch(proof, number):
    """Read only this batch and the successful attempt named by the seal."""
    try:
        source = load_source_batch(ingestion_id=proof.ingestion_id, batch_number=number)
        attempt = TransformationAttempt.objects.select_related("batch").get(
            batch__ingestion_id=proof.ingestion_id,
            batch__batch_number=number,
            attempt_key=proof.execution_key,
            status="SUCCEEDED",
        )
    except (StagingBatchNotFoundError, StagingIntegrityError, TransformationAttempt.DoesNotExist):
        raise RowStageError(number) from None
    if (
        attempt.transformation_version != proof.transformation_version
        or attempt.configuration != proof.configuration
        or attempt.configuration_hash != proof.configuration_hash
        or attempt.batch.row_count != len(source)
        or attempt.batch.source_name != source.source_name
        or source.batch_number != number
    ):
        raise RowStageError(number)
    records = (
        TransformationRecordResult.objects.filter(
            attempt=attempt, batch_id=attempt.batch_id, staged_record__batch_id=attempt.batch_id
        )
        .order_by("staged_record__row_position")
        .values_list(
            "staged_record__row_position",
            "staged_record_id",
            "outcome",
            "interpretation_evidence",
            IsNull(F("result_payload"), True),
        )
        .iterator(chunk_size=2000)
    )
    batch = reconcile(
        source,
        records,
        profile=SourceDateProfile(**proof.configuration["date_profile"]),
        version=proof.transformation_version,
    )
    if (
        attempt.safe_row_count != batch.safe_count
        or attempt.unresolved_row_count != len(source) - batch.safe_count
    ):
        raise RowStageError(number)
    return batch
