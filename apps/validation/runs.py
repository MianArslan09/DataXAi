"""Validation run lifecycle and atomic publication (Volume 5 SRS §8–§9).

``resolve_inputs`` checks every prerequisite that can be checked from the request,
the registries and the ingestion and proof records, without reading a row, and
pins the inputs. A refusal raises ``ValidationRefused`` and writes nothing.

``start_run`` reuses a COMPLETE run with the same input digest, reports a live
RUNNING run as in progress, takes over a run whose lease has expired (marking it
FAILED with LEASE_EXPIRED) and otherwise creates a RUNNING run with a new claim
token. ``run_write``, ``renew_lease``, ``fail_run`` and ``complete_run`` are
conditional on the run still being RUNNING under that token, so a worker that
lost its claim can never add to or complete the run.

Readers see only COMPLETE runs, through the ``completed_*`` functions.

ETL access is read-only under contract C8. The finalizer compares GX decisions
with the locked recount before publishing the dataset results and summary.
Every lifecycle call must run in autocommit
mode (outside ``transaction.atomic``), so each committed step is visible to
competing requests.
"""

from __future__ import annotations

import re
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from types import MappingProxyType

from django.db import IntegrityError, InterfaceError, OperationalError, transaction
from django.db.models import F
from django.utils import timezone

from etl.models import IngestionCompletionProof, StagingIngestion

from . import dataset, registries
from .codes import FailureCode, RefusalCode, RunStatus
from .exceptions import RunFailed, RunOwnershipLost, ValidationRefused
from .handoff import RowStageError, sealed_proof
from .integrity import links_consistent, summary_counts
from .models import DatasetCheckResult, FieldFinding, RowCheckResult, RowPolicyStatus, ValidationRun
from .policy import Totals

INPUTS_SCHEMA = "validation-inputs-v1"
LEASE_SECONDS = 600  # D13: a 10-minute lease, renewed after every committed write chunk
SUPPORTED_SOURCE_KINDS = ("CSV", "EXCEL")
_ERROR_CLASS = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}\Z")
_START_ATTEMPTS = 3


def _now():
    return timezone.now()


def _require_autocommit() -> None:
    if transaction.get_connection().in_atomic_block or not transaction.get_autocommit():
        raise RuntimeError(
            "Validation run lifecycle calls must run in autocommit mode, outside "
            "transaction.atomic, so competing requests see each committed step."
        )


# --- Pre-run checks and pinning (§8.2, §8.4, §8.5) -------------------------------------


@dataclass(frozen=True, slots=True)
class ResolvedInputs:
    """Every input that can change a run's answer, resolved once at request time."""

    ingestion_id: uuid.UUID
    pinned: MappingProxyType
    input_digest: str

    def as_dict(self) -> dict:
        return registries._plain(self.pinned)


def _refuse(code: RefusalCode, message: str):
    raise ValidationRefused(code, message)


def resolve_inputs(
    ingestion_id,
    *,
    non_product_list: tuple[str, int] | None = None,
    rules_version: str | None = None,
    thresholds_version: str | None = None,
    contract_version: str | None = None,
    return_convention: str | None = None,
) -> ResolvedInputs:
    """Check the prerequisites in SRS §9.1 step 1 and pin the inputs. Reads only.

    ``non_product_list`` names a list as (owning profile name, list version); None
    means the import's profile default. Other versions default to their registry
    default. Defaults are resolved here, once, and stored with the run.

    ``return_convention`` is the one the Seller declared for a mapped import. A
    mapped profile must name it; any other profile keeps the template convention.
    """
    try:
        key = uuid.UUID(str(ingestion_id))
    except ValueError:
        _refuse(RefusalCode.INGESTION_NOT_COMPLETE, "The ingestion id is not valid.")
    ingestion = StagingIngestion.objects.filter(pk=key).first()
    if ingestion is None:
        _refuse(RefusalCode.INGESTION_NOT_COMPLETE, "The ingestion does not exist.")
    # The source kind comes first: a PostgreSQL ingestion can never be COMPLETE (D16).
    if ingestion.source_kind not in SUPPORTED_SOURCE_KINDS:
        _refuse(RefusalCode.SOURCE_NOT_SUPPORTED, "Only CSV and Excel imports are validated.")
    proof = IngestionCompletionProof.objects.filter(ingestion_id=key).first()
    if (
        ingestion.status != StagingIngestion.Status.COMPLETE
        or proof is None
        or proof.sealed_at is None
        or proof.receipt_digest is None
    ):
        _refuse(
            RefusalCode.INGESTION_NOT_COMPLETE,
            "The ingestion is not COMPLETE with a sealed completion proof.",
        )
    if proof.source_kind not in SUPPORTED_SOURCE_KINDS:
        _refuse(RefusalCode.SOURCE_NOT_SUPPORTED, "Only CSV and Excel imports are validated.")

    schema = registries.EVIDENCE_SCHEMAS.get(proof.transformation_version)
    if schema is None:
        _refuse(
            RefusalCode.TRANSFORMATION_VERSION_NOT_SUPPORTED,
            "The bound transformation version has no evidence schema Volume 5 reads.",
        )

    configuration = proof.configuration
    date_profile = configuration.get("date_profile") if type(configuration) is dict else None
    matches = registries.profiles_matching(date_profile)
    if len(matches) != 1:
        _refuse(
            RefusalCode.PROFILE_NOT_REGISTERED,
            "The bound date profile matches no single registered source profile.",
        )
    profile = matches[0]

    rules_version = registries.DEFAULT_RULES_VERSION if rules_version is None else rules_version
    thresholds_version = (
        registries.DEFAULT_THRESHOLDS_VERSION if thresholds_version is None else thresholds_version
    )
    contract_version = (
        registries.DEFAULT_CONTRACT_VERSION if contract_version is None else contract_version
    )
    if type(rules_version) is not str or rules_version not in registries.ACTIVE_RULES:
        _refuse(RefusalCode.UNKNOWN_VERSION, "The requested rules version is unavailable.")
    if type(thresholds_version) is not str or thresholds_version not in registries.THRESHOLDS:
        _refuse(RefusalCode.UNKNOWN_VERSION, "The requested thresholds version does not exist.")
    if type(contract_version) is not str or contract_version not in registries.CONTRACT_VERSIONS:
        _refuse(RefusalCode.UNKNOWN_VERSION, "The requested contract version does not exist.")

    if non_product_list is None:
        list_key = (profile.name, registries.list_policy(profile).default_list)
    else:
        if (
            type(non_product_list) is not tuple
            or len(non_product_list) != 2
            or type(non_product_list[0]) is not str
            or type(non_product_list[1]) is not int
        ):
            _refuse(
                RefusalCode.UNKNOWN_VERSION,
                "A non-product list is named as (profile name, integer version).",
            )
        list_key = non_product_list
        if list_key[0] != profile.name:
            _refuse(
                RefusalCode.LIST_NOT_FOR_PROFILE,
                "The requested non-product list belongs to another source profile.",
            )
        if list_key[1] not in registries.list_policy(profile).permitted_lists:
            _refuse(
                RefusalCode.LIST_VERSION_NOT_PERMITTED,
                "The requested list version is not permitted for this source profile.",
            )
    if profile.name in registries.MAPPED_PROFILES:
        if type(return_convention) is not str or (
            return_convention not in registries.RETURN_CONVENTIONS
        ):
            _refuse(
                RefusalCode.UNKNOWN_VERSION,
                "A mapped import needs the return convention declared with its mapping.",
            )
    elif return_convention is None:
        return_convention = registries.TEMPLATE_RETURN_CONVENTION
    elif return_convention != registries.TEMPLATE_RETURN_CONVENTION:
        _refuse(
            RefusalCode.UNKNOWN_VERSION,
            "Only a mapped import can use another return convention.",
        )
    product_list = registries.NON_PRODUCT_LISTS[list_key]
    rules = registries.RULES[rules_version]
    thresholds = registries.THRESHOLDS[thresholds_version]

    pinned = {
        "schema": INPUTS_SCHEMA,
        "ingestion_id": str(key),
        "binding_digest": proof.binding_digest,
        "receipt_digest": proof.receipt_digest,
        "transformation_version": proof.transformation_version,
        "evidence_schema": schema.name,
        "rules": {"version": rules.version, "digest": rules.digest},
        "contract_version": contract_version,
        "row_key_version": registries.PINNED_ROW_KEY_VERSION,
        "source_profile": {
            "name": profile.name,
            "version": profile.version,
            "digest": profile.digest,
        },
        "non_product_list": {
            "profile": product_list.profile,
            "version": product_list.version,
            "digest": product_list.digest,
        },
        "thresholds": {"version": thresholds.version, "digest": thresholds.digest},
        "return_convention": return_convention,
    }
    return ResolvedInputs(
        ingestion_id=key,
        pinned=registries._frozen(pinned),
        input_digest=registries.sha256_hex(pinned),
    )


# --- Starting, reusing and taking over runs (§8.2, §8.3, §8.4) -------------------------


@dataclass(frozen=True, slots=True)
class StartResult:
    """A new claim or a previously completed result."""

    outcome: str
    run: ValidationRun
    claim_token: uuid.UUID | None = field(default=None, repr=False)


STARTED = "STARTED"
REUSED = "REUSED"
IN_PROGRESS = "IN_PROGRESS"


@dataclass(frozen=True, slots=True)
class InProgress:
    """An observer gets no model, deferred fields, related managers or claim."""

    run_id: uuid.UUID
    outcome: str = IN_PROGRESS


def _active_run(resolved: ResolvedInputs):
    return ValidationRun.objects.filter(
        ingestion_id=resolved.ingestion_id,
        input_digest=resolved.input_digest,
        status__in=[RunStatus.RUNNING, RunStatus.COMPLETE],
    ).first()


def _expire(run: ValidationRun, now) -> bool:
    """Mark an abandoned run FAILED with LEASE_EXPIRED; True if this call did it."""
    return bool(
        ValidationRun.objects.filter(
            pk=run.pk,
            status=RunStatus.RUNNING,
            claim_token=run.claim_token,
            lease_expires_at__lte=now,
        ).update(status=RunStatus.FAILED, failure_code=FailureCode.LEASE_EXPIRED, finished_at=now)
    )


def _existing_result(run: ValidationRun) -> StartResult | InProgress:
    if run.status == RunStatus.COMPLETE:
        return StartResult(REUSED, run)
    return InProgress(run.pk)


def _active_run_conflict(error: IntegrityError) -> bool:
    """Only a collision on the partial active-run index is safe to retry."""
    cause = error.__cause__
    diagnostic = getattr(cause, "diag", None)
    if diagnostic is not None:
        return getattr(diagnostic, "constraint_name", None) == "val_run_active_unique"
    # SQLite reports the columns instead of the name of the index.
    table = ValidationRun._meta.db_table
    expected = f"UNIQUE constraint failed: {table}.ingestion_id, {table}.input_digest"
    return (
        getattr(cause, "sqlite_errorname", None) == "SQLITE_CONSTRAINT_UNIQUE"
        and str(cause) == expected
    )


def start_run(ingestion_id, **request) -> StartResult | InProgress:
    """Return the COMPLETE run for these inputs, report one in progress, or start one.

    A refusal raises ``ValidationRefused`` before anything is written. Reuse and
    "in progress" write nothing. A RUNNING run whose lease has expired is set
    FAILED (LEASE_EXPIRED) by a conditional update before a new run starts.
    """
    _require_autocommit()
    resolved = resolve_inputs(ingestion_id, **request)
    for _ in range(_START_ATTEMPTS):
        now = _now()
        existing = _active_run(resolved)
        if existing is not None:
            if existing.status == RunStatus.COMPLETE or existing.lease_expires_at > now:
                return _existing_result(existing)
            _expire(existing, now)
            continue  # whoever expired it, re-read before creating
        token = uuid.uuid4()
        try:
            with transaction.atomic():
                run = ValidationRun.objects.create(
                    ingestion_id=resolved.ingestion_id,
                    input_digest=resolved.input_digest,
                    pinned_inputs=resolved.as_dict(),
                    status=RunStatus.RUNNING,
                    claim_token=token,
                    lease_expires_at=now + timedelta(seconds=LEASE_SECONDS),
                    started_at=now,
                )
        except IntegrityError as error:
            if not _active_run_conflict(error):
                raise
            continue
        return StartResult(STARTED, run, token)
    existing = _active_run(resolved)
    if existing is not None and (
        existing.status == RunStatus.COMPLETE or existing.lease_expires_at > _now()
    ):
        return _existing_result(existing)
    raise RuntimeError("Could not start or find a validation run after repeated contention.")


# --- Fenced writes, lease renewal, failure and completion (§8.4) -----------------------


@contextmanager
def run_write(run_id, claim_token):
    """One write chunk: locked, conditional on RUNNING under this token, then renewed.

    Everything written inside the block commits together with the lease renewal.
    Raises ``RunOwnershipLost`` (and writes nothing) if the claim was lost.
    """
    _require_autocommit()
    with transaction.atomic():
        run = (
            ValidationRun.objects.select_for_update()
            .filter(pk=run_id, status=RunStatus.RUNNING, claim_token=claim_token)
            .first()
        )
        if run is None:
            raise RunOwnershipLost(run_id)
        yield run
        renewed = ValidationRun.objects.filter(
            pk=run_id, status=RunStatus.RUNNING, claim_token=claim_token
        ).update(lease_expires_at=_now() + timedelta(seconds=LEASE_SECONDS))
        if not renewed:
            raise RunOwnershipLost(run_id)


def renew_lease(run_id, claim_token):
    """Extend the lease by LEASE_SECONDS from now; returns the new expiry."""
    _require_autocommit()
    expires = _now() + timedelta(seconds=LEASE_SECONDS)
    updated = ValidationRun.objects.filter(
        pk=run_id, status=RunStatus.RUNNING, claim_token=claim_token
    ).update(lease_expires_at=expires)
    if not updated:
        raise RunOwnershipLost(run_id)
    return expires


def fail_run(
    run_id,
    claim_token,
    code: FailureCode,
    *,
    batch_number: int | None = None,
    position: int | None = None,
    error: Exception | None = None,
) -> None:
    """Set the run FAILED with a controlled code and location; never a raw value.

    LEASE_EXPIRED is set only by a takeover in ``start_run``. For INTERNAL_ERROR
    derive the class from the exception without formatting its message or args.
    """
    _require_autocommit()
    code = FailureCode(code)
    if code == FailureCode.LEASE_EXPIRED:
        raise ValueError("LEASE_EXPIRED is recorded only when another request takes over.")
    error_class = None
    if code == FailureCode.INTERNAL_ERROR:
        if not isinstance(error, Exception):
            raise ValueError("INTERNAL_ERROR requires an exception.")
        error_class = type(error).__name__
        if not _ERROR_CLASS.fullmatch(error_class):
            error_class = "Exception"
    elif error is not None:
        raise ValueError("Only INTERNAL_ERROR accepts an exception.")
    for value in (batch_number, position):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("A failure location is a non-negative integer.")
    if position is not None and batch_number is None:
        raise ValueError("A failure position needs its batch number.")
    updated = ValidationRun.objects.filter(
        pk=run_id, status=RunStatus.RUNNING, claim_token=claim_token
    ).update(
        status=RunStatus.FAILED,
        failure_code=code,
        failure_batch_number=batch_number,
        failure_position=position,
        failure_error_class=error_class,
        finished_at=_now(),
    )
    if not updated:
        raise RunOwnershipLost(run_id)


def _registry_digests_unchanged(pinned: dict) -> bool:
    current = {
        "rules": registries.registry_digest("rules", pinned["rules"]["version"]),
        "thresholds": registries.registry_digest("thresholds", pinned["thresholds"]["version"]),
        "source_profile": registries.registry_digest(
            "source_profile",
            (pinned["source_profile"]["name"], pinned["source_profile"]["version"]),
        ),
        "non_product_list": registries.registry_digest(
            "non_product_list",
            (pinned["non_product_list"]["profile"], pinned["non_product_list"]["version"]),
        ),
    }
    return (
        pinned["rules"]["version"] in registries.ACTIVE_RULES
        and all(current[kind] == pinned[kind]["digest"] for kind in current)
        and pinned["contract_version"] in registries.CONTRACT_VERSIONS
        and pinned["row_key_version"] == registries.PINNED_ROW_KEY_VERSION
        and pinned.get("return_convention") in registries.RETURN_CONVENTIONS
        and pinned["transformation_version"] in registries.EVIDENCE_SCHEMAS
        and registries.EVIDENCE_SCHEMAS[pinned["transformation_version"]].name
        == pinned["evidence_schema"]
    )


def _thresholds(run):
    if not _registry_digests_unchanged(run.pinned_inputs):
        raise RowStageError(code=FailureCode.REGISTRY_DIGEST_CHANGED)
    return registries.THRESHOLDS[run.pinned_inputs["thresholds"]["version"]]


def complete_run(run_id, claim_token, *, row_count: int, summary: Totals) -> ValidationRun:
    """Evaluate dataset checks, then publish the reconciled run under one claim lock."""
    _require_autocommit()
    owned = ValidationRun.objects.filter(
        pk=run_id, status=RunStatus.RUNNING, claim_token=claim_token
    )
    run = owned.first()
    if run is None:
        raise RunOwnershipLost(run_id)
    if type(summary) is not Totals or type(row_count) is not int or row_count < 0:
        raise ValueError("Completion requires row totals and a non-negative count.")

    error = None
    try:
        thresholds = _thresholds(run)
        proof = sealed_proof(run)
        renew_lease(run_id, claim_token)
        decisions = dataset.assess(summary.summary(), proof, thresholds)

        with transaction.atomic():
            locked = owned.select_for_update().first()
            if locked is None:
                raise RunOwnershipLost(run_id)
            thresholds = _thresholds(locked)
            if locked.input_digest != run.input_digest or not links_consistent(locked):
                raise RowStageError()
            counts = summary_counts(summary, row_count, run=locked)
            dataset.publish(locked, counts, thresholds, decisions)
            if not owned.update(
                status=RunStatus.COMPLETE,
                row_count=row_count,
                summary=counts,
                summary_digest=registries.sha256_hex(counts),
                finished_at=_now(),
            ):
                raise RunOwnershipLost(run_id)
            locked.refresh_from_db()
        return locked
    except RunOwnershipLost:
        raise
    except (OperationalError, InterfaceError):
        # Commit outcome may be unknown. Leave recovery to the lease protocol.
        raise OperationalError("Validation interrupted. Check the run before retrying.") from None
    except RowStageError as exc:
        code = exc.code
    except Exception as exc:
        code = FailureCode.INTERNAL_ERROR
        error = exc.with_traceback(None)

    # Any inserts have rolled back. Never overwrite the outcome of a takeover.
    fail_run(run_id, claim_token, code, error=error)
    raise RunFailed(run_id, code)


# --- The read service: COMPLETE runs only (§8.3) ---------------------------------------


def completed_runs(ingestion_id=None):
    runs = ValidationRun.objects.filter(status=RunStatus.COMPLETE)
    return runs if ingestion_id is None else runs.filter(ingestion_id=ingestion_id)


def completed_run(run_id) -> ValidationRun | None:
    return completed_runs().filter(pk=run_id).first()


def completed_row_results(run_id):
    return RowCheckResult.objects.filter(run_id=run_id, run__status=RunStatus.COMPLETE)


def completed_field_findings(run_id):
    return FieldFinding.objects.filter(
        run_id=run_id,
        run__status=RunStatus.COMPLETE,
        result__run_id=F("run_id"),
        result__run__status=RunStatus.COMPLETE,
        result__staged_record_id=F("staged_record_id"),
        result__check_code=F("check_code"),
        result__status="FLAGGED",
    )


def completed_policy_rows(run_id):
    return RowPolicyStatus.objects.filter(run_id=run_id, run__status=RunStatus.COMPLETE)


def completed_dataset_results(run_id):
    return DatasetCheckResult.objects.filter(run_id=run_id, run__status=RunStatus.COMPLETE)
