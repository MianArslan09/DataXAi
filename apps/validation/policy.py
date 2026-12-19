"""SRS §4 and §6. Affected sales, findings and per-use buckets have different units."""

from collections import Counter
from dataclasses import dataclass, field

from etl.row_keys import PrecisionNotice, ReadingNotice
from etl.transforms import TARGET_COLUMNS

from .codes import CheckCode, ClassificationCode, DuplicateBasis, HoldCode
from .handoff import RowStageError
from .row_checks import Assessment

USES = ("publication", "product_demand", "customer_value")
BUCKETS = ("passes", "held", "excluded")
CHECKS = tuple(code for code in CheckCode if code != CheckCode.POSSIBLE_DUPLICATE)
POLICY_HEADING = (
    "Passes Volume 5 policy checks — warehouse compatibility not yet checked (Volume 6)"
)


def buckets(row: Assessment, uses):
    if row.holds:
        return ("held", "held", "held")
    if row.unassessed:
        raise RowStageError()
    return tuple(
        "excluded" if any(code in uses[use] for code in row.excluded) else "passes" for use in USES
    )


def describe_rate(check):
    if check["pass_rate"] is None:
        return "No rows assessed"
    return (
        f"{check['pass_rate'] * 100:g}% of {check['assessed']} assessed, "
        f"{check['not_assessed']} not assessed"
    )


def _notices(items, kind, batches):
    result = []
    seen = set()
    for notice in items:
        if (
            type(notice) is not kind
            or type(notice.field) is not str
            or notice.field not in TARGET_COLUMNS
            or notice.field in seen
        ):
            raise RowStageError()
        seen.add(notice.field)
        entry = {"field": notice.field}
        names = (
            ("text_batches", "number_batches", "boolean_batches")
            if kind is ReadingNotice
            else ("batches",)
        )
        for name in names:
            values = getattr(notice, name)
            if (
                type(values) is not tuple
                or any(type(i) is not int or not 0 <= i < batches for i in values)
                or tuple(sorted(set(values))) != values
            ):
                raise RowStageError()
            entry[name] = list(values)
        if kind is ReadingNotice:
            if not notice.text_batches or not (notice.number_batches or notice.boolean_batches):
                raise RowStageError()
        elif not notice.batches:
            raise RowStageError()
        result.append(entry)
    return sorted(result, key=lambda entry: entry["field"])


@dataclass(slots=True)
class Totals:
    """Fixed vocabulary. No row identities, raw cells, keys or timestamps."""

    counts: Counter = field(default_factory=Counter)
    readings: tuple[ReadingNotice, ...] = ()
    precision: tuple[PrecisionNotice, ...] = ()

    @property
    def rows(self):
        return self.counts["rows"]

    def add(self, row, decisions, basis):
        c = self.counts
        c["rows"] += 1
        c["affected"] += int(bool(row.findings))
        c["held"] += int(bool(row.holds))
        c["findings"] += len(row.findings)
        for code in {code for code, _, _ in row.findings}:
            c[code, "flagged"] += 1
        for code, name, _ in row.findings:
            c[code, name] += 1
        for code, _ in (*row.blocked, *row.unassessed):
            c[code, "not_assessed"] += 1
        for code in row.holds:
            c[code] += 1
        for code in row.excluded:
            c[code, "excluded"] += 1
        for use, decision in zip(USES, decisions, strict=True):
            c[use, decision] += 1
        if basis:
            c[basis] += 1

    def summary(self):
        c = self.counts
        n = self.rows
        if any(type(value) is not int or value < 0 for value in c.values()):
            raise RowStageError()
        checks, classes, uses = {}, {}, {}
        for code in CHECKS:
            flagged, blocked = c[code, "flagged"], c[code, "not_assessed"]
            assessed = n - blocked
            fields = {name: c[code, name] for name in TARGET_COLUMNS if c[code, name]}
            if flagged > assessed or any(value > flagged for value in fields.values()):
                raise RowStageError()
            checks[code.value] = {
                "passed": assessed - flagged,
                "flagged": flagged,
                "not_assessed": blocked,
                "assessed": assessed,
                "pass_rate": (assessed - flagged) / assessed if assessed else None,
                "findings": sum(fields.values()),
                "fields": fields,
            }
        for code in ClassificationCode:
            excluded, blocked = c[code, "excluded"], c[code, "not_assessed"]
            if excluded + blocked > n or blocked > c["held"]:
                raise RowStageError()
            classes[code.value] = {
                "excluded": excluded,
                "not_assessed": blocked,
                "not_excluded": n - excluded - blocked,
            }
        for use in USES:
            uses[use] = {key: c[use, key] for key in BUCKETS}
            if sum(uses[use].values()) != n or uses[use]["held"] != c["held"]:
                raise RowStageError()
        confirmed, uncertain = c[DuplicateBasis.CONFIRMED], c[DuplicateBasis.NOT_CONFIRMED]
        candidates = confirmed + uncertain
        if (
            c["safe"] + c["unresolved"] != n
            or sum(check["findings"] for check in checks.values()) != c["findings"]
            or c["affected"] > min(n, c["findings"])
            or candidates > n
            or c["first_rows"] > min(candidates, n - candidates)
            or bool(candidates) != bool(c["first_rows"])
        ):
            raise RowStageError()
        return {
            "rows": n,
            "batches": c["batches"],
            "safe": c["safe"],
            "unresolved": c["unresolved"],
            "affected_rows": c["affected"],
            "field_findings": c["findings"],
            "held_rows": c["held"],
            "holds": {code.value: c[code] for code in HoldCode},
            "checks": checks,
            "classifications": classes,
            "uses": uses,
            "duplicates": {
                "passed": n - candidates,
                "candidates": candidates,
                "confirmed": confirmed,
                "not_confirmed": uncertain,
                "first_rows": c["first_rows"],
                "reading_notices": _notices(self.readings, ReadingNotice, c["batches"]),
                "precision_notices": _notices(self.precision, PrecisionNotice, c["batches"]),
            },
        }
