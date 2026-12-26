"""Fenced row writes. A chunk's models and keys live only inside write_chunk."""

from contextlib import closing
from dataclasses import dataclass

from etl.row_keys import MAX_KEYS_PER_CHUNK, ReadingTracker, iter_row_keys

from . import duplicates, registries, runs
from .codes import CheckCode, CheckStatus, FailureCode
from .exceptions import RunFailed, RunOwnershipLost
from .handoff import Batch, RowStageError
from .models import FieldFinding, RowCheckResult, RowPolicyStatus
from .policy import Totals, buckets
from .row_checks import Sale, evaluate

DUPLICATE_KEY_CHUNK = MAX_KEYS_PER_CHUNK
INSERT_SIZE = 1000


@dataclass(frozen=True, slots=True, repr=False)
class Rules:
    definitions: dict
    non_products: frozenset[str]
    uses: object
    return_convention: str

    @classmethod
    def pinned(cls, pin):
        catalogue = registries.RULES[pin["rules"]["version"]].definitions
        product = pin["non_product_list"]
        entry = registries.NON_PRODUCT_LISTS[product["profile"], product["version"]]
        return cls(
            {rule["code"]: rule for rule in catalogue["row_checks"]},
            entry.codes,
            catalogue["uses"],
            pin["return_convention"],
        )


def _save_results(results, findings):
    RowCheckResult.objects.bulk_create(results, batch_size=INSERT_SIZE)
    children = []
    for parent, name, detail, fault_type, cell in findings:
        if parent.pk is None or parent.status != CheckStatus.FLAGGED:
            raise RowStageError(parent.batch_number, parent.position)
        children.append(
            FieldFinding(
                result_id=parent.pk,
                run_id=parent.run_id,
                staged_record_id=parent.staged_record_id,
                check_code=parent.check_code,
                field=name,
                detail=detail,
                fault_type=fault_type,
                input_value=cell,
            )
        )
    FieldFinding.objects.bulk_create(children, batch_size=INSERT_SIZE)


def _results(batch, position, run_id, row, rules, repeat, results, findings):
    identity = {
        "run_id": run_id,
        "staged_record_id": batch.ids[position],
        "batch_number": batch.source.batch_number,
        "position": position,
        "source_name": batch.source.source_name,
    }
    parents = {}
    for code, name, detail in row.findings:
        if code not in parents:
            parents[code] = RowCheckResult(**identity, check_code=code, status=CheckStatus.FLAGGED)
            results.append(parents[code])
        fault_type = rules.definitions[code]["fault_type"]
        cell = batch.input_value(position, name)
        findings.append((parents[code], name, detail, fault_type, cell))
    for code, reasons in row.blocked:
        results.append(
            RowCheckResult(
                **identity, check_code=code, status=CheckStatus.NOT_ASSESSED, blocked_by=reasons
            )
        )
    if repeat:
        results.append(
            RowCheckResult(
                **identity,
                check_code=CheckCode.POSSIBLE_DUPLICATE,
                status=CheckStatus.POSSIBLE_DUPLICATE,
                first_staged_record_id=repeat.first_id,
                duplicate_basis=repeat.basis,
                unconfirmed_fields=repeat.marks,
            )
        )


def write_chunk(run_id, token, batch, chunk, rules):
    number = batch.source.batch_number
    delta = Totals()
    policies, results, findings = [], [], []
    with runs.run_write(run_id, token):
        firsts = duplicates.prior_firsts(run_id, chunk)
        for position, key in enumerate(chunk.keys, start=chunk.start):
            if position != key.position or position >= len(batch.ids):
                raise RowStageError(number, position)
            try:
                sale = Sale.at(batch, position)
                row = evaluate(sale, rules.definitions, rules.non_products, rules.return_convention)
                decisions = buckets(row, rules.uses)
                staged_id = batch.ids[position]
                repeat = duplicates.link(firsts, key, staged_id)
                _results(batch, position, run_id, row, rules, repeat, results, findings)
            except (RunOwnershipLost, RunFailed):
                raise
            except RowStageError as error:
                raise RowStageError(number, position, code=error.code) from None
            except Exception as error:
                # No database access in this per-row block. Record the class
                # and location after rollback, never format the offending input.
                raise RowStageError(
                    number,
                    position,
                    code=FailureCode.INTERNAL_ERROR,
                    internal=error.with_traceback(None),
                ) from None
            policies.append(
                RowPolicyStatus(
                    run_id=run_id,
                    staged_record_id=staged_id,
                    batch_number=number,
                    position=position,
                    holds=row.holds,
                    exclusions=row.excluded,
                    classifications_not_assessed=row.unassessed,
                    passes_v5_publication_checks=decisions[0] == "passes",
                    passes_v5_product_demand_checks=decisions[1] == "passes",
                    passes_v5_customer_value_checks=decisions[2] == "passes",
                    duplicate_key=key.digest,
                    duplicate_of_id=repeat.first_id if repeat else None,
                    key_marks=key.unconfirmed,
                )
            )
            delta.add(row, decisions, repeat.basis if repeat else None)
            if len(policies) == INSERT_SIZE:
                RowPolicyStatus.objects.bulk_create(policies, batch_size=INSERT_SIZE)
                _save_results(results, findings)
                policies, results, findings = [], [], []
        if delta.rows != chunk.stop - chunk.start:
            raise RowStageError(number, chunk.start)
        if policies:
            RowPolicyStatus.objects.bulk_create(policies, batch_size=INSERT_SIZE)
            _save_results(results, findings)
    return delta.counts


def write_batch(
    claim, batch: Batch, rules: Rules, tracker: ReadingTracker, totals: Totals, *, source_kind
):
    number = batch.source.batch_number
    stream = iter_row_keys(batch.source, source_kind=source_kind, chunk_size=DUPLICATE_KEY_CHUNK)
    expected = 0
    with closing(stream):
        for chunk in stream:
            if chunk.start != expected or not 0 < chunk.stop - chunk.start <= MAX_KEYS_PER_CHUNK:
                raise RowStageError(number, expected)
            counts = write_chunk(claim.run.pk, claim.claim_token, batch, chunk, rules)
            totals.counts.update(counts)
            tracker.add(number, chunk)
            expected = chunk.stop
    if expected != len(batch.ids):
        raise RowStageError(number, expected)
    totals.counts["batches"] += 1
    totals.counts["safe"] += batch.safe_count
    totals.counts["unresolved"] += expected - batch.safe_count
