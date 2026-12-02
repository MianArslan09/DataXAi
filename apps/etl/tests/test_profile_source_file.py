"""Volume 4.9 Gate 2: the read-only source-file profiler. Database-free."""

import csv
import io
import json
from pathlib import Path

import pytest
from scripts import generate_presentation_dataset as gen
from scripts import profile_source_file as prof

FIXTURES = Path(__file__).parent / "fixtures"
UCI_CSV = FIXTURES / "online_retail_ii_sample.csv"
UCI_XLSX = FIXTURES / "online_retail_ii_sample.xlsx"
HEADER = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price"]
HEADER += ["Customer ID", "Country"]


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    out = tmp_path_factory.mktemp("profiled")
    dataset = gen.generate(gen.Config(customers=200))
    full = gen.write_dataset(dataset, out)
    variant = gen.write_dataset(gen.derive_no_type_fault_variant(dataset), out)
    return dataset, full, variant


def _manifest(paths):
    with paths["manifest"].open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _checks(result):
    return {c["name"]: c for c in result["conformance"]["checks"]}


def _write_csv(path, rows, header=HEADER):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    return path


# --- Conformance with the generated dataset --------------------------------------------


@pytest.mark.parametrize("layout", ["csv", "xlsx"])
def test_generated_file_conforms_to_its_spec_and_manifest(generated, layout):
    _dataset, paths, _variant = generated
    result = prof.profile_file(paths[layout], paths["manifest"], paths["summary"])
    assert result["status"] == "CONFORMANCE PASS", prof.render(result)
    assert all(c["passed"] for c in result["conformance"]["checks"])
    manifest = _manifest(paths)
    type_rows = [m for m in manifest if m["code"] in prof.SPEC_TYPE_CODES]
    assert sum(v["unparseable"] for v in result["conversion"].values()) == len(type_rows) > 0
    expected_parts = {"Year 2024", "Year 2025"} if layout == "xlsx" else {paths["csv"].name}
    assert set(result["rows"]["by_part"]) == expected_parts
    assert result["rows"]["total"] == sum(1 for _ in paths["csv"].open(encoding="utf-8")) - 1


def test_no_type_fault_variant_conforms_and_has_nothing_unparseable(generated):
    _dataset, _paths, variant = generated
    result = prof.profile_file(variant["csv"], variant["manifest"], variant["summary"])
    assert result["status"] == "CONFORMANCE PASS", prof.render(result)
    assert all(v["unparseable"] == 0 for v in result["conversion"].values())
    first = _checks(result)["predicted first failing batch (csv, batch size 50000)"]
    assert "recomputed None, summary records None" in first["detail"]


def test_generated_profile_reports_the_spec_features(generated):
    _dataset, paths, _variant = generated
    result = prof.profile_file(paths["csv"])
    assert result["status"] == "PROFILED"
    codes = {c["stock_code"] for c in result["non_product_candidates"]}
    assert codes == {"DELIVERY", "COD-FEE"}
    prefixes = result["invoices"]["prefix_rows"]
    assert set(prefixes) == {"PK-", "C-PK-", "<blank>"}
    manifest = _manifest(paths)
    blanks = sum(m["code"] == "INVOICE_BLANK" for m in manifest)
    assert prefixes["<blank>"] == blanks
    assert result["columns"]["Invoice"]["blank"] == blanks
    assert result["columns"]["Customer ID"]["null"] == result["customers"]["blank_rows"] > 0
    shapes = result["dates"]["shapes"]
    assert shapes["9999-99-99 99:99:99"] > 0 and "99/99/9999 99:99" in shapes
    assert result["dates"]["explicit_offsets"] == 0
    conversion = result["conversion"]
    assert len(conversion["Quantity"]["examples"]) <= prof.MAX_EXAMPLES
    assert len(conversion["Price"]["examples"]) <= prof.MAX_EXAMPLES


def test_spec_ranges_are_checked_when_asked(generated):
    _dataset, paths, _variant = generated
    result = prof.profile_file(paths["csv"], paths["manifest"], paths["summary"], True)
    checks = _checks(result)
    assert not checks["file rows in range"]["passed"]  # a 200-customer test file is small
    assert result["status"] == "FAIL"
    assert {"return lines 5-8% of sale lines", "guest invoices 2-4% of sale invoices"} <= set(
        checks
    )


def test_a_wrong_manifest_value_fails_conformance(generated, tmp_path):
    _dataset, paths, _variant = generated
    lines = _manifest(paths)
    target = next(m for m in lines if m["code"] == "PRICE_OUTLIER")
    target["injected_value"] = str(int(target["injected_value"]) + 1)
    bad = tmp_path / "bad_manifest.csv"
    with bad.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(lines[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(lines)
    result = prof.profile_file(paths["csv"], bad, paths["summary"])
    checks = _checks(result)
    assert not checks["manifest matches the file"]["passed"]
    assert f"data row {target['data_row']}" in checks["manifest matches the file"]["detail"]
    assert result["status"] == "FAIL"


def _resealed(paths, lines, tmp_path):
    """Write an altered manifest under its own name with a summary re-sealed to match it.

    This simulates an answer key that was wrong when it was sealed, so the digest checks
    pass and only the meaning checks can catch the fault.
    """
    folder = tmp_path / "resealed"
    folder.mkdir()
    manifest = folder / paths["manifest"].name
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(lines[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(lines)
    summary = json.loads(paths["summary"].read_text(encoding="utf-8"))
    summary["files"][manifest.name] = prof.sha256(manifest)
    summary_path = folder / paths["summary"].name
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    return manifest, summary_path


def test_a_wrong_clean_value_fails_even_when_resealed(generated, tmp_path):
    # Codex review: an outlier recorded as restoring to the wrong price passed every check.
    _dataset, paths, _variant = generated
    lines = _manifest(paths)
    target = next(m for m in lines if m["code"] == "PRICE_OUTLIER")
    target["clean_value"] = "1"
    manifest, summary = _resealed(paths, lines, tmp_path)
    result = prof.profile_file(paths["csv"], manifest, summary)
    checks = _checks(result)
    assert checks["summary describes this manifest"]["passed"]  # the seal is consistent
    assert checks["manifest matches the file"]["passed"]  # the injected value is right
    relationship = checks["manifest entries follow the spec's relationships"]
    assert not relationship["passed"]
    assert f"data row {target['data_row']}: PRICE_OUTLIER" in relationship["detail"]
    assert result["status"] == "FAIL"


def test_a_missing_fee_entry_fails_even_when_resealed(generated, tmp_path):
    # Codex review: removing one NON_PRODUCT line passed every check.
    _dataset, paths, _variant = generated
    lines = _manifest(paths)
    removed = next(m for m in lines if m["code"] == "NON_PRODUCT")
    lines.remove(removed)
    manifest, summary = _resealed(paths, lines, tmp_path)
    result = prof.profile_file(paths["csv"], manifest, summary)
    checks = _checks(result)
    assert checks["fault and condition counts equal the spec's targets"]["passed"]
    listed = checks["every planted value in the file is listed"]
    assert not listed["passed"]
    assert f"data row {removed['data_row']}: fee row, but the manifest lists nothing" in (
        listed["detail"]
    )
    assert result["status"] == "FAIL"


@pytest.mark.parametrize("code", ["INVOICE_BLANK", "PRICE_NEGATIVE", "DATE_ONLY", "URDU_DIGITS"])
def test_each_missing_visible_event_is_reported(generated, tmp_path, code):
    _dataset, paths, _variant = generated
    lines = _manifest(paths)
    removed = next(m for m in lines if m["code"] == code)
    lines.remove(removed)
    manifest, summary = _resealed(paths, lines, tmp_path)
    checks = _checks(prof.profile_file(paths["csv"], manifest, summary))
    listed = checks["every planted value in the file is listed"]
    assert not listed["passed"] and f"data row {removed['data_row']}:" in listed["detail"]


@pytest.mark.parametrize(
    ("data_row", "csv_line"),
    [("-1", "1"), ("999999", "1000001"), ("x", "2"), (None, "102")],
    ids=["negative", "past-the-end", "not-a-number", "csv-line-disagrees"],
)
def test_an_entry_outside_the_file_fails_even_when_resealed(
    generated, tmp_path, data_row, csv_line
):
    # Codex review: moving the outlier entry from its row to -1 kept CONFORMANCE PASS.
    _dataset, paths, _variant = generated
    lines = _manifest(paths)
    target = next(m for m in lines if m["code"] == "PRICE_OUTLIER")
    target["data_row"] = target["data_row"] if data_row is None else data_row
    target["csv_line"] = csv_line
    manifest, summary = _resealed(paths, lines, tmp_path)
    result = prof.profile_file(paths["csv"], manifest, summary)
    location = _checks(result)["manifest lines point inside the file"]
    assert not location["passed"] and "invalid locations" in location["detail"]
    assert result["status"] == "FAIL"


def test_an_altered_manifest_fails_its_digest(generated, tmp_path):
    _dataset, paths, _variant = generated
    altered = tmp_path / paths["manifest"].name
    altered.write_bytes(paths["manifest"].read_bytes() + b"\n")
    result = prof.profile_file(paths["csv"], altered, paths["summary"])
    assert not _checks(result)["summary describes this manifest"]["passed"]
    assert result["status"] == "FAIL"


@pytest.mark.parametrize(
    ("line", "texts", "problem"),
    [
        ({"code": "PRICE_OUTLIER", "field": "Price", "injected_value": "12500",
          "clean_value": "1250"}, {}, None),
        ({"code": "PRICE_OUTLIER", "field": "Price", "injected_value": "12500",
          "clean_value": "1"}, {}, "does not follow"),
        ({"code": "QTY_UNPARSEABLE", "field": "Quantity", "injected_value": "two",
          "clean_value": "3"}, {"Invoice": "PK-100001"}, "does not follow"),
        ({"code": "QTY_UNPARSEABLE", "field": "Quantity", "injected_value": "-2 pcs",
          "clean_value": "-2"}, {"Invoice": "C-PK-100001"}, None),
        ({"code": "SIGN_CONFLICT_SALE", "field": "Quantity", "injected_value": "-2",
          "clean_value": "2"}, {"Invoice": "C-PK-100001"}, "sale invoice"),
        ({"code": "PRICE_UNPARSEABLE", "field": "Price", "injected_value": "1.250,00",
          "clean_value": "1250"}, {}, None),
        ({"code": "DATE_INVALID", "field": "InvoiceDate", "injected_value": "2025-04-31 14:05:00",
          "clean_value": "2025-04-07 14:05:00"}, {}, None),
        ({"code": "DATE_INVALID", "field": "InvoiceDate", "injected_value": "2025-02-30 14:05:00",
          "clean_value": "2025-04-07 14:05:00"}, {}, "does not follow"),
        ({"code": "DATE_SLASH_DMY", "field": "InvoiceDate", "injected_value": "05/05/2025 09:00",
          "clean_value": "2025-05-05 09:00:00"}, {}, "differs from the month"),
        ({"code": "PRICE_NEGATIVE", "field": "Quantity", "injected_value": "-2",
          "clean_value": "2"}, {}, "must name field Price"),
        ({"code": "NON_PRODUCT", "field": "StockCode", "injected_value": "POST",
          "clean_value": "POST"}, {}, "not an unchanged fee code"),
    ],
)  # fmt: skip
def test_relationship_rules(line, texts, problem):
    error = prof.relationship_error(line, texts)
    if problem is None:
        assert error is None
    else:
        assert problem in error


def test_unreachable_whole_file_target_is_refused_not_searched_forever():
    with pytest.raises(ValueError, match="no scale up to 10x"):
        prof.spec_targets(0, 25, "whole-file", "full")
    with pytest.raises(ValueError, match="unknown fault denominator mode"):
        prof.spec_targets(100, 120, "per-invoice", "full")
    # 300 fee rows dilute the file, so whole-file mode must scale the rates up.
    targets = prof.spec_targets(1000, 1300, "whole-file", "full")
    faults = sum(targets[code] for code in prof.SPEC_FAULT_BP)
    assert 100 * faults >= 3 * (1300 + targets["DUPLICATE_ROW"])
    assert targets["DUPLICATE_ROW"] > 6  # more than the unscaled 0.60% of 1,000


def test_an_unlisted_unparseable_value_fails_conformance(generated, tmp_path):
    _dataset, paths, _variant = generated
    rows = list(csv.reader(paths["csv"].open(encoding="utf-8", newline="")))
    listed = {int(m["data_row"]) for m in _manifest(paths)}
    victim = next(i for i in range(1, len(rows)) if i - 1 not in listed)
    rows[victim][5] = "abc"
    changed = _write_csv(tmp_path / paths["csv"].name, rows[1:], rows[0])
    result = prof.profile_file(changed, paths["manifest"], paths["summary"])
    checks = _checks(result)
    assert not checks["unparseable values equal the manifest's type faults"]["passed"]
    assert not checks["summary describes this file"]["passed"]


# --- UCI sample fixtures ---------------------------------------------------------------


@pytest.mark.parametrize("source", [UCI_CSV, UCI_XLSX], ids=["csv", "xlsx"])
def test_uci_sample_profile(source):
    result = prof.profile_file(source)
    assert result["status"] == "PROFILED"
    assert result["headers"]["canonical_ok"]
    assert result["rows"]["total"] == 18
    candidates = {c["stock_code"]: c for c in result["non_product_candidates"]}
    assert {"POST", "M", "D", "B"} <= set(candidates)
    assert "code has no digits" in candidates["POST"]["reasons"]
    prefixes = result["invoices"]["prefix_rows"]
    assert prefixes["C"] == 5 and prefixes["<digits only>"] == 12 and prefixes["A"] == 1
    assert result["quantity"]["negative_rows"] == 7
    assert result["customers"]["blank_rows"] == 7
    assert "2009-12" in result["hours_by_month"]
    if source is UCI_XLSX:
        assert result["rows"]["by_part"] == {"Year 2009-2010": 9, "Year 2010-2011": 9}


@pytest.mark.parametrize("source", [UCI_CSV, UCI_XLSX], ids=["csv", "xlsx"])
def test_customer_identifiers_are_never_printed(source, tmp_path):
    with UCI_CSV.open(encoding="utf-8", newline="") as handle:
        customers = {row["Customer ID"].split(".")[0] for row in csv.DictReader(handle)} - {""}
    assert customers
    result = prof.profile_file(source)
    text = prof.render(result).replace(result["source"]["sha256"], "")
    printed = json.dumps({k: v for k, v in result.items() if k != "source"})
    for customer in customers:
        assert customer not in text and customer not in printed


def test_generated_customer_codes_are_never_printed(generated):
    _dataset, paths, _variant = generated
    result = prof.profile_file(paths["csv"], paths["manifest"], paths["summary"])
    assert "PKC-" not in prof.render(result)
    assert "PKC-" not in json.dumps(result)


# --- Behaviour on hand-built files -----------------------------------------------------


def test_header_mismatch_is_reported_without_profiling(tmp_path):
    header = [*HEADER[:2], "Desc", *HEADER[3:], "Notes"]
    path = _write_csv(tmp_path / "other.csv", [["1", "A1", "x", "1", "", "1", "", "PK"]], header)
    result = prof.profile_file(path)
    part = result["headers"]["parts"]["other.csv"]
    assert part["missing"] == ["Description"] and part["extra"] == ["Desc", "Notes"]
    assert result["status"].startswith("HEADER_MISMATCH")
    assert "rows" not in result
    assert "MISSING ['Description']" in prof.render(result)


def test_dates_offsets_hours_and_reasons(tmp_path):
    rows = [
        ["1001", "A-1", "Item", "2", "2025-03-02T10:15:00+05:00", "100", "PKC-1", "Pakistan"],
        ["1001", "A-2", "Item", "1", "2025-03-02 10:15:00", "100", "PKC-1", "Pakistan"],
        ["1002", "A-1", "Item", "1.5", "2025-03-02 18:40:00", "Rs. 100", "", "Pakistan"],
        ["1003", "A-1", "Item", "two", "02/03/2025 14:05", "100", "PKC-2", "Pakistan"],
    ]
    result = prof.profile_file(_write_csv(tmp_path / "hand.csv", rows))
    assert result["dates"]["explicit_offsets"] == 1
    assert result["dates"]["shapes"]["99/99/9999 99:99"] == 1
    march = result["hours_by_month"]["2025-03"]
    assert march["invoices"] == 2  # 1001 counted once; 1003's slash date has no readable clock
    assert march["hours"][10] == 1 and march["hours"][18] == 1
    quantity = result["conversion"]["Quantity"]
    assert quantity["unparseable"] == 2
    assert set(quantity["examples"]) == {"'1.5'", "'two'"}
    assert "cannot parse as numeric quantity" in quantity["reasons"]
    assert result["conversion"]["Price"]["examples"] == ["'Rs. 100'"]
    assert result["customers"]["blank_rows"] == 1
    assert result["customers"]["invoices_with_blank_customer"] == 1


def _voucher_rows():
    sale = ["2001", "", "", "1", "2010-02-01 10:00:00", "20", "", "United Kingdom"]
    rows = []
    # Codex Gate 2 review: two blank descriptions hid one explicit voucher description.
    for description in ("", "", "Dotcomgiftshop Gift Voucher £100.00"):
        rows.append([sale[0], "22016", description, *sale[3:]])
    rows.append([sale[0], "gift_0001_20", "Dotcomgiftshop Gift Voucher £20.00", *sale[3:]])
    rows.append([sale[0], "gift_0001_60", "", *sale[3:]])  # blank only: a family sibling
    rows.append([sale[0], "gift_0001_60", "", *sale[3:]])
    rows.append([sale[0], "85123A", "WHITE HANGING HEART T-LIGHT HOLDER", *sale[3:]])
    rows.append([sale[0], "85123", "WHITE HANGING HEART T-LIGHT HOLDER", *sale[3:]])
    return rows


def test_a_voucher_description_is_found_behind_blank_ones(tmp_path):
    result = prof.profile_file(_write_csv(tmp_path / "vouchers.csv", _voucher_rows()))
    candidates = {c["stock_code"]: c for c in result["non_product_candidates"]}
    assert candidates["22016"]["reasons"] == ["fee-like description"]
    assert "Dotcomgiftshop Gift Voucher £100.00" in candidates["22016"]["descriptions"]
    assert "" in candidates["22016"]["descriptions"]  # the blanks are still shown


def test_code_family_siblings_are_surfaced_for_review(tmp_path):
    result = prof.profile_file(_write_csv(tmp_path / "vouchers.csv", _voucher_rows()))
    candidates = {c["stock_code"]: c for c in result["non_product_candidates"]}
    assert candidates["gift_0001_60"]["reasons"] == [
        "same code family as gift_0001_20 (gift_0001_*)"
    ]
    # Product codes are not families: a stem needs letters and a flagged member.
    assert "85123" not in candidates and "85123A" not in candidates


def test_every_candidate_is_reported_and_rare_vouchers_lead(tmp_path):
    # Codex review: on the full UCI file 112 candidates were cut to 100 by row count, which
    # hid four rare voucher codes. Here 120 common single-quantity products (5 rows each)
    # outnumber one voucher row.
    rows = []
    for n in range(120):
        for price in ("1", "2", "3", "4", "5"):
            rows.append(
                ["3001", f"9{n:04d}", "PLAIN ITEM", "1", "2010-02-01 10:00:00", price, "", "UK"]
            )
    rows.append(["3002", "22016", "", "1", "2010-02-01 10:00:00", "100", "", "UK"])
    voucher = "Dotcomgiftshop Gift Voucher £100.00"
    rows.append(["3002", "22016", voucher, "1", "2010-02-01 10:00:00", "100", "", "UK"])
    result = prof.profile_file(_write_csv(tmp_path / "many.csv", rows))
    candidates = result["non_product_candidates"]
    assert len(candidates) == 121  # nothing is cut from the machine-readable report
    assert candidates[0]["stock_code"] == "22016"  # strong reasons come before weak ones
    text = prof.render(result)
    assert "Candidate non-product codes: 121" in text
    assert "  22016: 2 rows" in text
    assert "... 21 more not shown here; the JSON report lists every candidate" in text


def test_a_malformed_clock_is_counted_not_fatal(tmp_path):
    # Codex review: "24:00" on an invoice's first row raised IndexError.
    rows = [
        ["2001", "A-1", "Item", "1", "2025-03-10 24:00", "100", "", "Pakistan"],
        ["2002", "A-1", "Item", "1", "2025-03-10 10:75:00", "100", "", "Pakistan"],
        ["2003", "A-1", "Item", "1", "2025-03-10 23:59:00", "100", "", "Pakistan"],
    ]
    result = prof.profile_file(_write_csv(tmp_path / "clock.csv", rows))
    assert result["status"] == "PROFILED"
    assert result["dates"]["malformed_clock_times"] == 2
    assert result["hours_by_month"]["2025-03"]["invoices"] == 1
    assert result["hours_by_month"]["2025-03"]["hours"][23] == 1
    assert "malformed clock times (hour or minute out of range): 2" in prof.render(result)


def test_a_repeated_required_header_blocks_profiling(tmp_path):
    # Codex review: a second "Price" column passed the header check.
    header = [*HEADER, "Price"]
    path = _write_csv(
        tmp_path / "two_prices.csv", [["1", "A1", "x", "1", "", "1", "", "PK", "2"]], header
    )
    result = prof.profile_file(path)
    part = result["headers"]["parts"]["two_prices.csv"]
    assert part["missing"] == [] and part["repeated"] == {"Price": [6, 9]}
    assert part["repeated_required"] == ["Price"]
    assert not result["headers"]["canonical_ok"]
    assert result["status"].startswith("HEADER_MISMATCH") and "rows" not in result
    assert "REPEATED 'Price' in columns [6, 9]" in prof.render(result)


def test_return_prefix_follows_the_production_rule(tmp_path):
    # Codex review: the profiler trimmed " C-123" before testing for "C"; production does not.
    from etl.sources import CsvSource
    from etl.transforms import AliasMapper, BusinessRules, TypeConverter

    rows = [
        [" C-123", "A-1", "Item", "-1", "2025-03-10 10:00:00", "100", "", "Pakistan"],
        ["C-124", "A-1", "Item", "-1", "2025-03-10 10:00:00", "100", "", "Pakistan"],
    ]
    path = _write_csv(tmp_path / "returns.csv", rows)
    result = prof.profile_file(path)
    assert result["quantity"]["negative_rows"] == 2
    assert result["quantity"]["negative_without_c_prefix"] == 1  # " C-123"
    with CsvSource(path) as source:
        (raw,) = list(source.extract())
    production = BusinessRules().apply(TypeConverter().convert(AliasMapper().transform(raw)))
    assert production.data["is_cancellation"].tolist() == [False, True]


# --- Command line ----------------------------------------------------------------------


def test_command_line_writes_json_and_text_evidence(generated, tmp_path):
    _dataset, paths, _variant = generated
    out = io.StringIO()
    argv = [str(paths["csv"]), "--output-dir", str(tmp_path / "evidence")]
    argv += ["--manifest", str(paths["manifest"]), "--summary", str(paths["summary"])]
    assert prof.main(argv, out=out) == 0
    written = sorted(p.name for p in (tmp_path / "evidence").iterdir())
    assert written == ["pk_presentation_v1_csv_profile.json", "pk_presentation_v1_csv_profile.txt"]
    assert "STATUS: CONFORMANCE PASS" in out.getvalue()
    assert prof.main(argv, out=out) == 2
    assert "Refusing to overwrite" in out.getvalue()
    assert prof.main([*argv, "--overwrite"], out=io.StringIO()) == 0


def test_command_line_refusals(generated, tmp_path):
    _dataset, paths, _variant = generated
    out = io.StringIO()
    inside = prof.REPO_ROOT / "data" / "never-written"
    assert prof.main([str(paths["csv"]), "--output-dir", str(inside)], out=out) == 2
    assert not inside.exists()
    argv = [str(paths["csv"]), "--output-dir", str(tmp_path), "--manifest", "m.csv"]
    assert prof.main(argv, out=out) == 2
    assert prof.main([str(paths["summary"]), "--output-dir", str(tmp_path)], out=out) == 2
    text = out.getvalue()
    assert "inside the repository" in text and "together" in text and ".csv or .xlsx" in text


def test_a_failed_conformance_exits_with_one(generated, tmp_path):
    _dataset, paths, _variant = generated
    argv = [str(paths["csv"]), "--output-dir", str(tmp_path), "--spec-ranges"]
    argv += ["--manifest", str(paths["manifest"]), "--summary", str(paths["summary"])]
    assert prof.main(argv, out=io.StringIO()) == 1
