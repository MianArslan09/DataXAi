# Synthetic Pakistani Presentation Dataset: Specification

| Field | Value |
| --- | --- |
| Author | M Arslan Ahmad (project owner) |
| Version | Draft 4, Volume 4.9 Gate 2 (decision D18) |
| Date | 2026-12-02 |
| Status | **APPROVED by the owner on 2026-12-02 (decision D18), with every §10 recommendation.** Draft 4 answers the third Codex review (§11); the owner approved it without a fourth Codex review. The generator and profiler built from it are LOCALLY VERIFIED, and the owner accepted Gate 2 on 2026-12-02. |
| Decisions applied | D9 (unparseable values included), D10 (canonical template headers), D11 (`C` return convention), D12 (synthetic), D12-b (no real personal data), D14 (ISO weeks, source-local) |

## 1. Purpose

DataXAi's presentation needs a Pakistani e-commerce dataset alongside UCI Online Retail II. No real shop data is available, so the owner decided (D12) to **generate** one.

A generated dataset has one advantage over real data: every injected fault is known. A **ground-truth fault manifest** records each one. Volumes 5–7 can then be scored against known faults (FR-13, FR-23), not against guesses.

The data is fictional. It describes no real business, customer or transaction.

## 2. The fictional business

| Property | Value |
| --- | --- |
| Shop | **"DataXAi Demo Store"** (decision O8): a fictional Karachi-based online shop. The name is deliberately the project's own, so it cannot be mistaken for a real Pakistani retailer. Draft 1's name, "Saaya Online", was dropped because a real Pakistani clothing brand, SAYA, sells similar products online. |
| Channel | Website and app orders delivered nationwide; 65% cash on delivery (COD), the rest prepaid |
| Period | 2024-01-01 00:00 to 2025-12-31 23:59 Pakistan time, 24 months. Covers weekly forecasting and full 90-day CLV windows. Every row, returns included, falls inside this period. |
| Currency | Pakistani rupee (PKR), whole rupees. Never converted or mixed with GBP. |
| Country column | `Pakistan` on every row |
| Cities | Each customer has a home city: Karachi (35%), a major city (45%: Lahore, Islamabad, Rawalpindi, Faisalabad, Multan, Peshawar, Hyderabad, Quetta) or elsewhere (20%). A guest order draws a city with the same shares. The city sets the delivery charge (§5.4). It is **not written to the file**, because the template has no city column (§9); the summary file reports the city distribution. |

## 3. File layout: the DataXAi import template (D10)

The file uses exactly the eight canonical headers that the current source adapters require (`apps/etl/sources/contract.py`, `CANONICAL_COLUMNS`), in this order:

`Invoice, StockCode, Description, Quantity, InvoiceDate, Price, Customer ID, Country`

| Column | Clean format | Example |
| --- | --- | --- |
| `Invoice` | Sale: `PK-` + 6 digits. Return: `C-` + the sale's invoice number. | `PK-104233`, `C-PK-104233` |
| `StockCode` | Category prefix + 4 digits; never digits only, so CSV type inference cannot drop leading zeros | `APP-0012`, `HOM-0031`, `ELA-0007` |
| `Description` | English product name, title case | `Lawn Kurta 3-Piece` |
| `Quantity` | Integer, signed: positive for sales, negative for returns | `2`, `-1` |
| `InvoiceDate` | `YYYY-MM-DD HH:MM:SS`, Pakistan local time, no offset; seconds are always `00` | `2024-03-02 14:05:00` |
| `Price` | Unit price in whole PKR, positive | `1250` |
| `Customer ID` | `PKC-` + 6 digits; empty for guest checkout | `PKC-000123` |
| `Country` | `Pakistan` | `Pakistan` |

**Row order.** Rows are sorted by clean `InvoiceDate`, then `Invoice`, then line number within the invoice. Faults are injected after sorting, so a corrupted date never moves its row. A duplicate copy sits directly after its original.

**Two coordinate systems.** *Clean rows* are the sorted rows before injection. *File rows* are the rows written, including duplicate copies. Removing the duplicate copies from the file rows restores a one-to-one alignment with the clean rows. The manifest uses file-row coordinates.

**Output files**, written to the owner's data folder, never to the repository:

| File | Content |
| --- | --- |
| `pk_presentation_v1.csv` | The dataset |
| `pk_presentation_v1.xlsx` | **Optional (decision O2).** The same rows in the same order, split into sheets `Year 2024` and `Year 2025` by the year of the clean `InvoiceDate`, mirroring the two-sheet UCI workbook. Because rows are sorted by clean date, each sheet is one contiguous block. Every non-empty cell is written as a text cell, so both files carry identical values. A guest `Customer ID` is an **empty cell**, never an empty string. |
| `pk_presentation_v1_manifest.csv` | Ground truth: one line per fault, per recorded condition and per non-product line (§7) |
| `pk_presentation_v1_summary.json` | Seed, generator version and options, Python version, generation parameters (§5.6), row counts, fault counts with both denominators (§6), **predicted** per-batch outcomes (§6.1), the city distribution and SHA-256 digests of the files above |
| `pk_presentation_v1_no_type_faults.csv`, with its own manifest and summary | **Optional (decision O4).** Derived from the full file: the three type-fault fields are restored to their clean values and their manifest events removed; every other fault, condition, row position and duplicate reference is kept (§6.2). For demonstrations before Gate 4. |

## 4. Source profile for this dataset

This becomes the dataset's entry in `docs/etl-source-profiles.md`.

| Property | Value | Evidence |
| --- | --- | --- |
| `profile_name`, `version` | `pk-presentation`, `1` | This specification |
| Provenance | Synthetic presentation data generated by `scripts/generate_presentation_dataset.py` | Generator and seed in the summary file |
| `timezone` | `Asia/Karachi` | Stated design assumption: "Invoice times were generated as Pakistan Standard Time (UTC+05:00, no daylight saving). This is a design assumption, not an observation." |
| `date_order` | `DMY` | Design assumption: Pakistani convention. It matters only for slash dates, which appear only as faults or recorded conditions (§6). |
| `currency` | `PKR` | This specification |
| Return convention | `Invoice` starting with `C`, negative `Quantity`. One authoritative signal (D4 rule 3). | §5.3; matches the current rule in `transforms/business_rules.py` |
| Non-product codes, list v1 | `DELIVERY` (delivery charge), `COD-FEE` (cash-on-delivery fee) | §5.4 |
| Customer identifier | `Customer ID`; blank after trimming means guest checkout. Synthetic codes, not personal data. | §5.2 |
| Header layout | Canonical template (D10) | §3 |

## 5. Generation model

The parameters below are fixed in the generator as named constants and repeated in the summary file (§5.6). Size figures are model results, checked by simulation (§5.5); §8 gives the accepted ranges.

### 5.1 Catalogue: 80 products

| Category | Prefix | Products | Unit price range (PKR) | Examples |
| --- | --- | --- | --- | --- |
| Apparel | `APP` | 35 | 1,200 – 6,500 | Lawn Kurta 3-Piece, Cotton Shalwar Kameez, Embroidered Dupatta |
| Home | `HOM` | 25 | 500 – 8,000 | Ceramic Dinner Set 18-Piece, Cotton Bedsheet Double, Brass Diya Set |
| Electronics accessories | `ELA` | 20 | 400 – 15,000 | Fast Charger 25W, Wireless Earbuds, Power Bank 20000mAh |

- **List price:** drawn **log-uniformly** within the category range and rounded to the nearest PKR 10, so cheaper items are more common, as in real catalogues.
- **Price changes:** about 15% of products change price once during the period, up or down by 5–15%; both prices are recorded.
- **Popularity:** each product gets a rank 1–80 in a seeded random order. Its weight is 1 / rank^0.8, so a few products sell often and many sell rarely. Rank is independent of price.

### 5.2 Customers: about 3,000

- Identifiers `PKC-000001` to `PKC-003000`.
- Purchase behaviour is heterogeneous, so CLV has signal:
  - each customer has a personal order rate and a personal probability of becoming inactive after each order;
  - targets: 30–45% of customers buy once, and the top 10% of customers place at least 40% of customer invoices. The summary reports the actual figures.
- **Guest checkout:** 3% of sale invoices have an empty `Customer ID`. These are real orders with no customer, **not faults**, and the fault step never creates them. Per D6 they count in product demand but never in CLV, and they are never pooled into one "guest" customer. The plan's D18 list mentions "blank customer IDs" among faults; this specification treats them as legitimate guest checkout under D6. The summary file reports their count.

### 5.3 Orders, returns and refused deliveries

- **Sale invoices:** about 22,000.
  - Lines per invoice: 1–6 distinct products, weights 35%, 25%, 17%, 11%, 7% and 5% (mean about 2.45).
  - Each product is chosen by popularity weight (§5.1).
  - Quantity per line: 1–5, weights 55%, 25%, 10%, 6% and 4%. In 0.5% of lines the quantity is instead a bulk order of 10–20.
  - Payment: COD with probability 65%, otherwise prepaid.
- **Times:** Pakistan local time. Order hours follow a daytime and evening pattern, peaking around 13:00–16:00 and 20:00–23:00, with few orders from 02:00–08:00.
- **Seasonality** (approximate, synthetic): order volume peaks before Eid al-Fitr and Eid al-Adha in both years, on Independence Day (14 August), on 11.11 and in the late-November sale; apparel weight rises from November to January.
- **Returns:** targets are 5–8% of product sale lines in total, with about 30% of return lines coming from refused orders. A return is a separate line on invoice `C-<sale invoice>` with the same `StockCode`, the same `Price` and the sale's `Customer ID`. Its quantity satisfies `return_quantity < 0` and `0 < abs(return_quantity) <= sale_quantity`. At most one return invoice exists per sale invoice.
  - **Refused cash-on-delivery orders** ("return to origin"): each COD invoice is refused with probability 3%. Every product line is returned in full, **2–10 days** after the sale. A refused order has no other return.
  - **Ordinary returns:** each product line of a non-refused sale is returned with probability 4.64%, with a quantity drawn uniformly from 1 to the sale quantity. All returned lines of one sale share one return invoice and one date, **3–21 days** after the sale.
  - **Period boundary:** the return date is drawn first. If it would fall after 2025-12-31 23:59, the sale is not returned, as a return after the data extract is not yet visible. Return rates therefore dip for sales in the last three weeks of December 2025; the summary file reports this.
  - A return keeps its own date. A late-December 2024 sale can have its return in January 2025, so in the XLSX the two lines sit on different sheets.

### 5.4 Non-product lines (ground truth, not faults)

| StockCode | Description | Rule | Price (PKR) |
| --- | --- | --- | --- |
| `DELIVERY` | Delivery Charge | One line on each sale invoice whose product subtotal is **below PKR 10,000** (free delivery from PKR 10,000) | 150 in Karachi, 200 in a major city, 250 elsewhere |
| `COD-FEE` | Cash on Delivery Fee | One line on each COD sale invoice whose product subtotal is **below PKR 10,000** | 75 |

The product subtotal uses clean prices and quantities. These lines are real transactions with quantity 1. Under D5 they are excluded from product forecasting and, subject to open decision D5-b, from CLV spend. They are never returned and never carry a fault or condition. A refused COD order returns its product lines only.

Draft 2 used thresholds of PKR 3,000 and 5,000. A simulation of the stated model showed that these give only about 4,000–8,000 non-product lines and a file of about 61,000–65,000 rows, below the acceptance range. Draft 3 raises both to PKR 10,000.

### 5.5 Expected size

From a simulation of §5.1–§5.4 over four seeds, including `20261130`. The simulation omits seasonality and the December return cutoff, which shift the figures slightly.

| Part | Rows |
| --- | --- |
| Product sale lines | about 54,000 |
| Return lines | about 3,300–3,600 (6.1–6.6% of sale lines; 28–31% from refused orders) |
| **Clean product lines** (the fault denominator, §6) | **about 57,000–58,000** |
| Non-product lines | about 14,000–18,000 |
| Clean rows, before faults | about 71,000–76,000 |
| Duplicate copies added by `DUPLICATE_ROW` | about 345 |
| **Rows in the file** | **about 71,500–76,000** |

### 5.6 Parameters recorded in the summary

The summary file repeats every parameter in §5.1–§5.4: the category ranges, price-draw rule, popularity exponent, line and quantity weights, bulk share, COD share, refusal and ordinary-return probabilities, return windows, guest share, city shares and delivery thresholds. It also records the actual figures they produced.

## 6. Fault catalogue

**Injection rules.**
- Faults and recorded conditions are applied after the clean rows are generated and sorted. Every one is listed in the manifest.
- **Exact counts.** Each sampled code has an exact target count, not a random draw (§6.2). Codes are allocated in the order of the tables below: the fault table first, then the recorded conditions `URDU_DIGITS` and `DATE_SLASH_DMY`. For each code, its rows are sampled without replacement, using the seeded generator, from the clean product lines that are **eligible** for that code and not yet chosen. If a code has fewer eligible rows than its target, the generator stops with an error.
- **Not sampled.** Guest checkout (§5.2) and `NON_PRODUCT` lines (§5.4) are produced by the generation model, not by the fault step. They take no part in allocation and have no target count.
- **One event per clean row.** A clean row receives at most one fault or condition.
- **Duplicates.** `DUPLICATE_ROW` chooses its original rows the same way, from rows not yet chosen. Each original therefore stays free of any fault or condition. The inserted copy is one `DUPLICATE_ROW` event and has **no field mutation**: all eight cells equal the original's.
- **Product lines only.** Faults and conditions are applied only to product lines. The "Eligible lines" column says which.
- **Denominator.** Each rate is a fraction of the **clean product lines** (sales and returns), counted **before** duplicate copies are inserted. For `DUPLICATE_ROW`, only the added copy counts as the fault.
- **No null tokens.** No injected value is the empty string or any other pandas default NA token (`""`, `NA`, `N/A`, `null`, `None`, `nan` and the rest of the default set). A quoted empty CSV field is still read as missing, so blank invoices are injected as spaces only (`INVOICE_BLANK`). The only missing cells in the file are guest `Customer ID` fields (§5.2).

**Three levels of behaviour.** For a row with a fault, the current pipeline can do three different things, and the manifest must not confuse them:

| Level | Meaning |
| --- | --- |
| Raw staging | Every batch the ingestion reaches is staged exactly as read, faults included, before any interpretation (`pipeline_runs.py`, `stage_and_run_batch`). |
| Isolated behaviour | What the transform does with the row **in a batch with no other type fault**. This is the column below. It was checked with the live `AliasMapper` and `DateNormalizer`, profile `DMY`, `Asia/Karachi`. For the three type faults, "no other" means the row's own fault is the only one in its batch. |
| Persisted outcome | What is actually stored. In a batch that contains any type fault, `DateNormalizer` raises `TypeConversionError` before row outcomes exist, so the attempt fails with `TYPE_CONVERSION_ERROR` and **no row outcomes are persisted** for that batch. Live sequential ingestion then stops (`ingestion_runs.py`). §6.1 states the predicted result per batch. |

Baseline: `a749c32`. Gate 4 is scheduled to replace batch failure with a per-row outcome under a new transformation version.

| Code | Field | Eligible lines | What is injected | Rate | Example → clean value | Isolated behaviour (batch with no other type fault) | Expected to be found by |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `QTY_UNPARSEABLE` | Quantity | Sales and returns | Quantity as text | 0.20% | `two`, `5 pcs` → `2`, `5`; `-2 pcs` → `-2` | `TypeConversionError`: **the whole batch fails** | Gate 4 → Volume 5 (FR-12) |
| `QTY_FRACTIONAL` | Quantity | Sales and returns | Magnitude plus 0.5, sign kept | 0.05% | `2.5` → `2`; `-1.5` → `-1` | `TypeConversionError`: **the whole batch fails** | Gate 4 → Volume 5 |
| `PRICE_UNPARSEABLE` | Price | Sales and returns | Formatted price text | 0.35% | `Rs. 1,250`, `1,250`, `1.250,00` → `1250`; `Rs. 750` → `750` | `TypeConversionError`: **the whole batch fails** | Gate 4 → Volume 5 (FR-12) |
| `INVOICE_BLANK` | Invoice | Sales and returns | One to three spaces | 0.35% | `"   "` → `PK-104233` | Date SAFE when the date is valid; `is_cancellation` = NA | Volume 5 (`INVOICE_NUMBER_REQUIRED`, D3) |
| `PRICE_NEGATIVE` | Price | Sales and returns | Sign flipped | 0.35% | `-1250` → `1250` | Accepted unchanged; no finding | Volume 5 rules |
| `PRICE_OUTLIER` | Price | Sales and returns | Price × 10 (the thesis's 40-versus-4 case) | 0.50% | `12500` → `1250` | Accepted unchanged; no finding | Volume 7 (z-score, Isolation Forest) |
| `SIGN_CONFLICT_SALE` | Quantity | Sales only | Quantity negated | 0.20% | `-2` → `2` | Accepted; `is_cancellation` follows the invoice prefix (false) | Volume 5 (`SIGN_CONFLICT_UNEXPLAINED`, FR-14) |
| `SIGN_CONFLICT_RETURN` | Quantity | Returns only | Quantity negated | 0.20% | `1` → `-1` | Accepted; `is_cancellation` follows the invoice prefix (true) | Volume 5 (FR-14) |
| `DUPLICATE_ROW` | Whole row | Sales and returns (the original) | Exact copy of the original, inserted directly after it | 0.60% | copy of file row *n − 1* | Both rows staged and interpreted as separate positions (legitimate duplicates are preserved in Volume 4) | Volume 5 or 6 |
| `DATE_INVALID` | InvoiceDate | Sales and returns | Impossible day: the clean month's impossible day if it has one (30 February, 31 April, June, September or November), otherwise 30 February of the same year; time kept | 0.10% | `2025-02-30 14:05:00` | Row UNRESOLVED, `INVALID_CALENDAR_DATE` | Already reported by the ETL |
| `DATE_ORDER_CONFLICT` | InvoiceDate | Lines whose clean day is 13–31 | US-style `MM/DD/YYYY HH:MM`, invalid as DMY | 0.10% | `04/13/2025 14:05` → `2025-04-13 14:05:00` | Row UNRESOLVED, `DATE_ORDER_CONFLICT` | Already reported |
| `DATE_ONLY` | InvoiceDate | Sales and returns | Time removed: `YYYY-MM-DD` | 0.10% | `2025-03-02` → `2025-03-02 14:05:00` | Row UNRESOLVED, `DATE_ONLY` (midnight is not assumed) | Already reported |
| `DATE_UNSUPPORTED` | InvoiceDate | Sales and returns | Text month: `D Mon YYYY HH:MM`, with month names from a fixed English table (`Jan` … `Dec`), never from the machine's locale | 0.10% | `2 Mar 2025 14:05` → `2025-03-02 14:05:00` | Row UNRESOLVED, `UNSUPPORTED_DATE_FORMAT` | Already reported |

Each injected value is a fixed function of the clean value, given in §6.3; the examples above follow it.

**Estimated totals** at 57,000–58,000 clean product lines. The exact totals are the sums of the per-code targets (§6.2), which the summary file reports.

| Measure | Product-line denominator | Whole-file denominator (about 74,000 rows) |
| --- | --- | --- |
| All injected faults | **3.20%**, about 1,826–1,856 rows | about 2.4–2.6% |
| Type faults (first three codes) | **0.60%**, about 343–348 rows | about 0.46% |

D18 asks for "3–5% injected faults" without naming the denominator. On product lines the catalogue meets it; across the whole file it does not. **Decision O7** asks the owner to choose; §6.2 defines the targets for both choices. The summary file always reports both ratios.

**Recorded conditions (not faults):**

| Code | Field | Eligible lines | What | Rate | Isolated behaviour |
| --- | --- | --- | --- | --- | --- |
| `URDU_DIGITS` | Quantity | Sales and returns | Digits written in Urdu (Extended Arabic-Indic) numerals, value unchanged. A return keeps its ASCII minus sign. | 0.05% | **Parsed correctly**: `۱۲` → 12, `-۱` → −1. The approved plan listed Urdu digits as unparseable. A direct check of `TypeConverter` showed that Python's `Decimal` accepts Unicode digits, so Gate 4 does not need to handle them. |
| `DATE_SLASH_DMY` | InvoiceDate | Lines whose clean day is 1–12 and differs from the month | A valid slash date `DD/MM/YYYY HH:MM` that would mean another date under MDY | 0.05% | **Row SAFE**, read correctly under the `DMY` profile: `02/03/2025 14:05` → 2 March 2025. This covers D18's "ambiguous dates": the profile, not the row, resolves the ambiguity. |
| Guest checkout | Customer ID | Sale invoices (§5.2) | Empty `Customer ID` | 3% of sale invoices | Read as missing; legitimate under D6. Counted in the summary, not listed in the manifest. |

### 6.1 Predicted result per batch in the current pipeline

Type faults are spread across the whole file. **In proportion**, a full 50,000-row batch would hold about 230 of them. That is an estimate, not a guarantee, because rows are sampled at random. Even so, a batch with none is possible in principle.

For each layout (CSV, and XLSX if produced) at batch size 50,000, the summary file records the actual type-fault count per batch. Let *k* be the first batch that contains a type fault. The current pipeline is then **predicted** to:
1. complete batches 0 to *k* − 1 normally;
2. stage batch *k* raw, then fail its transformation attempt with `TYPE_CONVERSION_ERROR`, with no row outcomes persisted;
3. stop the ingestion, so batches after *k* are never read and the ingestion cannot reach COMPLETE.

If no batch contains a type fault, every batch is predicted to complete. Batch boundaries differ between layouts (§7), so *k* is recorded separately for each. These are predictions until an ingestion run confirms them.

### 6.2 Effective targets

Rates are stored as integers in basis points (hundredths of a percent): 0.20% is `20`, 0.05% is `5`. All target arithmetic is integer arithmetic, rounding halves up, so every run computes the same counts. *P* is the number of clean product lines.

| Situation | Target for a sampled code *c* with rate `bp_c` |
| --- | --- |
| **Product-line mode** (O7, recommended) | `t_c = (bp_c × P + 5,000) // 10,000` |
| **Whole-file mode** (O7 alternative) | Faults are scaled by *s*, the smallest value in 1.00, 1.01, 1.02, … for which the scaled targets meet the 3% minimum. In integer form, with `s100 = 100 × s`: `t_c = (bp_c × P × s100 + 500,000) // 1,000,000`. The ratio test is `100 × (sum of fault targets) ≥ 3 × (clean rows + t_DUPLICATE_ROW)`. The recorded conditions are not faults and keep their product-line targets. |
| **No-type-fault variant** (O4) | Built from the full variant, not generated separately. The allocation is identical; afterwards the three type-fault fields are restored to their clean values and their manifest events removed. Effective targets: 0 for `QTY_UNPARSEABLE`, `QTY_FRACTIONAL` and `PRICE_UNPARSEABLE`; every other code, every row position and every `reference_row` unchanged. In whole-file mode, this variant's ratio is reported, not required. |

The summary records the mode, the variant, *P*, *s* (whole-file mode only) and every code's target.

### 6.3 Defining relationships

Each injected value is a fixed function of the clean value. Where a code lists several forms, the seeded generator picks one. Notation:
- *q* is the clean signed integer quantity;
- *p* is the clean integer price;
- the clean date has parts `YYYY`, `MM`, `DD`, `HH`, `MI`, all zero-padded, and *d* is the day number without padding.

Every value is formatted explicitly with integer formatting, never with locale-dependent date or number formatting.

| Code | Required field | Clean precondition | Injected value |
| --- | --- | --- | --- |
| `QTY_UNPARSEABLE` | Quantity | — | Sale (*q* > 0): the English word for *q* (`one` … `twenty`) or `"{q} pcs"`. Return (*q* < 0): `"-{abs(q)} pcs"` |
| `QTY_FRACTIONAL` | Quantity | — | `"{q}.5"`, so the magnitude grows by 0.5 and the sign is kept: `2` → `2.5`, `-1` → `-1.5` |
| `PRICE_UNPARSEABLE` | Price | — | *p* ≥ 1,000: `"Rs. {p:,}"`, `"{p:,}"` or the European form, which swaps the separators and adds `,00`: `1.250,00`. *p* < 1,000: `"Rs. {p}"` |
| `INVOICE_BLANK` | Invoice | — | One, two or three spaces |
| `PRICE_NEGATIVE` | Price | — | `str(-p)` |
| `PRICE_OUTLIER` | Price | — | `str(10 × p)` |
| `SIGN_CONFLICT_SALE` | Quantity | *q* > 0, sale invoice | `str(-q)` |
| `SIGN_CONFLICT_RETURN` | Quantity | *q* < 0, return invoice | `str(-q)` |
| `DUPLICATE_ROW` | `*` | Original has no event | No value: the copy equals the original in all eight cells |
| `DATE_INVALID` | InvoiceDate | — | `"YYYY-MM-DD HH:MI:00"`, with the month and day replaced: month 2 → `02-30`; months 4, 6, 9, 11 → that month with day `31`; any other month → `02-30` |
| `DATE_ORDER_CONFLICT` | InvoiceDate | 13 ≤ day | `"MM/DD/YYYY HH:MI"` |
| `DATE_ONLY` | InvoiceDate | — | `"YYYY-MM-DD"` |
| `DATE_UNSUPPORTED` | InvoiceDate | — | `"{d} {Mon} YYYY HH:MI"`, with `Mon` from the fixed table `Jan` … `Dec` |
| `URDU_DIGITS` | Quantity | — | `str(q)` with each digit 0–9 replaced by U+06F0–U+06F9; the minus sign stays ASCII |
| `DATE_SLASH_DMY` | InvoiceDate | day ≤ 12 and day ≠ month | `"DD/MM/YYYY HH:MI"` |

Until Gate 4 is accepted, the full dataset can therefore be profiled (Gate 2) but not ingested to COMPLETE. The no-type-fault variant (decision O4) holds every other fault and condition. Its date-fault rows are expected to be UNRESOLVED rows, not batch failures, so that variant is predicted to reach COMPLETE. The owner's run will confirm this.

## 7. Ground-truth manifest

One line per fault, per recorded condition (except guest checkout) and per non-product line. All row numbers are in file-row coordinates (§3).

| Column | Meaning |
| --- | --- |
| `data_row` | 0-based data-row index in the CSV, excluding the header |
| `csv_line` | 1-based line number in the CSV file, including the header |
| `sheet` | XLSX sheet name, if the XLSX is produced |
| `sheet_row` | 1-based worksheet row, including the header row, if the XLSX is produced |
| `code` | A code from §6, or `NON_PRODUCT` |
| `field` | The affected canonical column, or `*` for `DUPLICATE_ROW` |
| `injected_value` | The value written to the file in `field` |
| `clean_value` | The clean row's value in `field`, before injection |
| `reference_row` | For `DUPLICATE_ROW` only: the `data_row` of the original, always `data_row − 1`. Empty otherwise. |
| `isolated_behaviour` | As in §6, for a batch with no other type fault |

How the columns are filled for each kind of line:

| Kind | `field` | `injected_value` | `clean_value` |
| --- | --- | --- | --- |
| Field fault or condition | The affected column | The written value | The clean value |
| `DUPLICATE_ROW` | `*` | Empty | Empty |
| `NON_PRODUCT` | `StockCode` | The written code (`DELIVERY` or `COD-FEE`) | The same code: nothing was changed |

**Batch and position are layout-specific:**
- **CSV:** batch = `data_row // batch_size`, position = `data_row % batch_size`. This holds only for the CSV.
- **XLSX:** the Excel adapter flushes a partial batch at each sheet boundary (`apps/etl/sources/excel_source.py`). Let *i* = `sheet_row − 2`. Then batch = the sum of `ceil(rows_s / batch_size)` over each earlier sheet *s* + `i // batch_size`, and position = `i % batch_size`. Here `rows_s` is sheet *s*'s final data-row count, **including duplicate copies**. The summary records each sheet's final data-row count.

The persisted outcome of a manifest line depends on its batch (§6.1), so it is reported per batch in the summary, not per row in the manifest.

The manifest contains no personal data, because none exists.

## 8. Determinism and acceptance checks

**Determinism.**
- **Seed:** `20261130`, recorded in the summary file. The owner may choose another (decision O3).
- **Randomness:** a single `random.Random(seed)` instance from Python's standard library, consumed in a fixed order. No NumPy randomness, no set or dict ordering that depends on hashing, no wall-clock input, and no locale-dependent formatting: month names come from a fixed English table, and numbers are formatted explicitly.
- **Supported runtime:** Python 3.12, as in CI and the owner's environment. The standard library does not promise identical random sequences across Python versions.
- **Encoding:** the CSV and manifest are written with Python's `csv` module, UTF-8 without a byte-order mark, `\n` line endings and minimal quoting, in the row order of §3.
- **Byte identity:** two runs with the **same seed, generator version, generator options and Python minor version** give byte-identical CSV and manifest files (equal SHA-256 digests). The summary records all four.
- **The XLSX is not byte-compared**, because the workbook format stores creation times. Its cell values are compared with the CSV, sheet by sheet. The only normalization is the guest blank: an empty CSV field equals an empty XLSX cell (`None`). Every other value, including invoice spaces, must match exactly.

**Generator tests** (repository, database-free, small row count):
1. **Reproducibility:** the same seed and options give the same CSV and manifest digests; a different seed gives a different file.
2. **Headers:** exactly `CANONICAL_COLUMNS`, in order.
3. **Clean-row invariants, checked on the clean rows before injection:**
   - each return line has `return_quantity < 0` and `0 < abs(return_quantity) <= sale_quantity`, with the sale's `StockCode`, `Price` and `Customer ID`;
   - return dates are 3–21 days after the sale (2–10 for refused COD orders) and inside the period;
   - at most one return invoice per sale;
   - refused orders are COD orders returned in full;
   - non-product lines follow §5.4.
4. **Eligibility and counts:**
   - every manifest event's clean row satisfies that code's eligibility rule;
   - each sampled code's count equals its effective target. The test recomputes the target independently from *P*, the mode and the variant (§6.2); it does not read the targets from the summary;
   - guest checkout and `NON_PRODUCT` lines are not counted as sampled codes;
   - no clean row carries two events;
   - no duplicate original carries an event.
5. **Field mutations against the manifest** (field faults and conditions only):
   - the manifest `field` is the code's required field (§6.3);
   - the injected value is at its file row and field, and differs from the clean value;
   - the clean value equals the aligned clean row's value in that field;
   - the injected value satisfies the code's **defining relationship** with the clean value (§6.3). It is recomputed independently, so a mislabelled or wrongly sized mutation fails. For example, `1250 → 1251` labelled `PRICE_OUTLIER` fails, because the relationship requires `12500`;
   - the row's other seven fields are unchanged.
6. **Duplicate copies**, a separate assertion:
   - each copy has exactly one `DUPLICATE_ROW` line and no field mutation;
   - its `reference_row` is the immediately preceding file row;
   - all eight cells equal that original's;
   - removing all copies leaves file rows aligned one-to-one with the clean rows, and every row with no manifest event equals its clean row.
7. **Non-product lines:** every final `DELIVERY` or `COD-FEE` line has exactly one `NON_PRODUCT` manifest line, and every `NON_PRODUCT` line points to such a row. Its `injected_value` and `clean_value` both equal the row's `StockCode`, its `reference_row` is empty, and all eight cells equal the aligned clean row.
8. **Null-token safety:** reading the CSV back with `CsvSource`'s `read_csv` settings, the only missing cells are guest `Customer ID` fields, and every `INVOICE_BLANK` value survives as the same spaces. The same holds when reading the XLSX back with openpyxl, if it is produced.
9. **Behaviour characterization through the live transform:**
   - every type-fault value raises `TypeConversionError` in its field;
   - every other injected value and every `URDU_DIGITS` value converts;
   - every date fault gives its stated issue code, and every `DATE_SLASH_DMY` row is SAFE with its clean date, in a batch with no type fault.
10. **No personal-data patterns:** no value looks like a real phone number, CNIC or e-mail address.
11. **Rare codes and edge cases.** At 200 clean product lines, eight codes have a target of zero, so a small end-to-end run cannot exercise them. Alongside the small end-to-end fixture, controlled cases cover:
    - every code in §6.3, each injected into a hand-built clean row and checked against its defining relationship and its behaviour in tests 5 and 9;
    - a code with fewer eligible rows than its target, which must stop the generator with an error;
    - both O7 modes and the O4 variant, checked against independently recomputed targets (test 4).

**Full-size acceptance ranges**, checked by the profiler (Gate 2, owner-run):
- 65,000–85,000 file rows;
- each fault and condition count equal to its effective target (§6.2);
- return lines 5–8% of product sale lines, and guest invoices 2–4% of sale invoices, both counted on clean rows (duplicate copies excluded);
- the profiler's count of unparseable quantities and prices equals the manifest's type-fault count;
- the summary reports both fault denominators and the predicted per-batch outcomes for each layout.

## 9. Out of scope

- **No city column.** The template has eight columns. A city or province column would be an extra column that the `AliasMapper` drops, and would need a template change. Cities exist only inside the generator (§2).
- **No header mapping.** A different column layout remains a future enhancement (D10).
  *Note added 2026-12-25:* the ETL can now read other layouts through a confirmed column mapping (import mapping step S1.1, [contract](import-mapping-contract.md)). This dataset still uses the canonical template. D10, the generated files and their answer keys are unchanged.
- **No real data, people or businesses.** No names, phone numbers, CNICs, addresses or e-mail addresses. The shop name is the project's own (§2).
- **No generated files in the repository.** Only a small fixture sample may be committed, if the owner approves it (decision O5).
- **No change to ETL code.** This dataset is an input. Gate 4 is the separate, already-required change for unparseable values.

## 10. Decisions for the owner

The owner approved Draft 4 on 2026-12-02. That approval adopts every recommendation below as the decision. Any of them can still be changed before data is generated.

| ID | Question | Recommendation (adopted 2026-12-02) |
| --- | --- | --- |
| **O1** | Accept the size, model parameters and rates in §5–§6, including the PKR 10,000 delivery and COD-fee thresholds? | Accept |
| **O2** | Also produce the two-sheet XLSX? | Yes: it shows the same multi-sheet path as UCI |
| **O3** | Seed | `20261130` |
| **O4** | Also generate the no-type-fault variant for demonstrations before Gate 4 is accepted? | Yes, as a separate file with its own manifest and summary |
| **O5** | Commit a small fixture sample (about 200 rows plus its manifest) for tests? | Yes, in `apps/etl/tests/fixtures/` |
| **O6** | Output folder | `D:\DataXAi-Data\presentation\`, outside the repository |
| **O7** | D18's "3–5% injected faults": measured over **product lines** (3.20% as written), or over **the whole file** (fault targets scaled from the actual row counts until the final ratio is at least 3.0%, §6.2)? | Product lines: non-product lines are ground truth and never carry faults, so they should not dilute the rate |
| **O8** | Shop name | "DataXAi Demo Store", or another name that is plainly fictional and not a real Pakistani retailer |
| **D5-b** | Exclude `DELIVERY` and `COD-FEE` from CLV spend as well as from product forecasting? | Yes (from the plan) |

## 11. Review history

**Approval.** The owner approved Draft 4 on 2026-12-02, including every §10 recommendation. Codex reviewed Drafts 1–3; Draft 4 was not re-reviewed by Codex.

### Draft 4: third Codex review

The third review confirmed that both Round 2 blockers and self-review items S1–S3 are resolved.

| Finding | Change |
| --- | --- |
| Blocking 1: test 4's single target formula could not hold for the O4 variant, the O7 whole-file mode or guest checkout | New §6.2 defines effective targets per mode and variant, in integer arithmetic. The O4 variant is derived from the full allocation by restoring the type-fault fields, so positions and duplicate references stay in place. Guest checkout and `NON_PRODUCT` are excluded from sampling. Test 4 recomputes targets independently. |
| Blocking 2: test 5 could accept a mutation that does not match its code | New §6.3 gives each code's required field, clean precondition and defining relationship. Test 5 asserts the field and recomputes the relationship. |
| The totals were rounded aggregates | Labelled as estimates; exact totals are the sums of per-code targets with half-up integer rounding (1,826–1,856 faults, 343–348 type faults at 57,000–58,000 lines). |
| `NON_PRODUCT` had no direct test | New test 7. |
| Small runs round rare codes to zero | New test 11: a controlled case per code, an insufficient-eligibility case, and both modes and the O4 variant. |

### Draft 3: second Codex review and self-review

| Finding | Source | Change |
| --- | --- | --- |
| §6.1 assumed the failure is always in batch 0 | Codex blocking 1 | §6.1 defines *k* per layout. Batches before *k* complete; *k* is staged and fails with no row outcomes; later batches are not read. The outcomes are labelled predictions. The catalogue heading now reads "batch with no other type fault". |
| The duplicate copy could not pass the field-value test | Codex blocking 2 | The manifest gains `reference_row`, and `field`, `injected_value` and `clean_value` are defined for each kind of line. Duplicates have their own test (test 6); field mutations keep test 5. |
| The size model gave far fewer non-product lines than stated | Self-review S1 | Delivery and COD-fee thresholds raised to PKR 10,000. The price, popularity, line, quantity, payment and return parameters are now stated (§5) and re-simulated (§5.5). |
| The shop name was close to a real brand | Self-review S2 | Renamed "DataXAi Demo Store" (O8). Files and profile renamed `pk_presentation_v1` and `pk-presentation`. |
| Random fault counts could miss the ±30% range for rare codes | Self-review S3 | Counts are exact, allocated in table order from eligible rows, and checked for equality. |
| Smaller points | Codex non-blocking; self-review N1–N6 | Eligibility asserted on clean rows; Urdu digits keep a return's minus sign; return quantity written as `0 < abs(q) <= sale`; XLSX formula counts duplicate copies per sheet; guest blank is the only CSV/XLSX normalization and is an empty cell; byte identity includes generator version and options; fixed English month table; O7's whole-file option computed from actual rows; new `DATE_SLASH_DMY` condition for D18's ambiguous dates; return and guest shares counted on clean rows. |

### Draft 2: first Codex review

| Review finding | Change |
| --- | --- |
| Blocking 1: the manifest promised row outcomes that a failed batch never produces | §6 separates raw staging, isolated behaviour and persisted outcome. The manifest column is `isolated_behaviour`. |
| Blocking 2: an empty invoice is a pandas NA token | `INVOICE_BLANK` injects spaces only; the null-token test reads the file back with the `CsvSource` settings. Guest IDs are kept apart from faults. |
| Blocking 3: fault-rate denominator | The denominator is clean product lines before duplicates. Both rates are reported, and decision O7 settles D18. |
| Blocking 4: the return test could reject correct faults | Return invariants are checked on clean rows; each mutation is checked separately. Eligibility is stated per code. |
| Non-blocking | Size estimates, period-boundary returns, CSV-only batch formula, narrowed determinism claim, cities via delivery charge. |
