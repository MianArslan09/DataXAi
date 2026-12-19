# Duplicate-Detection Prerequisite: Batch-Independent Row Keys — Design Proposal

Author: M Arslan Ahmad
Volume 4.9, Gate 3 finding G3-4 (`docs/etl-validation-handoff.md` §6.1). Key version **`row-key-v1`**. Draft 2 dated 2026-12-04, amended 2026-12-07 and accepted 2026-12-10.

Status: **IMPLEMENTED**. The owner reproduced three defects before correction. On 2026-12-07 the owner ran the 10 database-free Step C regressions, then the focused row-key suite. All 100 focused cases passed, including those 10 regressions, 6 PostgreSQL cases and 4 presentation cases (§13.7). On 2026-12-09 the full Windows suite passed 1,997 cases with 43 allowed skips, zero failures and zero errors. The skip checker passed (§13.7). The earlier 88 focused passes and 1,985 full-suite passes with 43 allowed skips apply to the item 8 baseline (§13.5). The owner accepted the prerequisite on 2026-12-10 with the A5 qualification (§13.6). Independent review of the corrections and Linux CI are pending.
- **Approved (2026-12-04):** K1, K2, K3 and K4, with the qualifications in §12.
- **Authorized and done:** K5, a read-only UCI measurement (§10).
- **Implemented after K1 (2026-12-04):** §13. One new module and three new test files; no existing file was changed. The owner accepted the eight differences from §7 on 2026-12-10 (§13.2).
- **Owner's first run (2026-12-04):** 63 passed, 1 failed (the XLSX A8 test's coordinates); all 4 PostgreSQL tests passed (§13.3). That defect and three review findings are fixed (§13.4).

Staged records, fingerprints, the database and Git were not changed. The results in §10 come from temporary scripts run outside the repository. Section 13 records the results of the new tests.

**Revision history**
- Draft 1 (2026-12-04): the rule, the `13085` / `0017` cases, guarantees, snapshot limits and the report.
- Draft 2 (2026-12-04), on the owner's review:
  - CSV booleans in label fields (§3.2, §4.3);
  - precision loss in quantity and price, and in long numeric labels (§3.1, §4.4);
  - a function interface that enforces the 50,000-key cap (§7);
  - acceptance criteria with the `TRUE`/`true`, `9007199254740993` and 120,000-row batch cases (§9);
  - the UCI measurement (§10);
  - a side finding in accepted converter behaviour (§11).

## 1. The problem in one paragraph

Volume 5's duplicate check (R07) marks a row as a possible duplicate when its eight raw values equal an earlier row's, **in any batch** of the same import. Each batch's column types, though, are worked out from that batch alone:
- for CSV, `pd.read_csv(…, chunksize=…)` with no fixed types (`apps/etl/sources/csv_source.py:34–35`);
- for XLSX, one `pd.DataFrame(rows, columns=header)` per batch (`apps/etl/sources/excel_source.py:183`).

SER-v1 stores each value as pandas holds it, so the existing encoding (`encode_source_batch`) can describe the same source row differently in two batches. A real shop file of 100,000 to 500,000 rows has 2 to 10 batches, so a repeated sale can be missed silently. The accepted read-only ETL function compares the staged forms across batches. It cannot recover digits or spelling lost before staging (§13.6).

## 2. What the existing encoding does today

All results come from the real `CsvSource` and `ExcelSource` readers (scratch runs, 2026-12-04, TESTED). The two type-split cases are also conformance tests in the repository.

| Source cells | How they are staged | Existing encoding says |
| --- | --- | --- |
| XLSX customer `13085`, in a batch with no blank customer and in a batch with one | NumPy integer `13085` / NumPy decimal `13085.0` | **different**: the repeat is missed |
| CSV stock codes `0017` and `17`, in a batch where every stock code is numeric | both the integer `17` | **identical**, although the spelling differs |
| The same CSV line `…,0017,…` in a numeric batch and in a text batch | integer `17` / text `"0017"` | **different**: the repeat is missed |
| CSV `TRUE`, `true`, `True`, `tRUE` in a batch where the whole column is true/false words | all the boolean `True` | **identical**, although the spelling differs |
| CSV `true` in a boolean batch and `true` in a batch where that column has other text | boolean `True` / text `"true"` | **different**: the repeat is missed |
| CSV quantity `9007199254740993` in an integer batch and in a batch with a decimal quantity | exact `9007199254740993` / rounded `9007199254740992.0` | **different**: the repeat is missed |
| CSV quantities `9007199254740993` and `9007199254740992` in a batch with a decimal quantity | both `9007199254740992.0` | **identical**, although they differ |
| CSV `NA` and an empty field | both missing | identical |

The existing encoding is therefore wrong in **both** directions. It misses true repeats across batches, and it already treats some different source values as equal inside one batch. The second effect comes from accepted staging: once pandas has read `0017` as 17, `tRUE` as true, or `9007199254740993` as a decimal, staging no longer holds what the file said.

## 3. The proposed rule, `row-key-v1`

### 3.1 Two kinds of field

| Kind | Fields (canonical source names) | Compared by |
| --- | --- | --- |
| **Amounts** | `Quantity`, `Price` | The amount the ETL reads, using the accepted converter rules (`_convert_quantity`, `_convert_unit_price`, `apps/etl/transforms/type_converter.py:160, 275`). `2` = `2.0` = `"02"`; `1350` = `"1350.00"`. A boolean is **never** an amount (§11). An amount the converter cannot read is compared like a label. |
| **Labels** | `Invoice`, `StockCode`, `Description`, `InvoiceDate`, `Customer ID`, `Country` | Their spelling, because `0017` and `17` can be different stock codes or customers. |

**Precision.** Any number, amount or label, is compared **at 15 significant digits**. If its value has more than 15 significant digits, it is marked **precision not confirmed**.

The comparison uses 15 significant digits to accommodate common differences between integer and floating-point readings. For example, `9007199254740993` and `9007199254740992` link with a precision warning. An earlier rounding step can also move a value across the comparison boundary and prevent a link (§13.2 item 8). The tracker reports observable risks by field and batch.

### 3.2 One form per cell, from the staged value only

| Staged value | XLSX | CSV |
| --- | --- | --- |
| missing (empty, `NaN`, `None`, pandas `NA`, `NaT`) | no value | no value |
| text | the exact text, untouched (`"   "` stays three spaces; `"0017"` stays `0017`; `"TRUE"` stays `TRUE`) | exact text, except that a surviving default CSV missing marker takes the K3 no-value form |
| number in a label field (any storage: NumPy or Python, integer or decimal) | the number's value at 15 significant digits: `13085` = `13085.0` | its shortest numeral at 15 significant digits (`17`, `13085`, `6.95`), compared as text, and marked **spelling not confirmed** |
| boolean in a label field | the boolean value (Excel has real TRUE/FALSE cells) | the text `TRUE` or `FALSE`, marked **spelling not confirmed** |
| date-time | its exact value | its exact value |
| readable amount | the amount at 15 significant digits | the amount at 15 significant digits |
| more than 15 significant digits (any number) | marked **precision not confirmed** | marked **precision not confirmed** |

Why the two file kinds differ:
- In an XLSX file, number and boolean cells really are numbers and booleans. Excel keeps no spelling for them, so `13085` equals `13085.0`. A text cell `"0017"` and a number cell `17` are genuinely different, and so are a text cell `"TRUE"` and a boolean cell TRUE.
- In a CSV file every cell is text. A staged number or boolean is pandas' reading of some text, and the original spelling cannot be proven from staging. Pandas reads `true`, `TRUE`, `True` and `tRUE` (any letter case) as booleans when the whole column in that batch is true/false words. It does **not** do this for `yes`, `Y`, `T` or `1`.

The key is the SHA-256 digest (32 bytes) of the version name `row-key-v1` together with the eight forms, in `CANONICAL_COLUMNS` order.

### 3.3 Two kinds of match

| Match | When | Meaning |
| --- | --- | --- |
| **Confirmed from staged data** | The keys are equal, and no cell on either row is marked | The eight staged forms agree under K1–K3, including the shared no-value form and numeric comparison at 15 significant digits. This establishes equality only at that resolution. |
| **Not confirmed** | The keys are equal, and at least one cell on either row is marked | Staged values are equal, but the file may differ. The report names each field and the reason: **spelling** (such as `0017` and `17`, or `TRUE` and `true`) or **precision** (beyond 15 digits). |

Both are R07 `POSSIBLE_DUPLICATE`, linked to the first row with that key. Neither is a fault or a hold. **Both sales are always kept**, staged and validated, and nothing is merged or removed. Volume 6 decides what a duplicate means (SRS §5.4, unchanged).

### 3.4 Field and batch notices

A CSV reading notice pairs text that could change spelling with a reading of the corresponding kind in that field. Examples include `0017` alongside a numeric reading of `17`, and `true` alongside a boolean reading of `TRUE`. Long numeric text is included conservatively. For example, the default CSV reader can stage `0.00000000000000001` as zero. The text and typed readings may occur in the same batch.

A precision notice identifies each batch containing a CSV amount staged as a binary float, even if the converter rejects the amount. For either file kind it also identifies fields with precision-marked floats. In an XLSX batch, a blank can promote an exact integer in another row to a float. The notice survives even when the rounded value gets a different digest from the original. Both notices describe evidence available for an entire field and batch.

## 4. The cases the owner asked for

### 4.1 Customer `13085` versus `13085.0`

| Situation | Proposed result | Existing encoding |
| --- | --- | --- |
| XLSX, both number cells, any batches | **Linked, confirmed** | Missed across an integer batch and a decimal batch |
| CSV, both lines say `13085`; numeric in both batches (one integer, one decimal) | **Linked, not confirmed** (customer ID, spelling) | Missed |
| CSV, one line `13085`, the other `13085.0`, same numeric batch | **Linked, not confirmed** (spelling): correctly flagged, because the spellings differ | Linked as identical, with no warning |
| CSV, both in batches where the column holds text | `13085` and `13085`: **linked, confirmed**; `13085` and `13085.0`: **not linked** (different labels) | Same |
| CSV, `13085` as text in one batch and numeric in the other | **Linked, not confirmed** (spelling) | Missed |

### 4.2 Stock code `0017` versus `17` (CSV)

| Situation | Proposed result | Can staging settle it? |
| --- | --- | --- |
| Both in a batch where the column is numeric | Both staged as `17`: **linked, not confirmed** (spelling) | No. Only the file shows `0017` or `17`. |
| Both in text batches | `0017` and `17`: **not linked**; two `0017`s: **linked, confirmed** | Yes |
| `0017` in a text batch, and a numeric-batch line that also said `0017` | **Not linked.** The report's notice names the column and batches. | No. Staging lost the zeros. |
| `17` in a text batch and `17` in a numeric batch | **Linked, not confirmed** (spelling) | Partly |
| XLSX: text cell `0017` and number cell `17` (even when formatted to show `0017`) | **Not linked**: different cells | Yes for the value. The display format exists only in the file. |

### 4.3 `TRUE` versus `true` in a label field (new)

| Situation | Proposed result | Can staging settle it? |
| --- | --- | --- |
| CSV, `TRUE` and `true` in a batch where the column is all true/false words | Both staged as boolean `True`: **linked, not confirmed** (spelling) | No. Only the file shows the letter case. |
| CSV, `TRUE` and `true` in text batches | **Not linked**: different spellings, confirmed | Yes |
| CSV, `TRUE` in a boolean batch and `TRUE` in a text batch | **Linked, not confirmed** (spelling) | Partly |
| CSV, `true` in a boolean batch and `true` in a text batch | **Not linked.** The notice names the column and batches. | No |
| XLSX, a boolean cell TRUE and a text cell `"TRUE"` | **Not linked**: different cells | Yes |
| XLSX, boolean TRUE in two batches | **Linked, confirmed** | Yes |

### 4.4 Quantity `9007199254740993` (new)

`9007199254740993` is 2⁵³ + 1, the first whole number a decimal reading cannot hold: pandas stores it as `9007199254740992.0`.

| Situation | Proposed result | Existing encoding |
| --- | --- | --- |
| CSV, an integer batch and a batch with a decimal quantity (the same line) | **Linked, not confirmed** (precision) | Missed |
| CSV, an integer batch and a text batch (the same line) | **Linked, not confirmed** (precision) | Missed |
| CSV, `9007199254740993` and `9007199254740992` in one decimal batch | **Linked, not confirmed** (precision): flagged, because the file may hold two different quantities | Linked as identical, with no warning |
| XLSX, any number cell above 15 significant digits | Compared at 15 digits and **not confirmed** (precision). An Excel number cell is itself a decimal: writing `9007199254740993` to a workbook and reading it back gave `9007199254740992`. | — |

The same 15-digit rule applies to long numeric labels, such as a customer ID above 15 digits read as a number.

Every row of §4.1–§4.4 was put through the real `CsvSource` and `ExcelSource` in scratch prototype runs on 2026-12-04, and each gave the result stated. Where a test row also had a numeric stock code, that field was flagged as well, as the rule requires.

## 5. What is guaranteed, and what needs the original file

### 5.1 Guaranteed from staged data alone

1. Equivalent staged XLSX numbers compare equally across storage types. Float promotion can destroy that equivalence before staging. Precision-marked floats produce the §3.4 notice.
2. CSV missing markers compare as one no-value form, including default markers that survive as strings in a batch containing an unsigned integer. Matching is exact and preserves surrounding whitespace and XLSX text.
3. Readable amounts compare by the accepted ETL reading at 15 significant digits. An unreadable amount uses the label rule.
4. Numeric precision marks travel with the row. A field and batch precision notice also describes a reading that could mask a repeat whose two digests differ.
5. A confirmed link means that both rows have the same eight staged forms and neither carries a mark. A CSV reader can discard information even from a value staged as text or missing.
6. The two notices identify observable typing and precision risks. Once distinct source bytes become the same staged value, row keys alone cannot identify the original bytes.
7. **Nothing is written or changed.** Staged records, SER-v1, `content_hash` fingerprints, `load_source_batch`, attempts, results and proofs stay exactly as they are. Both sales are kept.

### 5.2 Needs the original file (the retained snapshot)

| What | Why staging cannot tell |
| --- | --- |
| The exact CSV spelling of a label pandas read as a number or boolean: `0017` or `17`, `13085` or `13085.0`, `TRUE` or `true` | Staging holds only the number or the boolean. |
| Which missing marker a CSV cell used: empty, `NA` or `null` | The reader can discard the spelling or retain a marker as text. K3 groups both representations. |
| Whether a CSV cell contained data after an embedded NUL character | The CSV reader can truncate the cell, even to a value staged as missing. The staged forms cannot establish source-byte identity. |
| Whether a repeat exists in a notice column | The two keys differ, and staging cannot show which spelling was lost. |
| An XLSX number's display format (`17` shown as `0017`) | It is not part of the cell value. |
| **Digits beyond 15 significant digits** in a number pandas read as a decimal. One case cannot even be marked: a CSV text such as `1.00000000000000000001` is read as the decimal `1.0`, which looks like an ordinary short number. | The digits were rounded away when the batch was read. The field and batch precision notice records the limit for CSV amounts. |

The bound snapshot keeps the exact uploaded bytes, and its SHA-256 is sealed in the completion proof, so this information still exists. **Reading it stays out of scope** (K4, approved). It would need a separate, owner-authorized design.

## 6. How it appears in the report

Volume 5's existing section "Possible duplicates — for review, not faults" (SRS §9.2) gets three parts:

1. **Repeats confirmed from staged data.** A count and a list: candidate row → first row (batch and position).
2. **Repeats not confirmed.** A count and a list, naming each field and the reason, for example: *"Batch 1 row 12 repeats batch 0 row 5. Stock code was read as a number (spelling: the file may say 0017 or 17). Quantity has more than 15 digits (precision)."*
3. **Repeats staged data cannot check.** Reading notices list the field, at-risk text batches and compatible numeric or boolean batches. Precision notices list the field and affected float batches for CSV or XLSX (§3.4). Staging cannot identify a specific missed row pair in either case.

**Counting** (SRS §4.2 rule 3, unchanged):
- Parts 1 and 2 together are the possible-duplicate count.
- Part 3 is a notice, not a count.
- No part adds a fault, a hold or an exclusion.
- R07 still accounts for every row: passed + possible duplicate = rows.

**Stored per candidate:**
- `duplicate_basis` (`CONFIRMED` or `NOT_CONFIRMED`);
- `unconfirmed_fields`, as (field, reason) pairs;
- the 32-byte `row-key-v1` digest in `duplicate_key`.

## 7. Proposed function interface, with the 50,000-key cap built in

This section preserves the original proposal for acceptance review. The implemented interface and its eight differences are in §13.2.

The SRS caps the duplicate step's working set at **50,000 keys**, whatever the configured batch size (SRS §10 N3, `DUPLICATE_KEY_CHUNK`). The interface enforces that cap itself, so no caller can exceed it by accident.

```python
# apps/etl/row_keys.py  (proposed; public, read-only, no database access)

ROW_KEY_VERSION = "row-key-v1"
MAX_KEYS_PER_CHUNK = 50_000          # equals the SRS DUPLICATE_KEY_CHUNK

@dataclass(frozen=True, slots=True)
class RowKey:
    position: int                     # zero-based position in the batch
    digest: bytes                     # 32-byte SHA-256 of the row-key-v1 form
    unconfirmed: tuple[tuple[str, str], ...]   # (target field, "spelling" | "precision")

@dataclass(frozen=True, slots=True)
class RowKeyChunk:
    start: int                        # first position, inclusive
    stop: int                         # last position, exclusive; stop - start <= chunk_size
    keys: tuple[RowKey, ...]

def iter_row_keys(batch: SourceBatch, *, source_kind: str,
                  chunk_size: int = MAX_KEYS_PER_CHUNK) -> Iterator[RowKeyChunk]:
    """Yield the batch's keys in position order, one chunk at a time."""

def notice_columns(batch: SourceBatch, *, source_kind: str) -> tuple[str, ...]:
    """CSV label and amount columns this batch read as numbers or booleans (empty for XLSX)."""
```

**Rules the interface enforces:**
- `chunk_size` must be an integer from 1 to 50,000. Anything else, including `50_001` or a boolean, is refused with an error before any key is computed.
- `source_kind` must be `"CSV"` or `"EXCEL"` (`StagingIngestion.source_kind`). Anything else is refused.
- **Keys are computed lazily, one chunk at a time.** A chunk's keys are built only when the caller asks for that chunk. The function never builds keys for the whole batch, so a caller holding one chunk at a time holds at most 50,000 keys.
  - A 120,000-row batch yields three chunks: positions 0–49,999, 50,000–99,999 and 100,000–119,999.
  - A repeat at positions 49,999 and 50,000 gets the same key in two chunks, and Volume 5 links it through its database (SRS N3).
- Chunks cover every position exactly once, in order. An empty batch yields no chunk.
- The function never modifies the batch: its data, index and column types are unchanged after the call.

**Limit of this promise:** the cap is on keys. The batch itself is still loaded whole by `load_source_batch` (hand-off contract C2), so memory still grows with the configured batch size, exactly as SRS N3 already says.

**Other scope details:**
- **Reused, not copied:** the accepted amount readers. No new parser.
- **Unchanged:** every existing file in `apps/etl`: sources, SER-v1, staging, `load_source_batch`, transforms, attempts, proofs, models, migrations. No migration.
- **Hand-off contract:** `iter_row_keys` and `notice_columns` are added to C8.
- **Volume 5 SRS (after approval):** R07 inputs become `row-key-v1` (§5.4); the report gains parts 1–3 (§9.2); `duplicate_basis` and `unconfirmed_fields` are added (§8.1); T19 uses this interface.

## 8. Tests to write with the implementation

**Database-free**, through the real `CsvSource` and `ExcelSource`:
- every row of §4.1–§4.4;
- NumPy and Python numbers; integer and decimal storage; blanks; `"   "`;
- the amount equivalences; unreadable amounts; booleans never read as amounts;
- the notice; refusal of other source kinds and of bad chunk sizes;
- key identity across batches for every non-notice case;
- the batch left unchanged after the call.

**PostgreSQL:** one sealed CSV and one sealed XLSX import with a repeat across a batch boundary, read back through `load_source_batch`. The repeat must get the same key, and the stored fingerprints must stay unchanged.

**Performance:** the real function is timed on the full demo files and the UCI workbook. The prototype's speed is in §10.

## 9. Acceptance criteria

The table preserves the original criteria for owner review and CI. On 2026-12-10 the owner accepted the prerequisite for Volume 5 with the A5 qualification in §13.6. Independent review of the corrections under A9 and Linux CI remain outstanding.

| # | Criterion |
| --- | --- |
| A1 | Every row of the §4.1 (`13085` / `13085.0`) and §4.2 (`0017` / `17`) tables gives the stated result, through the real readers. |
| A2 | **`TRUE` / `true`**, every row of §4.3: same CSV boolean batch, linked, not confirmed (spelling); text batches, not linked; boolean batch against text batch, linked or not as stated, **with the notice naming the column and batches**; XLSX boolean against text, not linked; XLSX boolean in two batches, linked, confirmed. |
| A3 | **`9007199254740993`**, every row of §4.4: linked across an integer, a decimal and a text batch, always not confirmed (precision); linked with `9007199254740992` only as not confirmed (precision); never confirmed. The same for a 16-digit numeric customer ID. |
| A4 | **120,000-row batch** (configured batch size 120,000): chunks of 50,000, 50,000 and 20,000 in position order, covering every position once. A repeat at positions 49,999 and 50,000 gets equal keys. A chunk size of 50,001 is refused before any key is computed. An instrumented run shows the next chunk is not computed before it is requested, so no more than 50,000 keys exist at once. |
| A5 | XLSX keys are identical across integer, decimal, NumPy and Python storage of the same cell, in any batch. |
| A6 | Amounts: `2` = `"02"` = `2.0`; `1350` = `"1350.00"`; an unreadable amount compares by its exact text; a boolean is never an amount. |
| A7 | Nothing changes: staged records, `content_hash` fingerprints and the input batch are byte-for-byte the same after the call, and no INSERT, UPDATE or DELETE is issued (PostgreSQL test). |
| A8 | The full demo CSV and XLSX still give exactly 341 candidates, all confirmed (the Draft 1 prototype result, §10). |
| A9 | Two code reviews, including an independent review, with no blocking defects. The owner accepts the result. |

## 10. Evidence so far

| Evidence | Result | Status |
| --- | --- | --- |
| Conformance tests in the repository (CSV and XLSX type splits) | The same line encodes differently in two batches | TESTED (2026-12-03); POSTGRES VERIFIED in the owner's focused run on 2026-12-04 (23 passed) |
| Scratch prototype, §3.1 and §4.1–§4.4 cases, real readers (four runs) | Every table row and amount rule as stated | TESTED (2026-12-04, scratch; not repository tests) |
| Full demo CSV, XLSX and no-type-fault variant, in memory (Draft 1 prototype) | No column changes type between batches. All 341 planted copies sit in the same batch as their original. Existing encoding and prototype both find exactly 341 candidates, 0 not confirmed. | TESTED (2026-12-04, scratch) |
| **UCI workbook (K5)**, read-only, in memory, batches of 50,000, Draft 2 prototype | 1,067,371 rows in 22 batches (11 per sheet). **No column changed type between batches**: every batch had the same eight types (`Invoice`, `StockCode`, `Description`, `Country` text; `Quantity` integer; `InvoiceDate` date-time; `Price` and `Customer ID` decimal). The existing encoding and the prototype both found **34,335** repeat candidates, **22,526** of them across batches; 0 not confirmed. Only the counts were compared, not the two candidate sets row by row. Run time 875 s, about 40 s per 50,000 rows, including reading and SER-v1 encoding. | TESTED (2026-12-04, scratch) |

**What the measurements show:**
- **Neither the UCI file nor the demo files trigger the gap at 50,000 rows per batch.** Every UCI batch contains a cancellation invoice and a blank customer ID, so its columns are typed the same way everywhere.
- **Matching across batches matters a great deal.** Two thirds of UCI's repeat candidates (22,526 of 34,335) have their first occurrence in an earlier batch. So Volume 5's database-backed cross-batch linking (SRS N3) is essential whichever key is used.
- **The gap remains real for smaller or cleaner shop files.** A batch without a blank customer ID, without a text code, or without a cancellation changes type. The §4 cases show it. Whether a given shop's file triggers it depends on its content, not its size.
- **Speed.** The prototype's 40 s per 50,000 rows is a prototype figure. The implementation must be measured (§8).

## 11. Side finding: booleans in the accepted converter (not part of this proposal)

The accepted Gate 4 converter treats the two kinds of boolean differently:
- a **Python** `True` is read as quantity `1` and price `Decimal("1")`;
- a **NumPy** `True` is refused as `UNSUPPORTED_VALUE_TYPE`.

(Scratch check, 2026-12-04, TESTED.) The cause is that Python's `bool` counts as an `int`. An XLSX TRUE cell in the quantity column therefore becomes quantity 1 in a batch where that column has mixed values, and an unreadable value in a batch where the column is all TRUE/FALSE.

This is existing, accepted behaviour. It needs a real TRUE cell in a quantity or price column, and it does not affect the demo files. `row-key-v1` avoids it by never treating a boolean as an amount. **Changing the converter is not proposed here.** It would be a separate, owner-authorized ETL decision, and would need a new interpretation version.

## 12. Decisions

| # | Decision | State |
| --- | --- | --- |
| K1 | Approve `row-key-v1` as specified in this Draft 2: forms, precision rule, boolean rule, two match kinds, notice, three-part report, interface and acceptance criteria. | **Approved 2026-12-04.** Implemented (§13); the owner accepted the eight differences in §13.2 on 2026-12-10. |
| K2 | Quantities and prices compare as amounts, not by spelling. | **Approved 2026-12-04**, with the qualifications in this draft: booleans are never amounts; amounts compare at 15 significant digits, marked "precision" beyond that. |
| K3 | CSV missing markers (empty, `NA`, `null`, …) count as one "no value", without a "not confirmed" mark. | **Approved 2026-12-04.** |
| K4 | Reading the snapshot to confirm spellings stays out of scope; the report shows the limit instead. | **Approved 2026-12-04.** |
| K5 | Measure the UCI workbook, read-only. | **Authorized and done 2026-12-04** (§10). |

The owner completed the full-suite rerun and Windows skip checker for the item 8 baseline (§13.5) and the Step C corrections (§13.7). Section 13.6 records the owner’s subsequent decisions.

## 13. Implementation (after K1)

### 13.1 Files

All new and untracked; nothing committed. No existing file in `apps/etl` was changed, and there is no migration.

| File | Content |
| --- | --- |
| `apps/etl/row_keys.py` | The rule, `iter_row_keys`, `RowKey`, `RowKeyChunk`, `ReadingTracker`, `ReadingNotice`, `PrecisionNotice`, `RowKeyError`. Read-only; no database access. |
| `apps/etl/tests/test_row_keys.py` | 80 database-free cases, including the Customer ID and Invoice cases for item 8. Coverage includes every row of §4.1–§4.4 through the real `CsvSource` and `ExcelSource` (each test also asserts the batches were typed as the case needs), A4–A7, the chunk release, decimal settings, the 15-digit rounding against Decimal's own half-even rounding, missing values, text, unsupported types, the documented SHA-256 form, both notices. |
| `apps/etl/tests/test_row_keys_postgres.py` | 4 tests: sealed CSV and XLSX imports with a repeat across differently typed batches, read back through `load_source_batch` (§8, A7). |
| `apps/etl/tests/test_row_keys_presentation.py` | 4 tests: A8 on the full seeded demo dataset, generated into a temporary folder (CSV, no-type-fault CSV and XLSX), plus one fast test of worksheet coordinates across sheet and batch boundaries. |

### 13.2 Accepted implementation differences

1. **The notice interface.** `notice_columns(batch, source_kind)` is replaced. A list of a batch's number and boolean columns cannot show which columns were text in *other* batches, or whether that text could have been spelled differently. Instead, each `RowKeyChunk` carries `readings`, and `ReadingTracker` combines them across an import into `ReadingNotice(field, text_batches, number_batches, boolean_batches)`. Each chunk's readings hold at most 40 pairs (8 fields × 5 kinds: typed number, typed boolean, text susceptible to each kind, and float precision), so the 50,000-key cap is unaffected.
2. **The notice is more precise.** Text counts when a compatible reading could change its form: `0017`, `13085.0`, `true` and a 16-digit ID count; `17`, `TRUE` and `Kurta` do not. Long numeric text is included conservatively because CSV parser rounding can differ from Python float conversion. A boolean-only batch cannot trigger a numeric-text notice, and vice versa. The notice also covers a column mixed within one batch, and the amount columns (an unreadable `2.00000000000000000001` kept as text, against the decimal `2.0` read as quantity 2).
3. **The precision rule is stricter.** A number is also marked when its size is 2⁵³ or more. Without this, the text `10000000000000001` read as the decimal `1e16` (one significant digit) would be confirmed against a real `10000000000000000`. NumPy `float32` values are marked beyond their own, shorter precision. The readers do not produce `float32`.
4. **Errors.** `RowKeyError` (an `ETLError`) is raised for a staged value type the rule does not define, for a canonical column that is missing or present twice, and for reading the keys of a released chunk. The first two checks run before any key is computed. A bad chunk size raises `TypeError` (not an integer, or a boolean) or `ValueError` (outside 1 to 50,000). A bad source kind raises `ValueError`; a batch that is not a `SourceBatch` raises `TypeError`.
5. **A3 for a 16-digit customer ID.** The ID is a label, not an amount. Across an integer and a decimal batch it is linked and not confirmed (spelling and precision). Kept as text in one batch and read as a number in another, it is **not linked**, and the notice names the field. The text keeps all 16 digits, while the number is compared at 15. The quantity `9007199254740993` is an amount, so it links across all three batch types, as §4.4 states.
6. **A precision notice (new, from review finding 1, §13.4).** For each CSV import, `ReadingTracker.precision_notices()` lists every amount field (`quantity`, `unit_price`) with the batches where pandas read it as a binary float. It would appear in report part 3 (§6) beside the reading notice, as a notice, not a count: *"Unit price was read as a decimal number in batch 0. Repeats are compared to 15 significant digits; digits beyond the 15th cannot be checked from staged data."* It adds no fault, hold or exclusion. This applies to unreadable CSV amounts too. An XLSX precision-marked float also gives a notice (§13.7).
7. **Chunks release their keys (new, from review finding 3, §13.4).** `RowKeyChunk` is no longer a frozen dataclass. Its `keys` can be read until the next chunk is requested, the batch is finished or the iterator is closed. After that, reading them raises `RowKeyError`. `start`, `stop` and `readings` stay readable.
8. **Precision notice for a long numeric CSV identifier.** One batch reads `72057594037927945` exactly as an integer. In another batch, a blank in the same column makes pandas read the identifier as a binary float (`72057594037927945` → `72057594037927952`). The two values round differently at 15 significant digits, so the keys miss the repeat. When a CSV identifier read as a float carries the precision mark, the cell also records a `decimal` reading. `ReadingTracker.precision_notices()` then names the field and the affected batch. Both sales keep their original keys and marks. In the Customer ID and Invoice cases, the notice identifies `external_customer_id` or `invoice_no`, respectively, in batch 1.

### 13.3 The owner's first run, 2026-12-04

Command: the focused run of §13.5, with `DATAXAI_REQUIRE_STAGING_POSTGRES=1` (owner-supplied console output).

Result: **63 passed, 1 failed, 0 skipped in 67.23 s.**
- All 57 database-free tests passed.
- All 4 PostgreSQL tests passed: POSTGRES VERIFIED for that version of the module.
- Both CSV A8 tests passed.
- **The XLSX A8 test failed** with `KeyError: 44` in its expected-coordinate step.

Cause: a defect in the **test**, not in the module, and my error. The test looked up each copy's original row in the manifest to find its worksheet position. The manifest has lines only for rows with a planted event or copy. The original that a copy repeats is usually an ordinary clean row, so it has no line (data row 44 was the first). I had not run this test before handing it over; the CSV tests passed only because they compare data-row numbers and need no sheet position.

Fix: the test now takes every data row's worksheet position from the generator's layout rule (each row goes to the sheet of its clean sale's year, in file order, below one header row). Before using it, the test checks the rule:
- against the workbook itself, cell by cell, for every row of every sheet, with each sheet row used exactly once;
- against every sheet position the manifest does give;
- against the workbook's sheet order.

It still requires all 341 copies to link to their exact original rows. A new fast test covers three cases with hand-made positions: the first row of a sheet whose original is in the previous sheet; a repeat in a sheet's second batch; and a repeat across a batch boundary inside one sheet.

The owner reran the PostgreSQL cases after the §13.4 fixes and before item 8 (§13.5).

### 13.4 Review findings and fixes

Three findings besides the XLSX test, as the owner named them: silent precision misses, decimal settings changing keys, and the peak live-key limit. The finding texts were not given to me; this is how I understood them. Each was first reproduced on the unfixed module, then fixed. Each fix was then shown to be needed: putting the old behaviour back makes the tests fail.

| Finding | What was wrong | Fix | Proof |
| --- | --- | --- | --- |
| **Decimal settings changing keys** | The 15-digit arithmetic used `Decimal.normalize()`, `abs()` and Decimal formatting. All three follow the caller's decimal context. Reproduced: under precision 10 / half-even, 28 / round-down and 5 / round-up, the same row got a **different digest each time**. | The 15-digit rounding (half to even), the digit count and the 2⁵³ test now use exact integers from `Decimal.as_tuple()`; no context is consulted. The accepted converters run under an explicitly built copy of Python's documented default context (precision 28, half-even), so a caller's settings, or a changed `decimal.DefaultContext`, cannot reach them. The caller's own context is restored afterwards. | 14 tests: six contexts (including precision 3, other roundings, `Inexact`/`Rounded` traps, a narrow exponent range) × CSV and XLSX, a changed `DefaultContext`, and no leak back to the caller. The rounding is checked against Decimal's own half-even on 2,014 numbers. With the old arithmetic restored and the explicit context removed, 11 tests fail. |
| **Silent precision misses** | (a) Under a low decimal precision, `normalize()` rounded a 16-digit number to ≤ 15 digits, so its "precision" mark **disappeared**. Reproduced: at precision 10, the 16-digit customer ID lost its mark. (b) A CSV amount with more than 15 significant digits can be read as a short binary float: `6.9500000000000001` becomes `6.95`. No staged value shows the loss, so the match was confirmed with no warning anywhere (the §5.2 exception, written down but not reported). | (a) The integer arithmetic above: marks no longer depend on settings. (b) The precision notice (§13.2 item 6). Matches stay "confirmed to 15 significant digits", and the report states, per field and batch, that the digits beyond cannot be checked. Marking every such row "not confirmed" instead was rejected: it would mark every price in an ordinary decimal-price CSV, so no match would ever be confirmed. That choice is yours to accept (§13.6). | (a) The settings tests. (b) A test where `6.9500000000000001` and `6.95` link as confirmed and the notice names `unit_price` and batch 0; tests that exact text, integer and XLSX readings give no notice. With the notice reading removed, 2 tests fail. A8 checks the demo files' notices against their batches' column types. |
| **Peak live-key limit** | The usual loop `for chunk in iter_row_keys(...)` keeps the previous chunk bound while the next one is built, so two chunks' keys were alive at once: up to 100,000 at the default size. The A4 test showed only that the next chunk is built lazily, not the peak. Reproduced, measuring live keys whenever a chunk starts building, chunk size 3: old behaviour 3 live each time, fix 0. | A chunk's keys are released before the next chunk is built (§13.2 item 7), and also when the batch ends or the iterator is closed. This module therefore never keeps more than one chunk's keys alive. Keys a caller copies out are the caller's to hold. | A test counts live `RowKey` objects while the next chunk is built, with the usual loop: 0 each time, and at most 4 (the chunk size) while a chunk is held. Further tests cover release on the next request, at the end and on close. With release disabled, 3 tests fail. The 120,000-row test now reads each chunk only while it is current. |

An earlier probe of the peak gave a wrong figure (5). It also counted two keys held by the probe script itself; the measurement above replaces it.

### 13.5 Evidence after the fixes

The following table records runs before §13.2 item 8.

| What | Result | Status |
| --- | --- | --- |
| `test_row_keys.py` | 78 passed (2026-12-04, Windows, `config.settings.test`) | TESTED |
| `test_row_keys_presentation.py` (A8 and coordinates) | **4 passed in 81.4 s** (2026-12-04, no database): CSV 341 copies, no-type CSV, XLSX 341 copies each linked to its exact original, workbook layout checked cell by cell | TESTED |
| `test_row_keys_postgres.py` | 4 passed against the SQLite test database. The owner's separate PostgreSQL runs are recorded in §13.3 and below. | TESTED (SQLite) |
| Mutation checks | Seven deliberate breaks, each in its own process: the four of the first round plus the three of §13.4. Each made the tests fail. | TESTED |
| Existing tests | `test_validation_handoff.py` still 13 passed | TESTED |
| Speed on UCI | Not measured | NOT VERIFIED |
| Independent follow-up review and owner acceptance (A9) | — | Closed by the owner on 2026-12-12 (§13.8) |

**Owner-reported runs on 2026-12-04**

| Code and scope | Reported result |
| --- | --- |
| After §13.4, before item 8. Focused run with PostgreSQL required. | **86 passed in 194.03 s** (78 database-free, 4 PostgreSQL, 4 demo-file cases). POSTGRES VERIFIED for this revision. |
| After item 8. Only the Customer ID and Invoice cases of `test_a_long_identifier_read_as_a_float_in_one_batch_gets_a_precision_notice`, using `config.settings.test`. | **2 passed in 2.51 s**. TESTED for these two cases. |

**Owner's Windows results supplied 2026-12-06 (final item 8 code)**

| Run | Result |
| --- | --- |
| Focused row-key run with PostgreSQL required | **88 passed, 0 skipped in 138.04 s** (80 database-free, 4 PostgreSQL, 4 demo-file cases). TESTED and POSTGRES VERIFIED within this scope. |
| Full regression suite | 2,028 collected. **1,982 passed, 0 failed, 3 setup errors, 43 skipped in 634.62 s**. All 88 row-key and 23 hand-off conformance cases passed within this run. |
| Windows skip checker | All 43 skips were on the allow list. The checker reported `RESULT: FAIL (3 problem(s))` for the three setup errors. |

All three errors came from the source fixture in `test_ingestion_sources_postgres.py`. Its explicit `TEST_SOURCE_DATABASE_URL` was empty, so the fixture stopped before connecting. On the owner's subsequent focused retry, all three cases errored during setup in 2.88 s. The explicit target passed validation, then the source probe reported PostgreSQL unavailable. The probe uses this message for database errors during connection or seed queries. The output does not identify which operation failed.

On the next focused retry, the owner explicitly supplied the project's configured source connection to the test process. The PostgreSQL preflight reached both servers and confirmed that the application role could create disposable test databases. All three source-ingestion tests passed in 7.48 s with zero skips. **POSTGRES VERIFIED** for these three cases. This focused retry preceded the final full-suite run.

**Final Windows full-suite run and skip checker, reported 2026-12-06.** The owner's checker reported `RESULT: PASS` for 2,028 cases. The matching JUnit XML records **1,985 passed, 43 skipped, 0 failed and 0 errors** in 615.614 s. All 43 skips were on the Windows allow list. Within those totals, all 88 row-key cases, 23 hand-off conformance cases and three previously blocked source-ingestion cases passed. The full-suite evidence is **LOCALLY VERIFIED** for this Windows run.

Owner's focused rerun command, with PostgreSQL required and the worktree settings file in place. Expected on the pre-Step-C item 8 code: **88 passed, 0 skipped** (80 database-free, 4 PostgreSQL, 4 demo-file cases).

```powershell
Set-Location D:\dataxai-etl-4.9; $env:DATAXAI_REQUIRE_STAGING_POSTGRES = "1"; D:\dataxai\dataxaienv\Scripts\python.exe -m pytest apps/etl/tests/test_row_keys.py apps/etl/tests/test_row_keys_postgres.py apps/etl/tests/test_row_keys_presentation.py -q -rs -o addopts=""
```

### 13.6 Owner decisions

On 2026-12-10 the owner accepted all eight §13.2 differences and accepted `row-key-v1` for use in Volume 5. The same approval covers D15(a) and the [Gate 3 hand-off contract](etl-validation-handoff.md). The owner's wording was:

> I approve all four Step D decisions as recommended, including the documented Excel precision limitation. Proceed to Step E.

**A5 qualification.** Equivalent staged numeric values compare equally across storage types. If Excel promotes an integer to a float and changes its value before staging, the two digests can differ. Precision notices identify observable risks by field and batch. Both sales stay in the import. A notice alone creates no candidate. Confirmation applies only to the staged forms under §3.

**A9 and CI.** The owner has accepted this scope. Independent review of the Step C corrections is DEFERRED to the complete Volume 5 review. Linux CI for the prerequisite is NOT VERIFIED.

### 13.7 Step C corrections, 2026-12-07

**Owner evidence before the correction.** The owner ran the three new database-free regression cases. All three failed at the expected final assertion in 7.55 s. The reader fixtures established a CSV blank staged as text in one batch and missing in another, a CSV stock code rounded to zero, and an XLSX numeric customer ID promoted from `72057594037927945` to `72057594037927952`.

**IMPLEMENTED.** K3 now unifies default CSV missing-marker spellings left as text with staged missing values. Reading notices pair at-risk numeric or boolean text only with compatible batches. Precision notices cover rejected CSV float amounts and precision-marked XLSX floats. The latter two example repeats can still receive unequal digests. Their field and batch notices describe the loss. The tests include sealed PostgreSQL replay of the three reported cases.

**TESTED** on the corrected code, 2026-12-07. The owner's Windows run of `TestRowKeyReviewRegressions` collected 10 cases. All 10 passed in 3.02 s with zero skips and exit code 0, including all three cases that failed before correction. The complete console log is `dataxai-step-c-after-fix-20261207-225955.txt` in the owner's Downloads folder.

**LOCALLY VERIFIED** for the focused Windows run on 2026-12-07, reviewed 2026-12-09. The owner's log `dataxai-step-c-focused-20261207-230248.txt` in Downloads records **100 passed in 127.10 s**, zero failures, errors or skips, and exit code 0. The 90 database-free cases include the 10 regressions above.

**POSTGRES VERIFIED** for all six focused PostgreSQL cases. The new cases cover the CSV missing-value match, the CSV rounding notice and the XLSX precision notice after staging and replay. The CSV and XLSX read-only checks also passed, including the fingerprint comparisons.

**TESTED** for all four presentation cases. The full CSV and XLSX each matched exactly 341 planted copies to their expected originals. All were confirmed, with zero extra candidates. The CSV variant matched its own manifest, and the XLSX coordinate case passed.

**LOCALLY VERIFIED** for the owner's Windows full-suite run on 2026-12-09, reviewed 2026-12-10. Both PostgreSQL servers passed preflight. The console log and JUnit report in Downloads (`dataxai-step-c-full-20261209-215406.txt` and `.xml`) agree on 2,040 cases, with **1,997 passed, 43 skipped, zero failures and zero errors**. Pytest reported 795.92 s and exit code 0. The Windows checker returned `RESULT: PASS` and exit code 0. All 43 skipped cases and their reasons matched `ci/allowed_skips_windows.txt`.

These totals include all 100 row-key cases, all 23 hand-off conformance cases and the three PostgreSQL source-ingestion cases, each of which passed. The earlier results in §13.5 apply to the preceding code.

Pytest issued one warning about `record_property` with the `xunit2` JUnit format in `test_postgres_fetch_disconnect_preserves_committed_prefix`. That test passed and its `disconnect_failure_operation` property is present in the XML.

The owner accepted the A5 qualification on 2026-12-10 (§13.6).

### 13.8 A9 closure, 2026-12-12

The statements in §13.6 and above describe their own dates. They remain as historical records.

- **Linux CI.** PR #24 merged the prerequisite into `main` at `c65c3bb`. Its CI [run 48508157590](https://github.com/MianArslan09/DataXAi/actions/runs/48508157590) on `c31ccfe` passed `lint`, `test` and `docker-build`.
- **Review 1 (Codex, CX-1).** No blocking defect was found. Codex made the Step C corrections, so this review is not independent.
- **Review 2 (Claude, independent of the corrections).** Claude rebuilt the module as handed over on 2026-12-04. The three cases in the owner's before-fix log fail on the rebuild in the same way, which confirms it. Claude reviewed the diff and probed the merged code with pandas 2.3.3. All five corrections are correct, with no blocking defect. They add warnings only, never links. Claude wrote the 2026-12-04 module, so this review is independent of the Step C corrections only. The report is in `_local_archives/claude-reports/`, outside the repository.
- **Known limits, accepted with the closure.** Some text that Python reads as a number, such as `1_7`, can produce an extra reading notice. The Volume 5 caller must not hold keys from a released chunk, so Gate 5.3 handles each chunk in a short-lived helper and measures the caller in T19.
- **Owner decision.** On 2026-12-12 the owner closed A9 with the words:

> Yes, close A9

With A1–A9 met, `row-key-v1` is accepted with the A5 qualification, and no review item remains open.
