"""Volume 4.9 Gate 3: hand-off conformance against disposable PostgreSQL.

Evidence for docs/etl-validation-handoff.md (contract etl-validation-handoff-v1).
Test-only. The reader below follows the contract's reading recipe and uses only its
entry points (C8): read-only model queries, load_source_batch, the public transforms
and the public serializer. Nothing here changes production code.

- P1 / C1: discovery finds only sealed COMPLETE CSV/XLSX imports.
- P2 / C2, C3, C5: every staged position joins exactly once to the bound attempt's
  result, and traces to its staged record and source.
- C3: re-interpretation reproduces every stored outcome and evidence, and the staged
  content fingerprint.
- P3 / G3-1, option (a) of D15: on stored data, the documented converter call keeps
  the readable negative price of a row with an impossible date, and passes the
  two-part equality check: the seven non-date fields against the stored conversion
  issues and the date step's typed values, then the stored date outcomes separately.
- P4 / G3-2: a legacy date-outcome-v1 import reads the same way.
- SRS T21: a header-only CSV has one empty batch; a header-only XLSX selection none.
- P7 / C9: the whole read path issues no INSERT, UPDATE or DELETE.
"""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import connections
from django.test.utils import CaptureQueriesContext

from etl import ingestion_completion as service
from etl.models import (
    IngestionCompletionProof,
    StagingBatch,
    StagingIngestion,
    StagingRecord,
    TransformationAttempt,
    TransformationRecordResult,
)
from etl.serialization import encode_source_batch, fingerprint_source_batch
from etl.sources.contract import CANONICAL_COLUMNS
from etl.staging_reader import load_source_batch
from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_source_snapshots import workbook
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from etl.tests.test_validation_handoff import (
    BLANKS,
    CLEAN,
    DATE_ONLY,
    E6,
    EXCEL_FLOATS,
    NON_DATE,
    PK,
    PRICE_ONLY,
    TRIPLE,
    same,
    typed_without_dates,
)
from etl.transforms import (
    AliasMapper,
    BusinessRules,
    DateNormalizer,
    SourceDateProfile,
    uses_row_conversion,
)

LEGACY = "pipeline-v1"  # the legacy version the Gate 4 tests use
CSV_ROWS = [CLEAN, E6, TRIPLE, PRICE_ONLY, DATE_ONLY, BLANKS]  # batches of 4 and 2
# Expected (batches, rows): CSV 6 rows in batches of 4; XLSX sheets of 3 and 2 rows,
# batches of 2 per sheet. In both, E6 is position 1 of batch 0.
SHAPE = {"CSV": (2, 6), "EXCEL": (3, 5)}
WRITES = ("INSERT", "UPDATE", "DELETE")


def write_csv(path, rows):
    lines = [",".join(CANONICAL_COLUMNS)]
    for row in rows:
        cells = ["" if value is None else str(value) for value in row]
        lines.append(",".join(f'"{cell}"' if "," in cell else cell for cell in cells))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def bind_and_complete(path, kind, scope, version):
    ingestion = StagingIngestion.objects.create(source_kind=kind, source_reference=path.name)
    service.bind_file_ingestion(
        ingestion_id=ingestion.pk,
        input_path=path,
        scope=scope,
        execution_key=uuid4(),
        profile=PK,
        transformation_version=version,
    )
    service.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=60)
    return ingestion.pk


def dirty_import(kind, tmp_path, version):
    if kind == "CSV":
        path = write_csv(tmp_path / "dirty.csv", CSV_ROWS)
        return bind_and_complete(path, "CSV", service.CsvScope(path.name, 4), version)
    header = list(CANONICAL_COLUMNS)
    # Two sheets; batches of 2, so "Sales" gives two batches and "More" one.
    book = workbook(
        tmp_path, {"Sales": [header, CLEAN, E6, EXCEL_FLOATS], "More": [header, TRIPLE, BLANKS]}
    )
    return bind_and_complete(book, "EXCEL", service.ExcelScope(book.name, 2), version)


# --- The reading recipe of the contract (test-only) -------------------------------------


def sealed_imports(candidates):
    """C1: sealed COMPLETE CSV/XLSX imports among the given ingestion ids."""
    return set(
        StagingIngestion.objects.filter(
            pk__in=candidates,
            status="COMPLETE",
            source_kind__in=("CSV", "EXCEL"),
            completion_proof__sealed_at__isnull=False,
            completion_proof__receipt_digest__isnull=False,
        ).values_list("pk", flat=True)
    )


def read_import(ingestion_id):
    """C2, C3: each batch in order, with the bound attempt's results by position."""
    proof = IngestionCompletionProof.objects.select_related("ingestion").get(pk=ingestion_id)
    profile = SourceDateProfile(**proof.configuration["date_profile"])
    batches = []
    for number in range(proof.ingestion.final_batch_count):
        source = load_source_batch(ingestion_id=ingestion_id, batch_number=number)
        attempt = TransformationAttempt.objects.get(
            batch__ingestion_id=ingestion_id,
            batch__batch_number=number,
            attempt_key=proof.execution_key,
        )
        results = list(
            TransformationRecordResult.objects.filter(attempt=attempt)
            .order_by("staged_record__row_position")
            .values_list(
                "staged_record__row_position",
                "staged_record_id",
                "staged_record__batch__source_name",
                "outcome",
                "interpretation_evidence",
            )
        )
        batches.append((attempt, source, results))
    return proof, profile, batches


def date_fields(evidence):
    return evidence["timezone_status"], evidence["timezone_origin"], evidence["issue_code"]


def reinterpreted_date_fields(result, position):
    evidence = result.date_evidence[position]
    issue = {item.row.position: item.code.value for item in result.issues}.get(position)
    return evidence.timezone_status.value, evidence.timezone_origin, issue


def stored_state(ingestion_id):
    return (
        list(
            StagingBatch.objects.filter(ingestion_id=ingestion_id)
            .order_by("batch_number")
            .values_list("batch_number", "content_hash", "header")
        ),
        list(
            TransformationAttempt.objects.filter(batch__ingestion_id=ingestion_id)
            .order_by("pk")
            .values()
        ),
        list(
            TransformationRecordResult.objects.filter(batch__ingestion_id=ingestion_id)
            .order_by("pk")
            .values()
        ),
    )


# --- P1 / C1: discovery ----------------------------------------------------------------


def test_discovery_finds_only_sealed_complete_file_imports(store, tmp_path, activated):
    sealed = dirty_import("CSV", tmp_path, activated)
    path = write_csv(tmp_path / "open.csv", [CLEAN])
    bound_only = StagingIngestion.objects.create(source_kind="CSV", source_reference=path.name)
    service.bind_file_ingestion(
        ingestion_id=bound_only.pk,
        input_path=path,
        scope=service.CsvScope(path.name, 4),
        execution_key=uuid4(),
        profile=PK,
        transformation_version=activated,
    )
    unbound = StagingIngestion.objects.create(source_kind="CSV", source_reference="unbound.csv")
    database = StagingIngestion.objects.create(
        source_kind="POSTGRES", source_reference="raw_transactions"
    )
    candidates = {sealed, bound_only.pk, unbound.pk, database.pk}
    assert sealed_imports(candidates) == {sealed}


# --- P2 / C2, C3, C5: every position once, traced to its source --------------------------


@pytest.mark.parametrize("kind", ["CSV", "EXCEL"])
def test_every_position_joins_once_and_traces_to_its_source(store, tmp_path, activated, kind):
    ingestion_id = dirty_import(kind, tmp_path, activated)
    proof, _, batches = read_import(ingestion_id)
    expected_batches, expected_rows = SHAPE[kind]
    assert len(batches) == proof.staged_batches == expected_batches
    total = 0
    for number, (attempt, source, results) in enumerate(batches):
        staged = StagingBatch.objects.get(ingestion_id=ingestion_id, batch_number=number)
        records = list(
            StagingRecord.objects.filter(batch=staged)
            .order_by("row_position")
            .values_list("row_position", "pk")
        )
        assert attempt.status == "SUCCEEDED"
        assert attempt.transformation_version == proof.transformation_version
        assert attempt.configuration == proof.configuration
        assert staged.source_name == source.source_name and staged.row_count == len(source)
        assert [row[0] for row in results] == list(range(len(source)))
        assert [row[:2] for row in results] == records
        assert {row[2] for row in results} == {source.source_name}
        total += len(source)
    assert total == proof.staged_rows == expected_rows


# --- C3: re-interpretation reproduces the stored outcomes and fingerprints ---------------


@pytest.mark.parametrize("kind", ["CSV", "EXCEL"])
def test_reinterpretation_reproduces_stored_evidence(store, tmp_path, activated, kind):
    ingestion_id = dirty_import(kind, tmp_path, activated)
    proof, profile, batches = read_import(ingestion_id)
    assert uses_row_conversion(proof.transformation_version)
    for attempt, source, results in batches:
        assert fingerprint_source_batch(source) == attempt.batch.content_hash
        result = DateNormalizer(profile, row_conversion=True).apply(AliasMapper().transform(source))
        conversions = {}
        for item in result.conversion_issues:
            conversions.setdefault(item.row.position, []).append(
                {"field": item.column, "code": item.code.value}
            )
        for position, _, _, outcome, stored in results:
            assert stored["schema"] == "interpretation-outcome-v2"
            assert date_fields(stored) == reinterpreted_date_fields(result, position)
            assert stored["conversion_issues"] == conversions.get(position, [])
            assert outcome == ("UNRESOLVED" if position in result.unresolved_positions else "SAFE")


# --- P3 / G3-1: option (a) against stored evidence ---------------------------------------


@pytest.mark.parametrize("kind", ["CSV", "EXCEL"])
def test_option_a_agrees_with_stored_evidence(store, tmp_path, activated, kind):
    ingestion_id = dirty_import(kind, tmp_path, activated)
    _, profile, batches = read_import(ingestion_id)
    e6, rows_with_issues = None, 0
    for number, (_, source, results) in enumerate(batches):
        mapped = AliasMapper().transform(source)
        typed, issues = typed_without_dates(mapped)
        reinterpreted = DateNormalizer(profile, row_conversion=True).apply(mapped)
        by_position = {}
        for item in issues:
            by_position.setdefault(item.row.position, []).append(
                {"field": item.column, "code": item.code.value}
            )
        for position, _, _, outcome, stored in results:
            # Part 1: the seven non-date fields, against the stored conversion issues.
            assert by_position.get(position, []) == stored["conversion_issues"]
            rows_with_issues += bool(stored["conversion_issues"])
            # Part 2: the stored date outcome, verified separately.
            assert date_fields(stored) == reinterpreted_date_fields(reinterpreted, position)
            assert outcome == (
                "UNRESOLVED"
                if stored["issue_code"] is not None or stored["conversion_issues"]
                else "SAFE"
            )
            if (number, position) == (0, 1):
                values = {field: typed.data[field].iloc[position] for field in NON_DATE}
                e6 = (values, outcome, stored)
        # Part 1 again: on SAFE rows, the call's values equal the date step's values.
        for row, position in enumerate(reinterpreted.safe_positions):
            for field in NON_DATE:
                assert same(
                    typed.data[field].iloc[position],
                    reinterpreted.safe_batch.data[field].iloc[row],
                ), (position, field)

    # CSV: TRIPLE and PRICE_ONLY. XLSX: TRIPLE and EXCEL_FLOATS (identifiers 123.5, 12346.5).
    assert rows_with_issues == 2
    values, outcome, stored = e6
    assert values["invoice_no"] == "PK-2"
    assert (outcome, stored["issue_code"], stored["conversion_issues"]) == (
        "UNRESOLVED",
        "INVALID_CALENDAR_DATE",
        [],
    )
    assert same(values["unit_price"], Decimal("-1250"))
    assert (values["quantity"], values["external_customer_id"]) == (2, "PKC-1")


# --- P4 / G3-2: a legacy date-outcome-v1 import reads the same way -----------------------


def test_a_legacy_import_reads_the_same_way(store, tmp_path):
    path = write_csv(tmp_path / "legacy.csv", [CLEAN, E6, DATE_ONLY, BLANKS])
    ingestion_id = bind_and_complete(path, "CSV", service.CsvScope(path.name, 4), LEGACY)
    proof, profile, batches = read_import(ingestion_id)
    assert not uses_row_conversion(proof.transformation_version)
    [(_, source, results)] = batches
    mapped = AliasMapper().transform(source)
    typed, issues = typed_without_dates(mapped)
    reinterpreted = DateNormalizer(profile).apply(mapped)
    assert issues == ()  # a legacy import completes only without conversion failures
    for position, _, _, outcome, stored in results:
        assert set(stored) == {"schema", "timezone_status", "timezone_origin", "issue_code"}
        assert stored["schema"] == "date-outcome-v1"
        assert date_fields(stored) == reinterpreted_date_fields(reinterpreted, position)
        assert outcome == ("UNRESOLVED" if stored["issue_code"] is not None else "SAFE")
    # The E6 price is readable here too.
    assert results[1][3:] == (
        "UNRESOLVED",
        {
            "schema": "date-outcome-v1",
            "timezone_status": "UNRESOLVED",
            "timezone_origin": "unspecified",
            "issue_code": "INVALID_CALENDAR_DATE",
        },
    )
    assert same(typed.data["unit_price"].iloc[1], Decimal("-1250"))


# --- SRS T21: zero-row imports -----------------------------------------------------------


def test_zero_row_imports_have_one_empty_batch_or_none(store, tmp_path, activated):
    path = write_csv(tmp_path / "empty.csv", [])
    csv_id = bind_and_complete(path, "CSV", service.CsvScope(path.name, 4), activated)
    proof, _, batches = read_import(csv_id)
    assert (proof.staged_batches, proof.staged_rows, proof.ingestion.final_batch_count) == (1, 0, 1)
    [(attempt, source, results)] = batches
    assert (len(source), results, attempt.status) == (0, [], "SUCCEEDED")
    assert typed_without_dates(AliasMapper().transform(source))[1] == ()

    header = list(CANONICAL_COLUMNS)
    book = workbook(tmp_path, {"Empty": [header], "Data": [header, CLEAN]})
    xlsx_id = bind_and_complete(
        book, "EXCEL", service.ExcelScope(book.name, 2, ("Empty",)), activated
    )
    proof, _, batches = read_import(xlsx_id)
    assert (proof.staged_batches, proof.staged_rows, proof.ingestion.final_batch_count) == (0, 0, 0)
    assert batches == []
    assert sealed_imports({csv_id, xlsx_id}) == {csv_id, xlsx_id}


# --- P7 / C9: the read path writes nothing ------------------------------------------------


def test_the_read_path_writes_nothing(store, tmp_path, activated):
    ingestion_id = dirty_import("EXCEL", tmp_path, activated)
    before = stored_state(ingestion_id)
    with CaptureQueriesContext(connections["default"]) as activity:
        assert sealed_imports({ingestion_id}) == {ingestion_id}
        _, profile, batches = read_import(ingestion_id)
        for _, source, _ in batches:
            mapped = AliasMapper().transform(source)
            DateNormalizer(profile, row_conversion=True).apply(mapped)
            typed, _ = typed_without_dates(mapped)
            BusinessRules().apply(typed)
            encode_source_batch(source)
    assert activity.captured_queries
    assert not any(q["sql"].lstrip().split()[0].upper() in WRITES for q in activity)
    assert stored_state(ingestion_id) == before
