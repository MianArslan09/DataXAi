"""Storage integrity checks under the run lock, before publishing any rows."""

from django.db.models import Exists, F, OuterRef, Q, Subquery

from etl.transforms import TARGET_COLUMNS

from .codes import CheckCode
from .models import RowCheckResult, RowPolicyStatus, ValidationRun
from .policy import Totals
from .reconciliation import reconcile_totals


def summary_counts(summary: Totals, row_count: int, *, run: ValidationRun) -> dict:
    """Recount typed totals under the completion lock. No flat summary can bypass it."""
    if type(summary) is not Totals:
        raise ValueError("Expected row totals.")
    return reconcile_totals(run, summary, row_count)


def _marks(value) -> set[tuple[str, str]] | None:
    """Validate the stored, distinct (target field, reason) pairs, never cell values."""
    if not isinstance(value, list):
        return None
    marks = set()
    for pair in value:
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or pair[0] not in TARGET_COLUMNS
            or pair[1] not in ("precision", "spelling")
        ):
            return None
        marks.add((pair[0], pair[1]))
    return marks if len(marks) == len(value) else None


def links_consistent(run: ValidationRun) -> bool:
    """Check the stored relationships without computing keys or choosing matches.

    The claim lock serializes this with chunk writes. Only the database compares
    digests. Stream marks in bounded batches, including those on first rows.
    """
    policies = RowPolicyStatus.objects.filter(run_id=run.pk)
    results = RowCheckResult.objects.filter(run_id=run.pk)
    for records in (policies, results):
        if records.exclude(
            staged_record__batch__ingestion_id=run.ingestion_id,
            staged_record__batch__batch_number=F("batch_number"),
            staged_record__row_position=F("position"),
        ).exists():
            return False

    marked = policies.exclude(key_marks=[]).values_list("key_marks", flat=True)
    if any(_marks(value) is None for value in marked.iterator(chunk_size=1000)):
        return False

    candidates = policies.filter(duplicate_of__isnull=False)
    reported = results.filter(check_code=CheckCode.POSSIBLE_DUPLICATE)
    # Both sides are unique per (run, staged record). Check both directions.
    if reported.filter(
        ~Exists(
            candidates.filter(
                staged_record_id=OuterRef("staged_record_id"),
                duplicate_of_id=OuterRef("first_staged_record_id"),
            )
        )
    ).exists():
        return False

    first = policies.filter(
        Q(batch_number__lt=OuterRef("batch_number"))
        | Q(batch_number=OuterRef("batch_number"), position__lt=OuterRef("position")),
        staged_record_id=OuterRef("duplicate_of_id"),
        duplicate_of__isnull=True,
        duplicate_key=OuterRef("duplicate_key"),
    )
    result = reported.filter(staged_record_id=OuterRef("staged_record_id"))
    links = candidates.annotate(
        first_marks=Subquery(first.values("key_marks")[:1]),
        pair_marks=Subquery(result.values("unconfirmed_fields")[:1]),
    ).values_list("key_marks", "first_marks", "pair_marks")
    for own, original, combined in links.iterator(chunk_size=1000):
        left, right, saved = _marks(own), _marks(original), _marks(combined)
        # A missing first policy or corresponding result gives SQL NULL.
        if left is None or right is None or saved != (left | right):
            return False
    return True
