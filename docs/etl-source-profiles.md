# ETL Source Profile Register

Author: M Arslan Ahmad
Volume 4.9, Gate 2, deliverable 1 (plan v2 §5.1 item 1). Draft 2, 2026-12-02.
Status: **ACCEPTED by the owner with Gate 2 on 2026-12-02,** after three Codex Gate 2 reviews (no blocking defects remain). On 2026-12-02 the owner approved `Europe/London` for UCI (D2-UCI, profile version 2), the UCI non-product code list v1 (§3.4) and list v2, which adds the five gift-voucher codes v1 missed (§3.4.1).

## 1. Purpose and rules

Every data source DataXAi ingests has one entry here. An entry is a documented set of properties, each with its evidence. The loading and analysis rules in `docs/etl-loading-policies.md` (D2–D6) read their inputs from these entries, so UCI Online Retail II and the Pakistani presentation dataset are each treated by their own rules.

Rules for every entry:

- **Documented, never inferred.** A property comes from the data's documentation, the data owner, or, for synthetic data, our own specification. Profiling evidence can support or contradict a property; it never sets one on its own (plan v2 §5.2, rule 1).
- **Never borrowed.** No property is copied from another source. The application display zone (`TIME_ZONE = "Asia/Karachi"`) is not a source timezone.
- **Versioned.** Any change to an entry creates a new `version`. Earlier versions stay listed, so a past run can be explained under the version it used (FR-11).
- **Explicit offsets win.** An explicit timestamp offset, such as `2026-03-02T10:15:00+05:00`, takes precedence over the profile's timezone. The existing date contract already does this (`timezone_origin = "explicit_offset"`).
- **Personal data is counted, never printed.** Profiling evidence reports customer identifiers only as counts and rates.

### 1.1 Property set

| Property | Meaning |
| --- | --- |
| `profile_name`, `version` | Identity. Any change gives a new version. |
| Source and provenance | Where the data comes from; real or synthetic; its documentation |
| `timezone` | IANA zone, or `unknown`, with evidence |
| `date_order` | `DMY`, `MDY` or none, with evidence. It governs slash dates only. |
| `currency` | ISO 4217 code. Never converted; never mixed in one analysis. |
| Return and cancellation convention | How the source marks a return, and the one authoritative signal (D4 rule 3) |
| Non-product codes | A versioned list. Each entry is a stock code (exact, case-sensitive match after trimming), its meaning and its evidence (D5). |
| Customer identifier | The field, what counts as blank, and whether it is personal data (D6) |
| Header layout | Whether it matches the eight canonical headers (`CANONICAL_COLUMNS`) |

**Note added 2026-12-25.** Since import mapping step S1.1 (owner accepted on 2026-12-25), a CSV or XLSX file with other headers can be read through a confirmed column mapping ([contract](import-mapping-contract.md)). The mapping belongs to the import, not to a profile, so no profile entry or version changed. The entries below keep their header layouts. A new profile, `pk-retail`, is planned for step S1.2 and will be added as a new entry.

### 1.2 How a profile reaches the code today

The timezone and date order already have a runtime form: `SourceDateProfile(name, date_order, timezone, provenance)` in `apps/etl/transforms/date_contract.py`. A configured setting requires a nonblank provenance. The other properties (currency, return convention, non-product list, customer identifier) have **no runtime form yet**. Volumes 5–9 enforce them, as the policies document states. This register defines them; Gate 2 adds no production code.

### 1.3 Profiling evidence used here

Both entries cite the read-only profiler `scripts/profile_source_file.py`, version 1.0.0. The owner ran it on 2026-12-02 against the files below. The outputs (`*_profile.json` and `*_profile.txt`) are kept in the owner's evidence folder `dataxai-4.9-gate2-profiles`, outside the repository.

| File | SHA-256 | Result |
| --- | --- | --- |
| `online_retail_II.xlsx` | `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980` | `PROFILED` |
| `pk_presentation_v1.csv` | `0851c55ea36a367a321215d51a6d5de5bf1a54e5f0f1a93b8abc147c2d93e387` | `CONFORMANCE PASS` |
| `pk_presentation_v1.xlsx` | `4f56c558c0ef3d219844f3c89bc91b9cb84ba819a1bc2eb4e6ebe16033c8fd57` | `CONFORMANCE PASS` |
| `pk_presentation_v1_no_type_faults.csv` | `ce71827d761121d3ba34cb3c56b6cff662eb02999c24dcd679db6dadf90d640e` | `CONFORMANCE PASS` |

Status: profiler 1.0.0 IMPLEMENTED, TESTED, LOCALLY VERIFIED and UCI VERIFIED. The owner's full-suite run after it was added gave 1,706 passed, 43 allowed skips, 0 failed, checker PASS.

**Profiler 1.1.0** (after the Codex Gate 2 review) adds four checks for the presentation dataset:
- the manifest's own digest;
- one manifest line per row;
- each entry's injected value following from its clean value (spec §6.3);
- every visible planted value in the file having its entry.

It also counts malformed clock times instead of failing on them, blocks a repeated required header, and tests the return prefix exactly as the production rule does.

**Profiler 1.2.0** (after the second Codex review) reads every distinct description of a stock code, not only the most frequent one. It also surfaces codes from the same lettered code family as a flagged code. Together these found the vouchers that list v1 missed (§3.4.1).

**Profiler 1.3.0** (after the third Codex review) lists every candidate in the JSON report; 1.2.0 cut the list to 100 by row count, which hid four rare vouchers in the full UCI file. Codes flagged by their name, a description or their family now come before the weaker single-quantity hints. The text report shows the first 100 and says how many it left out. The presentation check now also rejects a manifest entry whose `data_row` lies outside the file or disagrees with its `csv_line`.

Apart from the non-product candidates, none of these changes is expected to alter the figures in this register. The owner's reruns with 1.3.0 will confirm this and become the current evidence.

## 2. Register

| `profile_name` | Current version | Source | Status |
| --- | --- | --- | --- |
| `uci-online-retail-ii` | 2 (`timezone: Europe/London`) | UCI Online Retail II workbook, real data | Owner approved D2-UCI and the non-product lists v1 and v2 on 2026-12-02; v2 is current |
| `pk-presentation` | 1 | Synthetic Pakistani presentation dataset | Proposed; follows the approved spec (D18, Draft 4) |
| `pk-retail` | 1 | A Pakistani shop's own files read through a confirmed column mapping (S1.2) | Added 2026-12-25 for step S1.2; owner accepted 2026-12-25 |

## 3. `uci-online-retail-ii`

### 3.1 Source and provenance

| Item | Value |
| --- | --- |
| Dataset | Online Retail II, UCI Machine Learning Repository, dataset 502 |
| Citation | Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning Repository. https://doi.org/10.24432/C5CG6D |
| Licence | Creative Commons Attribution 4.0 International (CC BY 4.0) |
| Description | The repository page describes the data as transactions of "a UK-based and registered, non-store online retail" between 01/12/2009 and 09/12/2011. |
| Real or synthetic | Real transaction data |
| Local file | `online_retail_II.xlsx`, 45,622,278 bytes, two sheets: `Year 2009-2010` (525,461 rows) and `Year 2010-2011` (541,910 rows), 1,067,371 rows in total. Kept in `data/`, ignored by Git. |

The repository page was read on 2026-12-02. It is the only documentation; the workbook carries no notes of its own.

### 3.2 Properties

| Property | Value | Evidence |
| --- | --- | --- |
| `profile_name`, `version` | `uci-online-retail-ii`, `2`. Version 1 (`timezone: unknown`) is kept for history. | This register |
| `timezone` | **`Europe/London`** (version 2): an **owner-approved assumption** (D2-UCI, 2026-12-02), not a fact stated by the source. Version 1 was `unknown`. | The repository page gives `InvoiceDate` as "the day and time when a transaction was generated" and states no timezone. The decision rests on the evidence in §3.3. |
| `date_order` | None | Every `InvoiceDate` is a native Excel datetime cell (1,067,371 of 1,067,371), so no slash date is ever parsed. If the data were re-exported as text, this would need profiling again under a new version. |
| `currency` | `GBP` | The repository page gives the unit price "in sterling". |
| Return convention | `Invoice` starting with `C` together with a negative `Quantity`. The **invoice prefix** is the authoritative signal (D4 rule 3); the sign is evidence only. | The repository page: an invoice code starting with "c" "indicates a cancellation". The current transform derives `is_cancellation` from the `C` prefix alone (`transforms/business_rules.py`). |
| Non-product codes | **List v2, owner approved 2026-12-02** (§3.4.1): 28 codes, 6,014 rows. List v1 (23 codes) is kept for history. | Owner-run profiler, 2026-12-02, reviewed by hand; Codex Gate 2 reviews |
| Customer identifier | `Customer ID`, a 5-digit number stored as a numeric cell. Blank means a missing cell. It is a **pseudonymous identifier**: it names no one, but refers to one real customer, so it is treated as personal data (counted, never printed). | Repository page; profiler |
| Header layout | Canonical: both sheets carry the eight canonical headers in order. | Profiler header check |

### 3.3 Timezone evidence (for the D2-UCI decision)

**For `Europe/London`:**

- The repository describes a UK-based and registered retailer, and the prices are in sterling.
- 981,330 of 1,067,371 rows (91.9%) have `Country = United Kingdom` (Volume 4.1 inspection recorded in `docs/PROJECT_STATE.md`).
- **The daylight-saving test is consistent with UK local time.** If `InvoiceDate` were stored in UTC, trading hours would appear one hour earlier during British Summer Time than in winter. They do not:

  | Months | Invoices | Average invoice hour | Invoices before 09:00 | Invoices from 18:00 |
  | --- | --- | --- | --- | --- |
  | April–October (summer) | 30,306 | 12.76 | 2.50% | 2.79% |
  | November–March (winter) | 23,322 | 12.88 | 2.25% | 2.84% |

  The difference is 0.12 hours, against the 1.0 hour that UTC storage would produce. In 23 of 25 months the first hour holding at least 1% of the month's invoices is 08:00 or 09:00. In 23 of 25 months the busiest hour is 12:00 or 13:00; the exceptions are April 2010 (10:00) and December 2010 (15:00), one in each season. Invoices are counted once each, on their first row.

**Against, or missing:**

- Neither the dataset nor its description states the timezone of `InvoiceDate`.
- The test supports the assumption; it does not prove it. A system that recorded UK wall-clock time in some other zone would also pass.

**Test limits:**

- British Summer Time began on 28 March 2010 and 27 March 2011 and ended on 31 October 2010 and 30 October 2011. Grouping by whole months puts those last days of March in winter and the last days of October in summer. Both mismatches are a few days, too short to hide a one-hour shift.
- August 2011 has 22 invoices at 06:00 and none at 07:00. This looks like one early session, not a shift: the rest of that month follows the usual pattern.

**Decision (D2-UCI): approved by the owner on 2026-12-02.** `Europe/London` becomes version 2 of this profile. It is recorded as an assumption supported by evidence, not as a fact stated by the source. Version 1 (`unknown`) is kept.

**Effect on data already processed:** none yet. The recorded full UCI run used the unconfigured profile, so its 1,067,371 rows stay `TIMEZONE_UNKNOWN` (`docs/PROJECT_STATE.md`). Version 2 takes effect only when a **new transformation attempt** runs with it over the same staged rows; staging and earlier results are never edited (plan v2 §5.2, rule 5). Whether the existing single-batch path supports that second attempt on a bound ingestion is confirmed in Gate 3 (item C6). Version 2 is not yet wired into any run.

Version 2:

```python
SourceDateProfile(
    name="uci-online-retail-ii",
    date_order=None,
    timezone="Europe/London",
    provenance=(
        "UCI Online Retail II (doi:10.24432/C5CG6D): UK-based retailer, prices in sterling; "
        "timezone not stated by the source. Owner-approved assumption (D2-UCI), supported by "
        "the 2026-12-02 daylight-saving profile."
    ),
)
```

### 3.4 Non-product code list v1 (owner approved 2026-12-02)

The profiler flags a stock code as a candidate when the code has no digits, when a description looks like a fee, or when the code always has quantity 1 with varying prices. It flagged 57 codes. They were reviewed by hand against their descriptions. The owner approved the 23 codes below on 2026-12-02; together they cover **6,000 rows** (0.56%).

| Code | Meaning | Rows | Evidence (description in the file) |
| --- | --- | --- | --- |
| `POST` | Postage | 2,122 | `POSTAGE` |
| `DOT` | Website postage | 1,446 | `DOTCOM POSTAGE` |
| `C2` | Carriage | 282 | `CARRIAGE` |
| `23444` | Next-day carriage | 81 | `Next Day Carriage` |
| `23574` | Packing charge | 17 | `PACKING CHARGE` |
| `M` | Manual adjustment | 1,421 | `Manual` |
| `m` | Manual adjustment (lower case) | 5 | `Manual` |
| `D` | Discount | 177 | `Discount` |
| `S` | Samples | 104 | `SAMPLES` |
| `BANK CHARGES` | Bank charges | 102 | `Bank Charges` |
| `AMAZONFEE` | Marketplace fee | 43 | `AMAZON FEE` |
| `CRUK` | Charity commission | 16 | `CRUK Commission` |
| `ADJUST` | Manual adjustment | 67 | `Adjustment by …` |
| `ADJUST2` | Manual adjustment | 3 | `Adjustment by …` |
| `23595` | Adjustment | 2 | `adjustment`, `re-adjustment` |
| `B` | Bad-debt adjustment | 6 | `Adjust bad debt`. All five negative prices in the file are on this code (Volume 4.1 inspection). |
| `TEST001` | Test product | 15 | `This is a test product.` |
| `TEST002` | Test product | 2 | `This is a test product.` |
| `gift_0001_10` | Gift voucher, £10 | 16 | `Dotcomgiftshop Gift Voucher £10.00` |
| `gift_0001_20` | Gift voucher, £20 | 29 | `… Gift Voucher £20.00` |
| `gift_0001_30` | Gift voucher, £30 | 29 | `… Gift Voucher £30.00` |
| `gift_0001_40` | Gift voucher, £40 | 7 | `… Gift Voucher £40.00` |
| `gift_0001_50` | Gift voucher, £50 | 8 | `… Gift Voucher £50.00` |

Row counts are rows in the file, including any description variants and blank descriptions under the same code.

**Flagged but not on the list** (treated as products):

| Codes | Why left out |
| --- | --- |
| `PADS` (19 rows) | `PADS TO MATCH ALL CUSHIONS` reads as a product. Its price pattern is unusual, but that is a Volume 5/7 matter, not a non-product one. |
| `DCGSSBOY`, `DCGSSGIRL` (48 rows) | `BOYS PARTY BAG`, `GIRLS PARTY BAG`: products sold through the web shop |
| `DCGSLBOY`, `DCGSLGIRL`, `GIFT` (1 row each) | Blank descriptions, so no evidence that they are not products. The `DCGS…` codes resemble the web shop's party-bag products. Owner decision 2026-12-02: treated as products. |
| Carriage clocks and lanterns (`85168A`, `85168B`, `23099`, `21347`) | Products. "Carriage" here is part of the product name. |
| Bird feeders (`23465`, `23466`) | Products. "Feeder" matched the fee rule. |
| Jewellery and gift items with quantity always 1 (for example `90054`, `90181A`, `21595`) | Products sold singly |
| 51 product codes flagged by profiler 1.2.0 and later only because a few of their rows carry a stock note, for example `22139` (`amazon`), `21181` (`adjustment`), `22355` (`test`), `48189` (`damaged`) | Products. The note describes individual stock-adjustment rows, not the code, so the code stays a product. Those rows are a row-level matter for Volume 5. They are the likely source of many of the 3,457 negative quantities without a `C` prefix (§3.5). |
| `C3` (1 row, blank description; flagged by profiler 1.3.0 as a sibling of `C2`) | Not on the list: a single-letter family is weak evidence, and one blank row cannot show what the code is. This follows the rule used for `GIFT`. Owner confirmed 2026-12-02. |

**Not covered:** the profiler finds only codes its rules flag. A non-product code with digits, a product-like description and varied quantities would not appear. The Volume 4.1 inspection (`docs/PROJECT_STATE.md`) found the same administrative codes, which gives some assurance. A code found later is added in a new list version; it never changes version 1.

**Why "code has no digits" and not the plan's "codes with no letters":** most UCI product codes are all digits. The Codex Gate 2 review counted 5,304 distinct UCI stock codes: "no letters" flags 3,590 of them, "no digits" flags 17. The rule only suggests candidates for a person to review; it decides nothing.

#### 3.4.1 List v2 (owner approved 2026-12-02)

**Why v1 missed codes.** Profiler 1.0.0 judged each code by its single most frequent description. When blank descriptions outnumbered a voucher description, the voucher went unseen. Codex read both workbook sheets and reported the codes below. Profiler 1.2.0 reads every distinct description and surfaces codes from the same family (for example `gift_0001_*`), and 1.3.0 reports every candidate. Codex's rerun of 1.3.0 on the full workbook listed all five codes. Claude did not read the workbook; the owner's 1.3.0 UCI run is the owner-side confirmation.

| Code | Rows (Codex) | Evidence (Codex) | Decision |
| --- | --- | --- | --- |
| `gift_0001_70` | 3 | One row reads `Gift Voucher £70.00` (`Year 2009-2010`, Excel row 235293) | Added |
| `gift_0001_80` | 4 | Two rows read `Gift Voucher £80.00` (`Year 2009-2010`, rows 31081 and 56448); one row is a return | Added |
| `22016` | 3 | One row reads `Gift Voucher £100.00` (`Year 2010-2011`, row 287646); two descriptions are blank | Added |
| `gift_0001_60` | 2 | Both descriptions blank; same code family as the approved vouchers | Added by owner decision; the descriptions alone cannot settle it |
| `gift_0001_90` | 2 | Both descriptions blank; same code family | Added by owner decision, as above |

The owner approved all five on 2026-12-02. List v2 is the 23 codes of §3.4 plus these five: **28 codes covering 6,014 rows** (6,000 + 14). Version 1 stays recorded for any run that used it.

### 3.5 Observed characteristics

From the 2026-12-02 profile, except where marked.

| Characteristic | Value |
| --- | --- |
| Rows | 1,067,371 |
| Distinct invoices | 53,628 |
| Invoice prefixes (rows) | digits only 1,047,871; `C` 19,494; `A` 6 |
| Negative quantities | 22,950 rows: 19,493 with a `C` prefix, 3,457 without. The 3,457 are sign conflicts for Volume 5 (`SIGN_CONFLICT_UNEXPLAINED`, FR-14). |
| `C` invoice with a positive quantity | 1 row (`C496350`, Volume 4.1 inspection) |
| Quantity or price values the current converter cannot parse | 0 |
| Blank `Description` | 4,382 rows (0.41%) |
| Blank `Customer ID` | 243,007 rows (22.77%) on 8,752 invoices (16.32%) |
| Identified customers | 5,942 |
| Date formats | One: native datetime cells. No explicit offsets. |
| Date range | 2009-12-01 07:45 to 2011-12-09 12:50 (Volume 4.1 inspection) |
| Fully duplicated rows | 34,335 (Volume 4.1 inspection). Preserved as separate positions (Volume 4). |
| Negative prices | 5, all code `B` (Volume 4.1 inspection) |

## 4. `pk-presentation`

### 4.1 Source and provenance

| Item | Value |
| --- | --- |
| Dataset | Synthetic Pakistani presentation dataset for the fictional shop "DataXAi Demo Store" (decision D12) |
| Specification | `docs/presentation-dataset-spec.md`, Draft 4, approved by the owner on 2026-12-02 (D18) |
| Generator | `scripts/generate_presentation_dataset.py`, version 1.0.0, seed 20261130 |
| Real or synthetic | **Synthetic.** No real shop, customer or transaction. |
| Files | `pk_presentation_v1.csv` and `.xlsx` (sheets `Year 2024`: 24,100 rows and `Year 2025`: 49,332 rows), each 73,432 rows; the `_no_type_faults` variant; and each one's manifest and summary. Kept in the owner's data folder, not the repository. |
| Ground truth | Every injected fault and recorded condition, and every non-product line, is listed in the fault manifest. |

### 4.2 Properties

| Property | Value | Evidence |
| --- | --- | --- |
| `profile_name`, `version` | `pk-presentation`, `1` | Spec §4 |
| `timezone` | `Asia/Karachi` | **Stated design assumption, not an observation:** "Invoice times were generated as Pakistan Standard Time (UTC+05:00, no daylight saving)." (Spec §4; plan v2 §5.2, rule 3) |
| `date_order` | `DMY` | **Design assumption:** the Pakistani convention. It matters only for slash dates, which appear only as injected faults or recorded conditions (spec §6). |
| `currency` | `PKR`, whole rupees | Spec §2 |
| Return convention | `Invoice` starting with `C` (`C-` + the sale's invoice number, for example `C-PK-104233`) together with a negative `Quantity`. The **invoice prefix** is the authoritative signal (D4 rule 3). Refused cash-on-delivery orders are represented the same way (D11). | Spec §3 and §5.3. The current `C`-prefix rule applies unchanged. |
| Non-product codes, list v1 | `DELIVERY` (delivery charge), `COD-FEE` (cash-on-delivery fee) | Spec §5.4. The profiler flagged exactly these two codes and no others. |
| Customer identifier | `Customer ID`, `PKC-` + 6 digits. A missing cell means guest checkout. Synthetic codes, **not personal data**; the profiler still never prints them. | Spec §3 and §5.2 |
| Header layout | Canonical template (D10): the eight canonical headers in order, in the CSV and on both XLSX sheets | Profiler header check |

`SourceDateProfile` form:

```python
SourceDateProfile(
    name="pk-presentation",
    date_order="DMY",
    timezone="Asia/Karachi",
    provenance=(
        "Synthetic presentation data (docs/presentation-dataset-spec.md). Invoice times were "
        "generated as Pakistan Standard Time (UTC+05:00, no daylight saving). This is a stated "
        "design assumption, not an observation."
    ),
)
```

### 4.3 Intake evidence

The profiler checked each file against the spec and its manifest independently of the generator. All nine checks passed on all three files: the summary digest, manifest locations, every injected value and duplicate copy, unparseable values against the manifest's type faults, fault counts against the spec's targets, the predicted first failing batch, the file size range, the return rate and the guest rate.

| Characteristic | Full file | No-type-fault variant |
| --- | --- | --- |
| Rows | 73,432 | 73,432 |
| Distinct invoices | 24,532 | 24,532 |
| Invoice prefixes (rows) | `PK-` 69,854; `C-PK-` 3,379; blank 199 | same |
| Quantity values the converter cannot parse | 142 (114 text, 28 fractional) | 0 |
| Price values the converter cannot parse | 199 | 0 |
| Predicted first failing batch (batch size 50,000) | 0, for both CSV and XLSX | none |
| Negative quantities | 3,387 | 3,393 |
| Negative quantity without a `C` prefix | 128: 114 injected `SIGN_CONFLICT_SALE` and 14 returns whose invoice was blanked (`INVOICE_BLANK`) | same |
| `C` invoice with a non-negative quantity | 114, all injected `SIGN_CONFLICT_RETURN` | same |
| Date formats | `YYYY-MM-DD HH:MM:SS` 73,233; `DD/MM/YYYY HH:MM` or `MM/DD/YYYY HH:MM` 85; `YYYY-MM-DD` 57; text month 57. No explicit offsets. | same |
| Non-product lines | `DELIVERY` 9,800; `COD-FEE` 6,469 | same |
| Blank `Customer ID` | 2,210 rows (3.01%) on 729 invoices (2.97%) | same |
| Identified customers | 3,000 | 3,000 |
| Return lines / sale lines (clean rows) | 6.30% | 6.30% |
| Guest invoices / sale invoices | 3.00% | 3.00% |

The variant has six more negative quantities because six return rows that carry a text or fractional quantity in the full file (for example `-1 pcs`, `-1.5`) are restored to their clean negative value.

The 85 slash dates are 57 injected `DATE_ORDER_CONFLICT` values (US order, invalid under `DMY`) and 28 recorded `DATE_SLASH_DMY` conditions (valid under `DMY`). The 57 date-only values are `DATE_ONLY`, and the 57 text-month values are `DATE_UNSUPPORTED`. The 57 `DATE_INVALID` values keep the ordinary `YYYY-MM-DD HH:MM:SS` shape.

**Hour-of-day note:** the synthetic shop takes orders around the clock, so the daylight-saving test does not apply. `Asia/Karachi` has had no daylight saving since 2009, so every 2024–2025 time has the fixed offset UTC+05:00.

## 5. `pk-retail`

Added on 2026-12-25 for import mapping step S1.2 ([`import-mapping-contract.md`](import-mapping-contract.md) §10.6). It describes a Pakistani shop's own sales files, not a fixed dataset. The shop confirms the facts below for each mapping version, and confirmation is refused if they differ.

| Property | Value |
| --- | --- |
| `date_order` | `DMY` |
| `timezone` | `Asia/Karachi` (UTC+05:00, no daylight saving since 2009) |
| Currency | `PKR`, stored with each confirmed mapping version |
| Non-product list | Version 1: `DELIVERY`, `COD-FEE` |
| Takes a column mapping | Yes; the only profile that does |
| Provenance (exact text in the code) | "Pakistani retail shop files read through a confirmed column mapping (docs/import-mapping-contract.md). Times are Pakistan Standard Time (UTC+05:00, no daylight saving), slash dates are day/month/year and amounts are in PKR. The shop confirms these facts when it confirms its mapping." |

A test checks that the processing profile and the validation registry entry are identical. No real shop's data has been read with this profile yet.

## 6. Change log

| Date | Profile | Version | Change |
| --- | --- | --- | --- |
| 2026-12-02 | `uci-online-retail-ii` | 1 | Proposed entry, `timezone: unknown`; `Europe/London` proposed for version 2 pending D2-UCI; non-product list v1 proposed |
| 2026-12-02 | `pk-presentation` | 1 | Proposed entry from the approved spec (D18) and the intake profile |
| 2026-12-02 | `uci-online-retail-ii` | 2 | Owner approved `Europe/London` (D2-UCI) and the non-product list v1 (23 codes); `GIFT`, `DCGSLBOY` and `DCGSLGIRL` treated as products |
| 2026-12-02 | `uci-online-retail-ii` | 2 | Owner approved non-product list v2: the five gift-voucher codes found by the Codex reviews, 28 codes and 6,014 rows in total |
| 2026-12-25 | `pk-retail` | 1 | Added for import mapping step S1.2: `DMY`, `Asia/Karachi`, `PKR`, non-product list v1 (`DELIVERY`, `COD-FEE`); owner accepted with S1.2 the same day |
