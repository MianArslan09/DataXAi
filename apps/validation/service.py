"""Public validation service. No private claim or finding leaves the engine."""

from . import registries, row_stage, runs
from .exceptions import RunFailed, RunOwnershipLost
from .integrity import _marks
from .policy import CHECKS, POLICY_HEADING, describe_rate


def _dataset_matches(run):
    expected = {("DS01", ""), ("DS02", ""), *(("DS03", code.value) for code in CHECKS)}
    entries = run.summary.get("dataset_checks", [])
    saved = {
        (item.check_code, item.subject): (
            item.status,
            None if item.measured_value is None else float(item.measured_value),
            float(item.threshold),
        )
        for item in runs.completed_dataset_results(run.pk)
    }
    reported = {
        (item["check_code"], item["subject"]): (
            item["status"],
            item["measured_value"],
            item["threshold"],
        )
        for item in entries
    }
    return len(entries) == len(expected) and saved.keys() == expected and reported == saved


def completed_report(run_id):
    """Render the committed counts and bounded samples. Never query raw findings."""
    run = runs.completed_run(run_id)
    if run is None:
        return None
    if run.pinned_inputs["rules"]["version"] not in registries.ACTIVE_RULES:
        raise ValueError("A historical row run cannot supply a dataset report.")
    if (
        registries.sha256_hex(run.pinned_inputs) != run.input_digest
        or registries.sha256_hex(run.summary) != run.summary_digest
        or run.summary.get("rows") != run.row_count
        or not _dataset_matches(run)
    ):
        raise ValueError("The stored validation report is inconsistent.")
    samples = row_stage.duplicate_samples(run_id)
    for basis, pairs in samples.items():
        count = run.summary["duplicates"][basis.lower()]
        if len(pairs) != min(count, row_stage.PAIR_SAMPLE_LIMIT) or any(
            _marks(pair["unconfirmed_fields"]) is None for pair in pairs
        ):
            raise ValueError("The duplicate samples are inconsistent.")
    return {
        "run_id": str(run.pk),
        "status": run.status,
        "pinned_inputs": run.pinned_inputs,
        "input_digest": run.input_digest,
        "summary": run.summary,
        "summary_digest": run.summary_digest,
        "pass_rates": {code: describe_rate(check) for code, check in run.summary["checks"].items()},
        "classification_headings": {
            "EXCLUDED_NON_PRODUCT": "Classified as non-product (includes held rows)",
            "EXCLUDED_UNIDENTIFIED_CUSTOMER": (
                "Classified as unidentified customer (includes held rows)"
            ),
        },
        "policy_heading": POLICY_HEADING,
        "excluded_bucket": "Excluded, would otherwise pass",
        "duplicate_samples": samples,
        "duplicate_explanation": (
            "R07 keeps both sales and adds no fault or hold. Volume 6 decides how to use "
            "repeated purchases. Counts cover all pairs. Samples are limited per group. "
            "Reading and precision notices describe what staging cannot establish."
        ),
    }


def validate_ingestion(ingestion_id, **request):
    """Run or reuse validation. A refusal raises ValidationRefused before any write."""
    try:
        result = row_stage.stage_rows(ingestion_id, **request)
        if isinstance(result, runs.InProgress):
            return {"run_id": str(result.run_id), "status": runs.IN_PROGRESS}
        if isinstance(result, row_stage.PendingRows):
            run = runs.complete_run(
                result.run_id,
                result.claim_token,
                row_count=result.totals.rows,
                summary=result.totals,
            )
        else:
            run = result.run
    except (RunFailed, RunOwnershipLost) as exc:
        failure = row_stage.failure_report(exc.run_id)
        if failure is None:
            raise
        return failure
    return completed_report(run.pk)
