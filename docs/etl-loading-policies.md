# ETL Loading and Analysis Eligibility Policies (D2–D6)

Author: M Arslan Ahmad
Volume 4.9, Gate 2, deliverable 4 (plan v2 §5.1 item 4). 2026-12-02.
Status: **ACCEPTED by the owner with Gate 2 on 2026-12-02.** Codex checked the arithmetic of both worked examples (§8) and the §2 code facts, and found no blocking defect. These rules define eligibility; later volumes enforce them.

## 1. Purpose and scope

These rules say which staged rows may be loaded into the warehouse, and which loaded rows may enter each analysis. Each rule gives its rationale, the thesis requirement it serves, the eligibility code it uses, and the volume that will enforce it.

- **4.9 defines; it does not enforce.** Gate 2 adds no production code. Volume 5 reports findings, Volume 6 controls publication to the warehouse, and Volumes 8 and 9 build the forecasting and customer-value datasets.
- **The inputs come from the source profiles** in `docs/etl-source-profiles.md`: timezone, date order, currency, return convention, non-product codes and customer identifier.
- **ETL transformation is not the Validation Engine.** Nothing here moves validation, healing or analysis logic into the transform layer. The transform's existing outputs (row outcomes and date evidence) are read, never changed.
- **Staging is never edited.** Raw rows stay exactly as staged (SER-v1). Every resolution is a new, recorded step.

## 2. What the existing ETL produces

These facts were read from the live code at baseline `a749c32` on branch `feat/etl-4.9-verification`.

| Fact | Where |
| --- | --- |
| Each staged row of a completed attempt has one `TransformationRecordResult` with `outcome` `SAFE` or `UNRESOLVED`. | `apps/etl/models.py` |
| Its `interpretation_evidence` holds `schema = "date-outcome-v1"`, `timezone_status`, `timezone_origin` and `issue_code`. | `apps/etl/transformation_attempts.py` |
| `timezone_status` is `UTC_NORMALIZED`, `TIMEZONE_UNKNOWN` or `UNRESOLVED`. `timezone_origin` is `explicit_offset`, `source_profile` or `unspecified`. | `apps/etl/transforms/date_contract.py` |
| **A row with an unknown timezone is `SAFE`.** `TIMEZONE_UNKNOWN` is a SAFE outcome with `issue_code = null`, not an UNRESOLVED one. `SAFE` therefore does **not** mean loadable. | `apps/etl/transforms/date_normalizer.py` |
| A row with a date issue is `UNRESOLVED`, with `timezone_status = UNRESOLVED` and an `issue_code` such as `DATE_ONLY` or `DATE_ORDER_CONFLICT`. | `date_contract.py`, `DateIssueCode` |
| The business-rule transform sets `is_cancellation` to `True` when the invoice text starts with `C`, `False` otherwise, and `NA` when the invoice is empty, whitespace or null. The invoice is not trimmed first. `DateNormalizer` applies it to SAFE rows only, in memory. **The persisted attempt stores no result payload** (`result_payload` is SQL NULL), so no `is_cancellation` value is stored today. | `apps/etl/transforms/business_rules.py`; `date_normalizer.py`; `transformation_attempts.py` |
| One unparseable quantity or price fails the **whole batch** with `TYPE_CONVERSION_ERROR`, and no row outcomes are stored for it. Live sequential ingestion then stops, so the ingestion cannot reach `COMPLETE`. | `apps/etl/pipeline_runs.py`, `apps/etl/ingestion_runs.py` |
| Warehouse `OrderLine` requires `invoice_no` and a non-null `is_cancellation`, allows a null `customer`, allows negative `quantity` and forbids negative `unit_price`. | `apps/warehouse/models.py` |

## 3. Eligibility vocabulary

Defined in 4.9, enforced later (plan v2 §5.7).

| Code | Level | Meaning | Policy |
| --- | --- | --- | --- |
| `ELIGIBLE` | Row | No hold applies. The row can be published once the Volume 5 and 6 conditions are met. | — |
| `HELD_TIMEZONE_UNKNOWN` | Row | The row's date evidence has `timezone_status = 'TIMEZONE_UNKNOWN'`: it has no explicit offset, and its profile documents no timezone. A row with its own offset still normalizes to UTC under an unconfigured profile. | D2 |
| `HELD_DATE_UNRESOLVED` | Row | The date could not be interpreted (an `issue_code` is present) | D2 |
| `HELD_INVOICE_MISSING` | Row | Blank invoice, so the cancellation status is unknown | D3 |
| `HELD_TYPE_UNRESOLVED` | Row | A value that could not be converted, reported as a row outcome under `interpretation-v2` (Gate 4): the row's evidence has a non-empty `conversion_issues` | D9 / Gate 4 |
| `EXCLUDED_NON_PRODUCT` | Per analysis | A non-product line: left out of product demand and customer value | D5 |
| `EXCLUDED_UNIDENTIFIED_CUSTOMER` | Per analysis | A line with no customer: left out of customer value only | D6 |

**How the codes combine:**

1. **Holds stack.** A row records every hold that applies, not just the first. A row with a blank invoice and an invalid date carries both `HELD_INVOICE_MISSING` and `HELD_DATE_UNRESOLVED`, so fixing one does not hide the other.
2. **A row is loadable only when it has no hold.** Holds block the warehouse; they never delete or edit the row.
3. **Exclusions apply per analysis, after loading.** An excluded row is still a real, loaded transaction. It is left out only of the analyses its code names.
4. **Ingestion comes first.** Row codes apply only to rows of a `COMPLETE` CSV/XLSX ingestion with a sealed completion proof. PostgreSQL-source ingestions stay out until authoritative completion exists (D16, confirmed in Gate 3).

## 4. D2: Source timezones

**Rules** (plan v2 §5.2):

1. **The timezone is a documented property of each source**, set in its profile with provenance. It is never inferred from rows or borrowed from another source. The application display zone (`TIME_ZONE = "Asia/Karachi"`) is not a source timezone.
2. **An explicit timestamp offset takes precedence** over the profile (`timezone_origin = "explicit_offset"`).
3. **Pakistani data uses `Asia/Karachi` only when its documentation establishes Pakistan local time.** For the synthetic presentation dataset it is a stated design assumption (profile `pk-presentation` v1).
4. **UCI uses `Europe/London` as an owner-approved assumption** (D2-UCI, approved 2026-12-02; profile `uci-online-retail-ii` v2). It is supported by the daylight-saving evidence, not stated by the source.
5. **Unknown and unresolvable rows are identified and held**, as below.

**Identification.** For each staged row of a completed attempt, read its `TransformationRecordResult`:

| Condition | Code |
| --- | --- |
| `issue_code` is not null (the outcome is then `UNRESOLVED`) | `HELD_DATE_UNRESOLVED` |
| `timezone_status = 'TIMEZONE_UNKNOWN'` | `HELD_TIMEZONE_UNKNOWN` |
| `timezone_status = 'UTC_NORMALIZED'` | Date-eligible (other holds may still apply) |

Only `UTC_NORMALIZED` rows can ever be loaded.

**Current state of the two sources:**

- **UCI:** the recorded full run used the unconfigured profile, so all 1,067,371 rows are `TIMEZONE_UNKNOWN` and held. Profile v2 takes effect only through a new transformation attempt over the same staged rows; earlier attempts and results are kept. Whether the single-batch path supports that second attempt on a bound ingestion is confirmed in Gate 3 (item C6). If it does not, that becomes an explicit owner decision, not a silent change.
- **Clock-change hours under `Europe/London`:** in the autumn the hour 01:00–02:00 happens twice (`AMBIGUOUS_LOCAL_TIME`), and in the spring the hour 01:00–02:00 is skipped (`NONEXISTENT_LOCAL_TIME`). Either gives `HELD_DATE_UNRESOLVED`. The 2026-12-02 profile found no UCI invoices between 00:00 and 05:59 in any month, so **no such rows are expected**. That is a prediction, to be confirmed by the re-run.
- **Presentation dataset:** with profile `pk-presentation` v1, valid times normalize from UTC+05:00. The injected date faults (`DATE_INVALID`, `DATE_ORDER_CONFLICT`, `DATE_ONLY`, `DATE_UNSUPPORTED`, 57 rows each) are held as `HELD_DATE_UNRESOLVED`. The 28 `DATE_SLASH_DMY` rows resolve correctly under `DMY`.

**Resolution path:** the owner documents the timezone, which creates a new profile version. A new transformation attempt with that version runs over the same staged rows. Nothing is overwritten.

| Serves | Enforced by |
| --- | --- |
| FR-21 and FR-22: weekly units and 90-day windows need a correct source-local date. FR-18: unresolved items are held, not guessed. | Volume 5 reports; Volume 6 publication refuses held rows |

## 5. D3: Blank invoice and unknown cancellation status

- **Staging:** the source value is preserved exactly as received: empty string, whitespace or null (SER-v1).
- **Transform:** `is_cancellation = NA`. It is **never turned into `False`**. The business-rule transform already does this in memory for SAFE rows; whichever later step derives the stored value for loading must keep that behaviour.
- **Identification:** the blank invoice is read from the raw staged value, because the persisted outcome stores no `is_cancellation`.
- **Loading:** `HELD_INVOICE_MISSING`. The row cannot be loaded, because `OrderLine.invoice_no` is required and `is_cancellation` is NOT NULL.
- **Volume 5 finding (FR-12 shape):**

  | Field | Value |
  | --- | --- |
  | `check` | `INVOICE_NUMBER_REQUIRED` |
  | `field` | `invoice_no` |
  | `input_value` | The exact raw staged value (`""`, `"   "` or null) |
  | `source_row` | Staged record id plus (ingestion, batch number, position) and source name or sheet |
  | Consequence | The cancellation status is unknown. The row is excluded from every analysis until it is resolved. |

- **Resolution belongs to Volume 6:** repair from supporting evidence, or quarantine and Manager review.
- **A sign conflict is a separate finding**, `SIGN_CONFLICT_UNEXPLAINED` (FR-14): a negative quantity on a non-`C` invoice, or a positive quantity on a `C` invoice. It does not change the blank-invoice rule, and it does not by itself hold the row.

**Expected counts:**
- UCI has no blank invoices. It has 3,457 negative quantities without a `C` prefix and 1 `C` invoice with a positive quantity: 3,458 sign-conflict findings for Volume 5.
- The presentation file has 199 blank invoices (`INVOICE_BLANK`), of which 14 are returns. It has 114 injected sale sign conflicts and 114 injected return sign conflicts.

| Serves | Enforced by |
| --- | --- |
| FR-12 (the failed rule recorded with its input value), FR-14 (sign conflicts flagged), FR-18 (unresolved items quarantined) | Volume 5 findings; Volume 6 resolution and publication |

## 6. D4: Returns

**Definitions.**

- Every quantity is a **signed source quantity**: sales are positive, returns and cancellations negative.
- **Source-local date:** the UTC-normalized time converted back to the source profile's timezone.
- **Week (D14):** ISO week, Monday to Sunday, of the source-local date.
- **Weekly net units** for product *p* in week *w* = the sum of signed quantities over eligible lines for *p* whose source-local date falls in *w*.
- **90-day net spend** for identified customer *c* after cutoff *t* = the sum of (signed quantity × unit price) over eligible lines for *c* whose source-local date *d* satisfies *t < d ≤ t + 90 days* (D14). The currency is the profile's currency.
- **"Unavailable" is not zero.** A customer who is not eligible has no value; an eligible customer with no activity has 0 (FR-22).

**No-double-count rules:**

1. **One source row gives at most one signed movement per analysis.** The movement's identity is the staged record (ingestion, batch, position). Legitimately duplicated source rows stay separate rows, as accepted in Volume 4. Whether a duplicate is an error is a Volume 5/6 question.
2. **A return is counted only on its own line, in its own period.** The original sale is never reduced, and a return is never moved back to the sale's week.
3. **One authoritative return signal per source**, named in the profile. For both current sources it is the `C` invoice prefix. If a source ever has two signals for the same return (for example a status column and a negative line), the profile names one as authoritative; the other is evidence only and never adds a second movement.
4. **One ingestion per source snapshot feeds an analysis run.** Two ingestions of the same snapshot digest must not both feed one run. 4.9 records the constraint; Volume 6 publication enforces it.
   - **Limit:** this rule only catches the *same file* uploaded twice. Overlapping exports are a different case. A shop may upload January sales, then a January–February export. The two files have different digests, but both contain January. No rule here prevents January being counted twice. That policy is open (§10) and must be decided before warehouse publication.

**Edge cases (stated, not decided here):**
- A week can have negative net units, for example when it holds only returns. The value is kept as computed; Volume 8 decides how forecasting treats it.
- A return inside the window for a sale before the cutoff reduces in-window spend and can make it negative. The value is kept as computed; Volume 9 decides the label treatment.

**Gross versus net** (thesis §2.2.6): 8 mugs sold and 2 returned in one week gives 8 gross units and **6 net units**. DataXAi's declared target is net.

| Serves | Enforced by |
| --- | --- |
| FR-14 (signed returns kept), FR-10 (each source row counted once), FR-21 (weekly units), FR-22 (90-day net spend with currency) | Volume 6 (one ingestion per snapshot); Volumes 8 and 9 (dataset construction) |

## 7. D5 and D6: Non-product lines and customer eligibility

### 7.1 D5: Non-product codes

- **Mechanism:** each source profile holds a versioned non-product code list. A line matches when its stock code, after trimming, equals a listed code exactly (case-sensitive). A run records which list version it used (FR-11).
- **Current lists:**
  - UCI v2: 28 codes, 6,014 rows, owner approved 2026-12-02. It adds five gift-voucher codes that v1 missed (`docs/etl-source-profiles.md` §3.4.1). v1 (23 codes, 6,000 rows) is kept for history.
  - Presentation v1: `DELIVERY` and `COD-FEE`, 16,269 rows.
- **Effect:**
  - Matching lines stay in staging. They are real transactions, so they can enter the warehouse once they meet the same publication requirements as any other row. Being on the list exempts a row from nothing. For example, the five negative-price UCI `B` rows cannot be loaded, because the warehouse rejects negative unit prices.
  - They carry `EXCLUDED_NON_PRODUCT` and are left out of **product demand** (FR-21) and **customer spend** (FR-22, decision D5-b).
  - The processing record states this exclusion for each analysis (FR-20).
- **Not decided here:** how revenue reporting presents them. They remain available to it.

| Serves | Enforced by |
| --- | --- |
| FR-21, FR-22, FR-11 (versioned rules), FR-20 (exclusions stated per analysis) | Analysis-dataset construction in Volumes 6, 8 and 9 |

### 7.2 D6: Customer eligibility

- **Product demand (FR-20):** an otherwise eligible line with a blank customer identifier is included. "Otherwise eligible" means a valid product, a resolved source-local date, a quantity, and no hold.
- **Customer value (FR-22):** defined only for an **identified customer**, meaning a non-blank identifier after trimming. Blank-identifier lines carry `EXCLUDED_UNIDENTIFIED_CUSTOMER` for customer value.
- **Never pooled.** Blank-identifier lines are never merged into one "guest" customer; that would create one falsely valuable account.
- **Personal data:** the UCI `Customer ID` is pseudonymous and treated as personal data. The presentation `PKC-` codes are synthetic. In both cases outputs count identifiers and never print them.
- **Expected volumes:**
  - UCI: 243,007 rows (22.77%) have no customer.
  - Presentation file: 2,210 rows (3.01%) have no customer.

| Serves | Enforced by |
| --- | --- |
| FR-20 (a guest sale counts in product units, not customer history), FR-22 (identified customers only) | Volumes 6, 8 and 9 |

## 8. Worked examples

### 8.1 Returns in their own week (UCI style, GBP)

One customer; source-local dates; cutoff 2026-02-28.

| Line | Invoice | Source-local date | Product | Qty | Unit price | Line value |
| --- | --- | --- | --- | --- | --- | --- |
| L1 | 581001 | Tue 2026-03-03 (ISO week 10) | MUG | +5 | 4.00 | +20.00 |
| L2 | C581001 | Tue 2026-03-10 (ISO week 11) | MUG | −1 | 4.00 | −4.00 |

| Measure | Expected | Why |
| --- | --- | --- |
| Weekly net units, MUG, week 10 | **5** | Only L1 |
| Weekly net units, MUG, week 11 | **−1** | Only L2, in its own week |
| Net units over both weeks | **4** | 5 − 1 |
| 90-day net spend, window (2026-02-28, 2026-05-29] | **16.00 GBP** | 20.00 − 4.00, matching the thesis's £16 illustration |

**Wrong results these rules prevent:**
- Subtracting L2 from week 10 **and** counting it in week 11 gives 4 + (−1) = 3 units in total. That double-counts the return (D4 rule 2).
- Turning −1 into +1 gives 6 units. FR-14 forbids that.

### 8.2 All five policies together (presentation profile, PKR)

Profile `pk-presentation` v1: `Asia/Karachi` (UTC+05:00), `DMY`, PKR. Cutoff 2025-02-28, so the 90-day window is (2025-02-28, 2025-05-29]. The values are illustrative, chosen to follow the dataset's conventions.

| Line | Invoice | Source time (PKT) | UTC | Product | Customer | Qty | Unit price | Line value | Codes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | PK-100001 | Tue 2025-03-04 21:30 | 2025-03-04 16:30 | APP-0012 | PKC-000123 | +2 | 2,500 | +5,000 | `ELIGIBLE` |
| P2 | PK-100001 | Tue 2025-03-04 21:30 | 2025-03-04 16:30 | DELIVERY | PKC-000123 | +1 | 250 | +250 | `ELIGIBLE`; `EXCLUDED_NON_PRODUCT` |
| P3 | PK-100002 | **Mon 2025-03-10 02:00** | **Sun 2025-03-09 21:00** | APP-0012 | (blank) | +1 | 2,500 | +2,500 | `ELIGIBLE`; `EXCLUDED_UNIDENTIFIED_CUSTOMER` |
| P4 | C-PK-100001 | Wed 2025-03-12 10:00 | 2025-03-12 05:00 | APP-0012 | PKC-000123 | −1 | 2,500 | −2,500 | `ELIGIBLE` |
| P5 | `"   "` | Wed 2025-03-12 12:00 | 2025-03-12 07:00 | APP-0012 | PKC-000123 | +1 | 2,500 | +2,500 | `HELD_INVOICE_MISSING` |
| P6 | PK-100003 | `2025-03-13` (no time) | — | APP-0012 | PKC-000123 | +1 | 2,500 | +2,500 | `HELD_DATE_UNRESOLVED` (`DATE_ONLY`) |

| Measure | Expected | Why |
| --- | --- | --- |
| Weekly net units, APP-0012, ISO week 10 (3–9 March) | **2** | P1 only |
| Weekly net units, APP-0012, ISO week 11 (10–16 March) | **0** | P3 (+1) and P4 (−1). P3 is a guest sale, so it counts (D6). P5 and P6 are held. |
| 90-day net spend, PKC-000123 | **2,500 PKR** | P1 + P4 = 5,000 − 2,500. P2 is a delivery charge (D5-b), P3 belongs to no customer (D6), and P5 and P6 are held. |
| Customer value for the guest on P3 | **Unavailable** | Not pooled, not zero (D6) |

**Wrong results these rules prevent:**
- **Weeks from UTC instead of local time:** P3 falls on Sunday 9 March in UTC, which moves it to week 10. Week 10 becomes 3 and week 11 becomes −1. The source-local rule (D14) keeps it in week 11.
- **Counting the delivery charge:** spend becomes 2,750 PKR, and "DELIVERY" appears as a product to forecast.
- **Treating the blank invoice as a sale:** P5 would add +1 unit to week 11 and +2,500 PKR of spend, although it might have been a return. D3 holds it instead.
- **Assuming midnight for P6:** it would add +1 unit and +2,500 PKR from a time the source never gave. D2 holds it instead.

## 9. Before and after Gate 4

**Before Gate 4:** any batch with an unparseable quantity or price fails as a whole, and the ingestion stops. For the full presentation file that is batch 0 in both layouts, so **no presentation row reaches an eligibility decision** under an earlier version. The `_no_type_faults` variant has no such values and was the file for demonstrations until Gate 4.

**After Gate 4:** each unparseable value becomes a per-row `UNRESOLVED` conversion outcome under a new transformation version, and the row carries `HELD_TYPE_UNRESOLVED`. The other rows in the batch then proceed normally. Earlier transformation versions must still replay exactly.

**Gate 4 amendment (design D16, `docs/etl-row-conversion-outcomes.md`), accepted with Gate 4 on 2026-12-03:**
- **Identification:** under `interpretation-v2` the stored evidence schema is `interpretation-outcome-v2`. A row carries `HELD_TYPE_UNRESOLVED` when its `conversion_issues` list is non-empty. Each entry names the canonical field and a reason code, for example `unit_price` / `PRICE_UNPARSEABLE`. The raw value is read from staging, never from the evidence.
- **Holds stack:** a row can carry `HELD_TYPE_UNRESOLVED` together with `HELD_DATE_UNRESOLVED` (an `issue_code` is present) or `HELD_TIMEZONE_UNKNOWN`. A row whose only problem is a value keeps its true date status, for example `UTC_NORMALIZED`.
- **Legacy versions:** ingestions under earlier versions never complete when a value cannot be converted, so they never produce rows with this hold.

## 10. Open items

| Item | Where it is decided |
| --- | --- |
| Whether a second attempt with a new profile version can run on a bound ingestion (C6) | Gate 3 |
| How forecasting treats a week with negative net units | Volume 8 |
| Label treatment when in-window spend is negative | Volume 9 |
| How revenue reporting presents non-product lines | Volume 11 |
| Whether a duplicated source row is an error | Volumes 5 and 6 |
| **Overlapping and cumulative exports** (Codex Gate 2 review). For each source: how cumulative exports, corrected re-exports and genuine duplicate lines are told apart. Acceptance example: a January file followed by a January–February file counts January exactly once. This affects every sales total, forecast and customer-value figure. | Before Volume 6 publication; needs an owner decision |
| **Shop headers that differ from the template** (Codex Gate 2 review). Today a file with `Order No`, `SKU` or `Unit Cost` stops at the header check. A possible route is a preview where the shop confirms each column's meaning, saved as a versioned mapping, keeping the original columns and values. The shop must say whether a price column is the *selling price* or the *cost* before it is used for spend. | Future planning; D10 keeps 4.9 to the canonical template |
| **Where prediction quality is measured** (Codex Gate 2 review). The synthetic dataset proves software behaviour. Its customer and demand patterns are the generator's own design choices, so a model can learn them. Forecast and customer-value quality claims should be measured on later, unseen periods of real data (UCI now, real shops later) and reported separately from synthetic results. | Volumes 8, 9 and 16 |

**Note added 2026-12-25 on "Shop headers that differ from the template".** The owner approved this work on 2026-12-24 as Stage 1 of the DataXAi Standard Sales Format and accepted its first step, S1.1, on 2026-12-25. The ETL can now read a CSV or XLSX file through a confirmed column mapping ([contract](import-mapping-contract.md)). Two approved decisions differ from the route suggested in the row above:

- Columns are renamed while the file is read. The original file stays the bound snapshot, but only mapped columns are staged.
- A shop column that holds a line total, with no unit price, stops the import. No price is computed.

The selling-price confirmation, preview and saved mapping versions are step S1.2. The rules in §2 to §9 are unchanged, and D10 still describes the presentation dataset.

**Note added 2026-12-25 for step S1.2 (owner accepted).** The Seller now confirms, for each mapping version, that the unit-price column is the selling price of one unit, and states the shop's return convention (`NEGATIVE_QUANTITY`, `INVOICE_PREFIX_C`, `STATUS_COLUMN` or `NO_RETURNS`), currency, time zone and date order. The convention is recorded only; validation still applies `rules-v1.1` until S1.5. Because the interpretation reads an order number starting with `C` as a cancellation, a mapped file with such order numbers is refused unless the shop declared `INVOICE_PREFIX_C`. See the [contract](import-mapping-contract.md) §10.
