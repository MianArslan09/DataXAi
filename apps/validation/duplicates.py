"""R07. Link staged purchases within one run, leaving both records intact."""

import json
from dataclasses import dataclass

from django.db import connection

from .codes import DuplicateBasis
from .handoff import RowStageError
from .models import RowPolicyStatus


@dataclass(frozen=True, slots=True)
class Repeat:
    first_id: int
    marks: tuple[tuple[str, str], ...]

    @property
    def basis(self):
        return DuplicateBasis.NOT_CONFIRMED if self.marks else DuplicateBasis.CONFIRMED


def prior_firsts(run_id, chunk):
    """One indexed lookup per chunk. Only ordinals, identities and marks come back.

    All dictionary keys reference the current chunk's existing digest objects.
    WITH ORDINALITY starts at one, regardless of the chunk's starting position.
    """
    table = connection.ops.quote_name(RowPolicyStatus._meta.db_table)
    keys = chunk.keys
    if connection.vendor == "postgresql":
        source = "unnest(%s::bytea[]) WITH ORDINALITY AS wanted(digest, ord)"
        match = "p.duplicate_key = wanted.digest"
        ordinal = "wanted.ord - 1"
        values = [key.digest for key in keys]
    elif connection.vendor == "sqlite":
        # SQLite fixtures have a much smaller bound-parameter limit.
        source = "json_each(%s) AS wanted"
        match = "hex(p.duplicate_key) = wanted.value"
        ordinal = "wanted.key"
        values = json.dumps([key.digest.hex().upper() for key in keys])
    else:
        raise RuntimeError("Unsupported validation database.")
    run_field = RowPolicyStatus._meta.get_field("run").target_field
    query = f"""
        SELECT {ordinal}, p.staged_record_id, p.key_marks
        FROM {source} JOIN {table} AS p ON {match}
        WHERE p.run_id = %s AND p.duplicate_of_id IS NULL
    """
    found = {}
    with connection.cursor() as cursor:
        cursor.execute(query, [values, run_field.get_db_prep_value(run_id, connection)])
        for offset, first_id, marks in cursor:
            if isinstance(marks, str):
                marks = json.loads(marks)
            found[keys[offset].digest] = (first_id, tuple(tuple(pair) for pair in marks))
    return found


def link(firsts, key, staged_id):
    first = firsts.get(key.digest)
    if first is None:
        firsts[key.digest] = (staged_id, key.unconfirmed)
        return None
    first_id, original = first
    if staged_id == first_id:
        raise RowStageError()
    return Repeat(first_id, tuple(sorted(set(original).union(key.unconfirmed))))


def first_count(run_id):
    return (
        RowPolicyStatus.objects.filter(run_id=run_id, duplicate_of_id__isnull=False)
        .values("duplicate_of_id")
        .distinct()
        .count()
    )
