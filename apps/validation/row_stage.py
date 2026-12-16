"""Internal row processing. Publication requires the dataset checks in complete_run."""

from dataclasses import dataclass, field
from uuid import UUID

from django.db import InterfaceError, OperationalError

from etl.row_keys import ReadingTracker, RowKeyError

from . import registries, runs, writer
from .codes import CheckCode, DuplicateBasis, FailureCode, RunStatus
from .duplicates import first_count
from .exceptions import RunFailed, RunOwnershipLost
from .handoff import RowStageError, read_batch, sealed_proof
from .models import ValidationRun
from .policy import Totals


@dataclass(frozen=True, slots=True)
class PendingRows:
    """Private continuation for the claimant. All row records are still invisible."""

    run_id: UUID
    claim_token: UUID = field(repr=False)
    totals: Totals = field(repr=False)


def stage_rows(ingestion_id, **request):
    claim = runs.start_run(ingestion_id, **request)
    if claim.outcome != runs.STARTED:
        return claim
    return _process_claim(claim)


def _process_claim(claim):
    run, token = claim.run, claim.claim_token
    number = position = error = None
    tracker, totals = ReadingTracker(), Totals()
    try:
        if not runs._registry_digests_unchanged(run.pinned_inputs):
            raise RowStageError(code=FailureCode.REGISTRY_DIGEST_CHANGED)
        proof = sealed_proof(run)
        rules = writer.Rules.pinned(run.pinned_inputs)
        for number in range(proof.staged_batches):
            runs.renew_lease(run.pk, token)
            batch = read_batch(proof, number)
            runs.renew_lease(run.pk, token)
            writer.write_batch(claim, batch, rules, tracker, totals, source_kind=proof.source_kind)
            del batch
        number = None
        if (
            totals.rows != proof.staged_rows
            or totals.counts["safe"] != proof.safe_rows
            or totals.counts["unresolved"] != proof.unresolved_rows
            or totals.counts["batches"] != proof.staged_batches
        ):
            raise RowStageError()
        totals.counts["first_rows"] = first_count(run.pk)
        totals.readings = tracker.notices()
        totals.precision = tracker.precision_notices()
        totals.summary()
        return PendingRows(run.pk, token, totals)
    except (RunOwnershipLost, RunFailed):
        raise
    except (OperationalError, InterfaceError):
        # No second write on an uncertain connection. The lease permits recovery.
        raise OperationalError("Validation interrupted. Check the run before retrying.") from None
    except RowStageError as exc:
        code, position, error = exc.code, exc.position, exc.internal
        if exc.batch is not None:
            number = exc.batch
    except RowKeyError:
        code = FailureCode.HANDOFF_RECONCILIATION_FAILED
    except Exception as exc:
        code = FailureCode.INTERNAL_ERROR
        error = exc.with_traceback(None)
    # Outside the failed chunk's transaction and exception context.
    runs.fail_run(run.pk, token, code, batch_number=number, position=position, error=error)
    raise RunFailed(run.pk, code)


PAIR_SAMPLE_LIMIT = 20


def duplicate_samples(run_id):
    """Return only positions and reasons. Sampling never changes candidate totals."""
    if runs.completed_run(run_id) is None:
        return None
    matches = runs.completed_row_results(run_id).filter(check_code=CheckCode.POSSIBLE_DUPLICATE)
    samples = {}
    for basis in DuplicateBasis:
        pairs = (
            matches.filter(duplicate_basis=basis)
            .order_by("batch_number", "position")
            .values_list(
                "batch_number",
                "position",
                "first_staged_record__batch__batch_number",
                "first_staged_record__row_position",
                "unconfirmed_fields",
            )[:PAIR_SAMPLE_LIMIT]
        )
        samples[basis.value] = [
            {
                "candidate": {"batch": batch, "position": pos},
                "first": {"batch": first_batch, "position": first_pos},
                "unconfirmed_fields": marks,
            }
            for batch, pos, first_batch, first_pos, marks in pairs
        ]
    return samples


def failure_report(run_id):
    """An explicit allowlist. A refusal has no run and a failed run has no counts."""
    record = (
        ValidationRun.objects.filter(pk=run_id, status=RunStatus.FAILED)
        .values(
            "id",
            "pinned_inputs",
            "input_digest",
            "status",
            "failure_code",
            "failure_batch_number",
            "failure_position",
        )
        .first()
    )
    if record is None:
        return None
    if registries.sha256_hex(record["pinned_inputs"]) != record.pop("input_digest"):
        record["pinned_inputs"] = {}
    record["run_id"] = str(record.pop("id"))
    record["message"] = "No results: the run failed. No counts are published."
    return record
