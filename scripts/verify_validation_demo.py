"""Volume 5 Gate 5.5: owner-run row-by-row check of one validated demo file (SRS §12, T9).

Validates (or reuses the validation of) one demo ingestion that
`scripts.run_presentation_ingestion` has already completed, then compares what
PostgreSQL saved with the demo answer key, entry by entry:

- field findings: (staged row, field, check code, detail);
- flagged and not-assessed row check results, with their blocking reasons;
- holds per row;
- classifications, and classifications that could not be assessed;
- possible duplicates: copy, first row, basis and marks, on both the R07 result
  and the copy's policy row;
- exactly one policy row per staged row.

Each comparison counts how many times each entry was saved, so a finding saved twice
fails even when the set of distinct entries is right. It reports missing, extra,
misplaced (right check and detail on the wrong row or field) and duplicated entries.
A self-test plants one extra copy of an actual finding and must see it reported.

The report holds counts, staged positions and codes only, never cell values or
customer identifiers. Safety: the target must be a disposable dataxai_completion_*
database matching --expected-db/host/port; an explicit write flag is required; the
interpreter must provide the pinned Great Expectations. Nothing is provisioned,
migrated or deleted. Usage, from the repository root:

    python -m scripts.verify_validation_demo --file FILE --manifest MANIFEST
        --summary SUMMARY --ingestion-id UUID
        --expected-db dataxai_completion_NAME --expected-host HOST --expected-port PORT
        --report REPORT.json --authorize-writes
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter
from uuid import UUID

from scripts import validation_verification as verification
from scripts.run_presentation_ingestion import (
    BATCH_SIZE,
    CONVERSION_FAULTS,
    DATE_FAULTS,
    expected_layout,
    require,
    staged_location,
    verify_inputs,
)
from scripts.verify_staging_real_data import _database_guard

# isort: split
# The shared harness module initializes Django before model imports.
import openpyxl
from django.conf import settings
from django.db.models import F

from etl.models import IngestionCompletionProof, StagingBatch
from validation import dataset, runs, service

CUSTOMER = "Customer ID"
EXAMPLES = 10

# The answer key's expected Volume 5 result per manifest code (SRS §12).
R01, R02, R03 = "VALUE_UNREADABLE", "DATE_UNRESOLVED", "INVOICE_NUMBER_REQUIRED"
R05, R06 = "UNIT_PRICE_NEGATIVE", "SIGN_CONFLICT_UNEXPLAINED"
FINDINGS = {
    **{code: (field, R01, detail) for code, (field, detail) in CONVERSION_FAULTS.items()},
    **{code: ("invoice_date", R02, detail) for code, detail in DATE_FAULTS.items()},
    "INVOICE_BLANK": ("invoice_no", R03, None),
    "PRICE_NEGATIVE": ("unit_price", R05, None),
    "SIGN_CONFLICT_SALE": ("quantity", R06, None),
    "SIGN_CONFLICT_RETURN": ("quantity", R06, None),
}
NOT_ASSESSED = {
    "QTY_UNPARSEABLE": (R06, ((R01, "quantity"),)),
    "QTY_FRACTIONAL": (R06, ((R01, "quantity"),)),
    "PRICE_UNPARSEABLE": (R05, ((R01, "unit_price"),)),
    "INVOICE_BLANK": (R06, ((R03, "invoice_no"),)),
}
# Written out independently of the rules registry, so a changed hold is reported.
HOLDS = {
    R01: "HELD_TYPE_UNRESOLVED",
    R02: "HELD_DATE_UNRESOLVED",
    R03: "HELD_INVOICE_MISSING",
    R05: "HELD_PRICE_NEGATIVE",
}
NO_RESULT = {"PRICE_OUTLIER", "URDU_DIGITS", "DATE_SLASH_DMY"}
NON_PRODUCT, DUPLICATE = "NON_PRODUCT", "DUPLICATE_ROW"
KNOWN = {*FINDINGS, *NO_RESULT, NON_PRODUCT, DUPLICATE}
X01, X02 = "EXCLUDED_NON_PRODUCT", "EXCLUDED_UNIDENTIFIED_CUSTOMER"


# --- Pure helpers (tested without a database) ----------------------------------------


def _frozen(value):
    """JSON lists become tuples so that stored entries can be counted."""
    return tuple(_frozen(item) for item in value) if isinstance(value, list) else value


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def read_rows(path: Path, layout: str):
    """Every data row in file order as (sheet, index in sheet, customer blank).

    CSV: one stream, sheet "" and index = data_row. XLSX: every row below the one
    header of each sheet, in workbook order, as the Excel adapter stages them.
    """
    rows = []
    if layout == "csv":
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            require(CUSTOMER in (reader.fieldnames or ()), "CUSTOMER_COLUMN_MISSING")
            for index, line in enumerate(reader):
                rows.append(("", index, _blank(line[CUSTOMER])))
        return rows
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in workbook.sheetnames:
            values = workbook[sheet].iter_rows(values_only=True)
            header = list(next(values, ()))
            require(CUSTOMER in header, "CUSTOMER_COLUMN_MISSING")
            column = header.index(CUSTOMER)
            for index, line in enumerate(values):
                cell = line[column] if column < len(line) else None
                rows.append((sheet, index, _blank(cell)))
    finally:
        workbook.close()
    return rows


def locator(rows, layout: str, sheets: dict, batch_size: int):
    """data_row -> (batch, position), checked against the summary's sheet counts."""
    if layout == "xlsx":
        counted = Counter(sheet for sheet, _, _ in rows)
        require(dict(counted) == sheets and list(counted) == list(sheets), "SHEETS_DIFFER")
    places = []
    for sheet, index, _ in rows:
        line = {"data_row": index, "sheet": sheet, "sheet_row": index + 2}
        places.append(staged_location(line, layout, sheets, batch_size))
    return places


def check_manifest_coordinates(lines, rows, layout: str) -> None:
    """Every manifest line must point at the row the file actually holds there."""
    for line in lines:
        require(line["code"] in KNOWN, "MANIFEST_CODE_UNKNOWN")
        data_row = int(line["data_row"])
        require(0 <= data_row < len(rows), "MANIFEST_ROW_OUTSIDE_FILE")
        require(int(line["csv_line"]) == data_row + 2, "MANIFEST_CSV_LINE_MISMATCH")
        if layout == "xlsx":
            sheet, index, _ = rows[data_row]
            require(
                (line["sheet"], int(line["sheet_row"])) == (sheet, index + 2),
                "MANIFEST_SHEET_COORDINATES_MISMATCH",
            )
        if line["code"] == DUPLICATE:
            require(int(line["reference_row"]) == data_row - 1, "MANIFEST_REFERENCE_MISMATCH")
        else:
            require(line["reference_row"] == "", "MANIFEST_REFERENCE_UNEXPECTED")


def expected_entries(lines, rows, places) -> dict:
    """The expected multiset of every compared kind, keyed by staged position."""
    expected = {kind: Counter() for kind in KINDS}
    expected["policy_rows"].update((place,) for place in places)
    events = Counter()
    for line in lines:
        code, data_row = line["code"], int(line["data_row"])
        place = places[data_row]
        events[place] += code != NON_PRODUCT
        if code in FINDINGS:
            field, check, detail = FINDINGS[code]
            expected["field_findings"][place, field, check, detail] += 1
            expected["flagged_results"][place, check] += 1
            if check in HOLDS:
                expected["holds"][place, HOLDS[check]] += 1
        if code in NOT_ASSESSED:
            check, blocked = NOT_ASSESSED[code]
            expected["not_assessed_results"][place, check, blocked] += 1
        if code == NON_PRODUCT:
            expected["classifications"][place, X01] += 1
        if code == DUPLICATE:
            first = places[int(line["reference_row"])]
            expected["duplicate_results"][place, first, "CONFIRMED", ()] += 1
            expected["duplicate_links"][place, first] += 1
    # Presentation spec §6: at most one fault or condition per clean row.
    require(all(count <= 1 for count in events.values()), "MANIFEST_TWO_EVENTS_ON_ONE_ROW")
    for (_, _, blank), place in zip(rows, places, strict=True):
        if blank:
            expected["classifications"][place, X02] += 1
    return expected


# kind -> the part of an entry that stays the same when it is only misplaced.
KINDS = {
    "field_findings": lambda entry: entry[2:],
    "flagged_results": lambda entry: entry[1:],
    "not_assessed_results": lambda entry: entry[1:],
    "holds": lambda entry: entry[1:],
    "classifications": lambda entry: entry[1:],
    "classifications_not_assessed": lambda entry: entry[1:],
    "duplicate_results": lambda entry: entry[0],
    "duplicate_links": lambda entry: entry[0],
    "policy_rows": lambda entry: (),
}


def _shown(entry):
    return [_shown(item) if isinstance(item, tuple) else item for item in entry]


def compare_multisets(expected: Counter, actual: Counter, same) -> dict:
    """Missing, extra, misplaced and duplicated entries, each saved count included.

    An entry found more often than expected (or more than once when unexpected) is
    duplicated. An unexpected entry and a missing one with the same check and detail
    are one misplaced entry.
    """
    missing, extra = Counter(), Counter()
    duplicated = []
    for entry in sorted(expected.keys() | actual.keys(), key=repr):
        want, got = expected[entry], actual[entry]
        allowed = max(want, 1)
        if got > allowed:
            duplicated.extend([entry] * (got - allowed))
        if want > got:
            missing[entry] = want - got
        elif want == 0 and got:
            extra[entry] = 1
    misplaced = []
    groups = {}
    for entry in sorted(missing.keys() | extra.keys(), key=repr):
        groups.setdefault(same(entry), []).append(entry)
    for members in groups.values():
        lost = [entry for entry in members for _ in range(missing[entry])]
        found = [entry for entry in members for _ in range(extra[entry])]
        for want, got in zip(lost, found, strict=False):
            misplaced.append((want, got))
            missing[want] -= 1
            extra[got] -= 1
    missing, extra = +missing, +extra
    return {
        "passed": not (missing or extra or misplaced or duplicated),
        "expected": sum(expected.values()),
        "saved": sum(actual.values()),
        "missing": sum(missing.values()),
        "extra": sum(extra.values()),
        "misplaced": len(misplaced),
        "duplicated": len(duplicated),
        "first_missing": [_shown(e) for e in sorted(missing, key=repr)[:EXAMPLES]],
        "first_extra": [_shown(e) for e in sorted(extra, key=repr)[:EXAMPLES]],
        "first_misplaced": [
            {"expected": _shown(want), "saved": _shown(got)} for want, got in misplaced[:EXAMPLES]
        ],
        "first_duplicated": [_shown(e) for e in duplicated[:EXAMPLES]],
    }


def planted_copy_detected(expected: Counter, actual: Counter, same) -> bool:
    """SRS §12: one extra copy of a saved entry must be reported as duplicated."""
    if not actual:
        return False
    planted = actual.copy()
    planted[min(actual, key=repr)] += 1
    before = compare_multisets(expected, actual, same)
    after = compare_multisets(expected, planted, same)
    return (
        set(planted) == set(actual)
        and after["duplicated"] == before["duplicated"] + 1
        and not after["passed"]
    )


# --- What PostgreSQL saved -----------------------------------------------------------


def _place(prefix=""):
    return (f"{prefix}staged_record__batch__batch_number", f"{prefix}staged_record__row_position")


def saved_entries(run_id) -> dict:
    """Read the committed records of one COMPLETE run into the same multisets."""
    actual = {kind: Counter() for kind in KINDS}
    for batch, position, field, check, detail in (
        runs.completed_field_findings(run_id)
        .values_list(*_place(), "field", "check_code", "detail")
        .iterator(chunk_size=5000)
    ):
        actual["field_findings"][(batch, position), field, check, detail] += 1
    for row in (
        runs.completed_row_results(run_id)
        .values_list(
            *_place(),
            "status",
            "check_code",
            "blocked_by",
            *_place("first_"),
            "duplicate_basis",
            "unconfirmed_fields",
        )
        .iterator(chunk_size=5000)
    ):
        batch, position, status, check, blocked, first_batch, first_position, basis, marks = row
        place = (batch, position)
        if status == "FLAGGED":
            actual["flagged_results"][place, check] += 1
        elif status == "NOT_ASSESSED":
            actual["not_assessed_results"][place, check, _frozen(blocked)] += 1
        else:
            first = (first_batch, first_position)
            actual["duplicate_results"][place, first, basis, _frozen(marks)] += 1
    for row in (
        runs.completed_policy_rows(run_id)
        .values_list(
            *_place(),
            "holds",
            "exclusions",
            "classifications_not_assessed",
            "duplicate_of__batch__batch_number",
            "duplicate_of__row_position",
        )
        .iterator(chunk_size=5000)
    ):
        batch, position, holds, exclusions, unassessed, first_batch, first_position = row
        place = (batch, position)
        actual["policy_rows"][(place,)] += 1
        actual["holds"].update((place, hold) for hold in holds)
        actual["classifications"].update((place, code) for code in exclusions)
        actual["classifications_not_assessed"].update(
            (place, *_frozen(item)) for item in unassessed
        )
        if first_batch is not None:
            actual["duplicate_links"][place, (first_batch, first_position)] += 1
    return actual


def stored_locations_agree(run_id, ingestion_id) -> bool:
    """Every stored copy of a location equals its staged record, in this ingestion."""
    for records in (runs.completed_row_results(run_id), runs.completed_policy_rows(run_id)):
        if records.exclude(
            staged_record__batch__ingestion_id=ingestion_id,
            staged_record__batch__batch_number=F("batch_number"),
            staged_record__row_position=F("position"),
        ).exists():
            return False
    return True


# --- The owner-run procedure -----------------------------------------------------------


def require_demo_binding(ingestion_id, path, layout, digest, rows, sheets):
    """Match the locally verified bytes and layout before validation can claim a run."""
    expected = expected_layout(layout, path.name, rows, sheets, BATCH_SIZE)
    proof = (
        IngestionCompletionProof.objects.select_related("ingestion").filter(pk=ingestion_id).first()
    )
    require(verification.receipt_matches(proof, rows, len(expected)), "INGESTION_NOT_SEALED")
    require(
        proof.source_reference == path.name
        and proof.snapshot_sha256 == digest
        and proof.source_kind == ("CSV" if layout == "csv" else "EXCEL")
        and proof.transformation_version == verification.VERSION
        and proof.batch_size == BATCH_SIZE
        and verification.profile_matches(proof.configuration, verification.DEMO_PROFILE)
        and (layout == "csv" or verification.all_sheets(proof.parser_recipe)),
        "INGESTION_FILE_DIFFERS",
    )
    staged = StagingBatch.objects.filter(ingestion_id=ingestion_id).order_by("batch_number")
    actual = list(staged.values_list("batch_number", "source_name", "row_count"))
    require(actual == expected, "BATCH_LAYOUT_MISMATCH")


def run(args, report):
    require(args.authorize_writes, "WRITE_AUTHORIZATION_REQUIRED")
    require(re.fullmatch(r"dataxai_completion_[a-z0-9_]+", args.expected_db), "UNSAFE_TARGET")
    _database_guard(args)
    unavailable = dataset.gx_unavailable()
    require(unavailable is None, unavailable or "GX_UNAVAILABLE")
    path, manifest, summary_path = args.file, args.manifest, args.summary
    require(path.is_file() and manifest.is_file() and summary_path.is_file(), "INPUT_MISSING")
    layout = path.suffix.lower().lstrip(".")
    require(layout in ("csv", "xlsx"), "UNSUPPORTED_LAYOUT")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    verify_inputs(path, manifest, summary)
    sheets = dict(summary["sheets"]) if layout == "xlsx" else {}
    rows = read_rows(path, layout)
    require(len(rows) == summary["counts"]["file_rows"], "FILE_ROWS_DIFFER")
    with manifest.open(encoding="utf-8", newline="") as handle:
        lines = list(csv.DictReader(handle))
    check_manifest_coordinates(lines, rows, layout)
    places = locator(rows, layout, sheets, BATCH_SIZE)
    expected = expected_entries(lines, rows, places)
    report["manifest_events"] = dict(sorted(Counter(line["code"] for line in lines).items()))
    report["blank_customer_rows"] = sum(blank for _, _, blank in rows)

    verify_inputs(path, manifest, summary)
    require_demo_binding(
        args.ingestion_id, path, layout, summary["files"][path.name], len(rows), sheets
    )
    report["staged_layout_matches"] = True
    report["snapshot_matches"] = True

    started = perf_counter()
    result = service.validate_ingestion(args.ingestion_id)
    report["validation_seconds"] = round(perf_counter() - started, 3)
    report["run_id"] = result.get("run_id")
    report["run_status"] = result.get("status")
    if result.get("status") != "COMPLETE":
        report["failure_code"] = result.get("failure_code")
        report["status"] = "MISMATCH"
        return
    again = service.validate_ingestion(args.ingestion_id)
    report["repeat_reuses_run"] = (again["run_id"], again["summary_digest"]) == (
        result["run_id"],
        result["summary_digest"],
    )
    run_id = UUID(result["run_id"])
    report["stored_locations_agree"] = stored_locations_agree(run_id, args.ingestion_id)
    actual = saved_entries(run_id)
    comparisons = {
        kind: compare_multisets(expected[kind], actual[kind], same) for kind, same in KINDS.items()
    }
    report["comparisons"] = comparisons
    report["planted_copy_detected"] = planted_copy_detected(
        expected["field_findings"], actual["field_findings"], KINDS["field_findings"]
    )
    checks = {item["check_code"]: item["status"] for item in result["summary"]["dataset_checks"]}
    links = sum(expected["duplicate_links"].values())
    counted = result["summary"]["duplicates"]
    report["summary_duplicates_match"] = (
        counted.get("confirmed") == links and counted.get("not_confirmed") == 0
    )
    report["ds01_passed"] = checks.get("DS01") == "PASSED"
    verified = (
        report["staged_layout_matches"]
        and report["repeat_reuses_run"]
        and report["stored_locations_agree"]
        and all(item["passed"] for item in comparisons.values())
        and report["planted_copy_detected"]
        and report["summary_duplicates_match"]
        and report["ds01_passed"]
    )
    report["status"] = "VERIFIED" if verified else "MISMATCH"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Owner-run demo validation, row by row.")
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--ingestion-id", type=UUID, required=True)
    parser.add_argument("--expected-db", required=True)
    parser.add_argument("--expected-host", required=True)
    parser.add_argument("--expected-port", type=int, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--authorize-writes", action="store_true")
    args = parser.parse_args(argv)
    require(not args.report.resolve().is_relative_to(settings.BASE_DIR), "REPORT_INSIDE_REPOSITORY")
    report = {
        "schema": "validation-demo-v1",
        "file": args.file.name,
        "ingestion": str(args.ingestion_id),
    }
    with args.report.open("x", encoding="utf-8") as output:
        try:
            run(args, report)
        except Exception as exc:  # noqa: BLE001 - recorded, never printed with values
            verification.record_failure(report, exc)
        json.dump(report, output, indent=2, allow_nan=False)
    print(f"{report['status']}: demo validation, run {report.get('run_id')}")
    return 0 if report["status"] == "VERIFIED" else 1


if __name__ == "__main__":
    sys.exit(main())
