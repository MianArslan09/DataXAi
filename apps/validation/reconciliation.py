"""Reconcile §4.2 inside the existing completion lock. Never materialize row keys."""

from itertools import groupby
from operator import itemgetter

from etl.models import StagingBatch, StagingRecord
from etl.transforms import CONVERSION_CODE_FIELDS, ConversionIssueCode, DateIssueCode

from . import registries
from .codes import CheckCode, CheckStatus, ClassificationCode, HoldCode
from .duplicates import first_count
from .handoff import RowStageError, sealed_proof
from .models import FieldFinding, RowCheckResult, RowPolicyStatus
from .policy import Totals, buckets
from .row_checks import R01, R02, R03, R04, R05, R06, Assessment, blockers, holds_for

_FIELDS = {
    R03: ("invoice_no",),
    R04: ("stock_code", "quantity", "unit_price"),
    R05: ("unit_price",),
    R06: ("quantity",),
}


def _check_field(code, name, detail):
    if code == R01:
        return name in CONVERSION_CODE_FIELDS[ConversionIssueCode(detail)]
    if code == R02:
        return name == "invoice_date" and bool(DateIssueCode(detail))
    return detail is None and name in _FIELDS[code]


def _saved_results(run_id):
    results = (
        RowCheckResult.objects.filter(run_id=run_id)
        .order_by("batch_number", "position", "check_code", "field_findings__field")
        .values_list(
            "batch_number",
            "position",
            "staged_record_id",
            "source_name",
            "check_code",
            "status",
            "blocked_by",
            "duplicate_basis",
            "field_findings__field",
            "field_findings__detail",
            "field_findings__fault_type",
        )
    )
    yield from groupby(results.iterator(chunk_size=2000), key=itemgetter(0, 1))


def _assessment(records, staged_id, source, holds, excluded, unassessed, definitions):
    findings, blocked = [], {}
    basis = None
    for _, _, parent, label, code, status, reasons, match, name, detail, fault in records:
        if parent != staged_id or label != source:
            raise RowStageError()
        code = CheckCode(code)
        if status == CheckStatus.NOT_ASSESSED:
            if name is not None:
                raise RowStageError()
            blocked[code] = reasons
        elif reasons != []:
            raise RowStageError()
        elif status == CheckStatus.POSSIBLE_DUPLICATE:
            if name is not None:
                raise RowStageError()
            basis = match
        elif (
            status != CheckStatus.FLAGGED
            or name is None
            or definitions[code]["fault_type"] != fault
            or not _check_field(code, name, detail)
        ):
            raise RowStageError()
        else:
            findings.append((code, name, detail))

    dependencies = blockers(findings)
    checks = tuple((c, pairs) for c, pairs in dependencies.items() if isinstance(c, CheckCode))
    classes = tuple(
        (c, pairs) for c, pairs in dependencies.items() if isinstance(c, ClassificationCode)
    )
    expected_holds = holds_for(findings, definitions, HoldCode.HELD_TIMEZONE_UNKNOWN in holds)
    exclusions = tuple(code for code in ClassificationCode if code in excluded)
    if (
        blocked != {c: [list(pair) for pair in pairs] for c, pairs in checks}
        or unassessed != [[c, [list(pair) for pair in pairs]] for c, pairs in classes]
        or type(holds) is not list
        or sorted(holds) != sorted(expected_holds)
        or excluded != list(exclusions)
        or any(c in dependencies for c in exclusions)
    ):
        raise RowStageError()
    row = Assessment(
        findings=tuple(findings),
        blocked=checks,
        excluded=exclusions,
        unassessed=classes,
        holds=expected_holds,
    )
    return row, basis


def _from_storage(run, proof):
    catalogue = registries.RULES[run.pinned_inputs["rules"]["version"]].definitions
    definitions = {rule["code"]: rule for rule in catalogue["row_checks"]}
    totals = Totals()
    policies = (
        RowPolicyStatus.objects.filter(run_id=run.pk)
        .order_by("batch_number", "position")
        .values_list(
            "batch_number",
            "position",
            "staged_record_id",
            "holds",
            "exclusions",
            "classifications_not_assessed",
            "passes_v5_publication_checks",
            "passes_v5_product_demand_checks",
            "passes_v5_customer_value_checks",
        )
        .iterator(chunk_size=2000)
    )
    results = _saved_results(run.pk)
    group = next(results, None)
    batches = (
        StagingBatch.objects.filter(ingestion_id=run.ingestion_id)
        .order_by("batch_number")
        .values_list("batch_number", "row_count", "source_name")
    )
    for number, size, source in batches.iterator():
        if number != totals.counts["batches"]:
            raise RowStageError()
        totals.counts["batches"] += 1
        for pos in range(size):
            saved = next(policies, None)
            if saved is None or saved[:2] != (number, pos):
                raise RowStageError()
            # links_consistent already bound each saved position to this import.
            _, _, staged_id, holds, excluded, unassessed, *flags = saved
            if group is not None and group[0] == (number, pos):
                row, basis = _assessment(
                    group[1], staged_id, source, holds, excluded, unassessed, definitions
                )
                group = next(results, None)
            else:
                row, basis = _assessment(
                    (), staged_id, source, holds, excluded, unassessed, definitions
                )
            decisions = buckets(row, catalogue["uses"])
            if flags != [decision == "passes" for decision in decisions]:
                raise RowStageError()
            totals.add(row, decisions, basis)

    if (
        group is not None
        or next(policies, None) is not None
        or totals.counts["batches"] != proof.staged_batches
        or totals.rows != proof.staged_rows
        or StagingRecord.objects.filter(batch__ingestion_id=run.ingestion_id).count() != totals.rows
        or FieldFinding.objects.filter(run_id=run.pk).count() != totals.counts["findings"]
    ):
        raise RowStageError()
    totals.counts["safe"] = proof.safe_rows
    totals.counts["unresolved"] = proof.unresolved_rows
    totals.counts["first_rows"] = first_count(run.pk)
    return totals


def reconcile_totals(run, supplied, row_count):
    proof = sealed_proof(run)
    if row_count != proof.staged_rows:
        raise RowStageError()
    try:
        stored = _from_storage(run, proof)
        if supplied.counts != stored.counts:
            raise RowStageError()
        # Reading evidence exists only while iterating keys. Validate the two
        # typed notice lists without retaining or regenerating a second key set.
        stored.readings = supplied.readings
        stored.precision = supplied.precision
        return stored.summary()
    except (TypeError, KeyError, ValueError) as error:
        raise RowStageError() from error
