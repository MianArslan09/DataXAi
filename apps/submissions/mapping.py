"""Import mapping for submissions (docs/import-mapping-contract.md §10).

Suggestions, draft mappings and confirmation. The web process never opens an
uploaded file: the header and the preview come from worker jobs (jobs.py), and
this module works only on their stored results.

Rules from the owner's decisions:

- A person confirms every mapping. Suggestions only pre-fill the form, and
  "Amount", "Total", "Value" or "Cost" is never suggested as the unit price.
- Names, phone numbers and addresses are not imported by default. A phone number
  cannot be a customer ID.
- A confirmed mapping version is never changed. Confirming different columns or
  different facts creates a new version.
- Messages name Standard Format fields and positions, never column names or values.
"""

import re

from django.db import transaction
from django.db.models import Max

from etl.column_mapping import ColumnMapping, ColumnMappingError

from .exceptions import (
    CustomerIdLooksLikePhone,
    HeadingRowUnsupported,
    InspectionFailed,
    InspectionNotReady,
    InvalidConfirmation,
    InvalidMappingRequest,
    InvalidReturnConvention,
    InvalidSheetSelection,
    MappingDigestMismatch,
    MappingRefused,
    OrderIdPrefixC,
    PreviewNotReady,
    PreviewOutdated,
    PreviewUnreadable,
    ProcessingStarted,
    ProfileFactsMismatch,
    UnitPriceNotConfirmed,
)
from .models import Execution, MappingVersion, Submission, SubmissionJob
from .processing import MAPPED_PROFILES, PROFILES

# Known shop labels, compared after normalize(). Each suggests one field.
_KNOWN_LABELS = {
    "order_id": (
        "order id",
        "order no",
        "order number",
        "invoice",
        "invoice no",
        "invoice number",
        "bill no",
        "bill number",
        "receipt no",
    ),
    "order_datetime": (
        "date",
        "order date",
        "invoice date",
        "bill date",
        "sale date",
        "date time",
        "order datetime",
    ),
    "product_code": ("sku", "item code", "product code", "stock code", "article code", "barcode"),
    "product_name": ("item", "item name", "product", "product name", "description", "article"),
    "quantity": ("qty", "quantity", "pcs", "units sold"),
    "unit_price": ("rate", "unit price", "price", "price per unit", "sale price", "selling price"),
    "customer_id": ("customer id", "customer code", "client id", "customer no"),
    "unit": ("unit", "uom"),
    "order_status": ("status", "order status"),
    "discount": ("discount", "disc"),
    "city": ("city", "town"),
    "payment_method": ("payment", "payment method", "payment mode"),
}
SUGGESTIONS = {label: field for field, labels in _KNOWN_LABELS.items() for label in labels}
# Never suggested as the unit price: these usually hold line totals or costs.
NEVER_PRICE_WORDS = frozenset({"amount", "total", "value", "cost"})
# A column with one of these words never holds a customer ID.
PHONE_WORDS = frozenset({"phone", "mobile", "cell", "contact", "whatsapp", "tel"})
# Pakistani mobile numbers: 03XX-XXXXXXX, with or without +92 / 0092 / 92.
_PHONE_DIGITS = re.compile(r"\A(?:\+92|0092|92|0)3\d{9}\Z")

PREVIEW_DRAFT_KEYS = frozenset({"columns", "not_supplied", "product_code_from_name", "sheet_names"})
CONFIRMATION_KEYS = frozenset(
    {
        "preview_id",
        "mapping_digest",
        "heading_row",
        "unit_price_is_selling_price",
        "return_convention",
        "currency",
        "timezone",
        "date_order",
    }
)


def normalize(label):
    """Lower case, punctuation as spaces, single spaces."""
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(label).lower()).split())


def _words(label):
    return set(normalize(label).split())


def looks_like_phone_label(label):
    return bool(_words(label) & PHONE_WORDS)


def looks_like_phone_value(value):
    if value is None:
        return False
    digits = re.sub(r"[\s\-().]", "", str(value))
    return bool(_PHONE_DIGITS.match(digits))


def suggest(columns):
    """{field: 1-based position} for fields that exactly one column suggests."""
    found = {}
    for position, name in enumerate(columns or (), start=1):
        if type(name) is not str:
            continue
        field = SUGGESTIONS.get(normalize(name))
        if field is None:
            continue
        if field == "unit_price" and _words(name) & NEVER_PRICE_WORDS:
            continue
        if field == "customer_id" and looks_like_phone_label(name):
            continue
        found.setdefault(field, []).append(position)
    return {field: positions[0] for field, positions in found.items() if len(positions) == 1}


# --- Inspection results -------------------------------------------------------------


def inspection_of(submission):
    """The submission's inspection job, or None."""
    return submission.jobs.filter(kind=SubmissionJob.Kind.INSPECTION).first()


def inspected_header(submission, sheet_names):
    """The one header shared by the selected sheets (or the CSV header).

    Returns (header tuple, sheet_names tuple or None). Refuses when the inspection
    is not finished, a sheet is unknown or unusable, or the selected sheets differ.
    """
    inspection = inspection_of(submission)
    if inspection is None or inspection.state in (
        SubmissionJob.State.QUEUED,
        SubmissionJob.State.RUNNING,
    ):
        raise InspectionNotReady()
    if inspection.state != SubmissionJob.State.SUCCEEDED:
        raise InspectionFailed()
    sheets = inspection.result["sheets"]
    if submission.source_kind == Submission.SourceKind.CSV:
        if sheet_names is not None:
            raise InvalidSheetSelection()
        chosen = sheets
    else:
        by_name = {sheet["name"]: sheet for sheet in sheets}
        if sheet_names is None:
            chosen = sheets
        else:
            if (
                not sheet_names
                or len(set(sheet_names)) != len(sheet_names)
                or any(name not in by_name for name in sheet_names)
            ):
                raise InvalidSheetSelection()
            chosen = [by_name[name] for name in sheet_names]
    headers = {tuple(sheet["columns"] or ()) for sheet in chosen}
    if len(headers) != 1 or not all(sheet["usable"] for sheet in chosen):
        raise InvalidSheetSelection()
    return headers.pop(), (tuple(sheet_names) if sheet_names is not None else None)


# --- Draft mappings ---------------------------------------------------------------------


def _parse_draft(data):
    if not isinstance(data, dict) or set(data) - PREVIEW_DRAFT_KEYS or "columns" not in data:
        raise InvalidMappingRequest()
    columns = data["columns"]
    not_supplied = data.get("not_supplied", [])
    from_name = data.get("product_code_from_name", False)
    sheet_names = data.get("sheet_names")
    if (
        not isinstance(columns, list)
        or any(
            not isinstance(item, dict)
            or set(item) != {"column", "field"}
            or type(item["column"]) is not str
            or type(item["field"]) is not str
            for item in columns
        )
        or not isinstance(not_supplied, list)
        or any(type(field) is not str for field in not_supplied)
        or type(from_name) is not bool
        or (
            sheet_names is not None
            and (
                not isinstance(sheet_names, list)
                or any(type(name) is not str for name in sheet_names)
            )
        )
    ):
        raise InvalidMappingRequest()
    pairs = [(item["column"], item["field"]) for item in columns]
    return pairs, not_supplied, from_name, sheet_names


def draft_mapping(submission, data):
    """Build the draft mapping a preview request describes. Returns (mapping, sheets)."""
    pairs, not_supplied, from_name, sheet_names = _parse_draft(data)
    header, sheets = inspected_header(submission, sheet_names)
    try:
        mapping = ColumnMapping.create(
            header=header,
            pairs=pairs,
            not_supplied=not_supplied,
            product_code_from_name=from_name,
        )
    except ColumnMappingError as exc:
        raise MappingRefused(exc.reason, str(exc)) from None
    customer = dict(mapping.fields).get("customer_id")
    if customer is not None and looks_like_phone_label(customer):
        raise CustomerIdLooksLikePhone()
    return mapping, sheets


def phone_like_customer_ids(rows):
    """True when any preview row's customer_id value looks like a phone number."""
    return any(looks_like_phone_value(row["values"].get("customer_id")) for row in rows)


def without_customer_ids(rows):
    """Preview rows without their customer_id value: it is never stored in a preview
    or sent to the browser. The mapping still shows which column holds it."""
    return [
        {**row, "values": {k: v for k, v in row["values"].items() if k != "customer_id"}}
        for row in rows
    ]


def remove_preview_rows(submission_id):
    """Drop the sample rows of a submission's finished previews (owner decision: kept
    only until processing starts). Counts, flags and the mapping digest stay."""
    finished = SubmissionJob.objects.filter(
        submission_id=submission_id,
        kind=SubmissionJob.Kind.PREVIEW,
        state=SubmissionJob.State.SUCCEEDED,
    )
    removed = 0
    for job in finished:
        if job.result.get("rows_removed"):
            continue
        removed += SubmissionJob.objects.filter(pk=job.pk, state=job.state).update(
            result={**job.result, "rows": [], "rows_removed": True}
        )
    return removed


# --- Confirmation -----------------------------------------------------------------------


def latest_preview(submission):
    return (
        submission.jobs.filter(kind=SubmissionJob.Kind.PREVIEW)
        .order_by("-requested_at", "-id")
        .first()
    )


def _parse_confirmation(data):
    if not isinstance(data, dict) or set(data) != CONFIRMATION_KEYS:
        raise InvalidConfirmation()
    text = ("preview_id", "mapping_digest", "return_convention", "currency", "timezone")
    if (
        any(type(data[key]) is not str for key in text + ("date_order",))
        or type(data["heading_row"]) is not int
        or type(data["unit_price_is_selling_price"]) is not bool
    ):
        raise InvalidConfirmation()
    return data


def confirm_mapping(submission_id, user, data):
    """Confirm the latest preview's mapping for a submission.

    Returns the MappingVersion: an existing version of the source with the same
    mapping and the same confirmed facts, or a new version numbered after the last.
    """
    data = _parse_confirmation(data)
    with transaction.atomic():
        # Lock only the submission row: PostgreSQL cannot lock the nullable side of a join.
        submission = (
            Submission.objects.select_for_update(of=("self",))
            .select_related("import_source")
            .get(pk=submission_id)
        )
        if Execution.objects.filter(submission=submission).exists():
            raise ProcessingStarted()
        preview = latest_preview(submission)
        if preview is None or str(preview.pk) != data["preview_id"]:
            raise PreviewOutdated()
        if preview.state != SubmissionJob.State.SUCCEEDED:
            raise PreviewNotReady()
        if preview.mapping_digest != data["mapping_digest"]:
            raise MappingDigestMismatch()
        if preview.result.get("interpretation_failed"):
            raise PreviewUnreadable()
        if preview.result.get("customer_id_phone_like"):
            raise CustomerIdLooksLikePhone()
        if data["heading_row"] != 1:
            raise HeadingRowUnsupported()
        if data["unit_price_is_selling_price"] is not True:
            raise UnitPriceNotConfirmed()
        mapping = ColumnMapping.from_content(preview.request["mapping"], version=1)
        convention = data["return_convention"]
        if convention not in MappingVersion.ReturnConvention.values or (
            convention == MappingVersion.ReturnConvention.STATUS_COLUMN
            and "order_status" not in dict(mapping.fields)
        ):
            raise InvalidReturnConvention()
        if convention != MappingVersion.ReturnConvention.INVOICE_PREFIX_C and preview.result.get(
            "order_id_prefix_c_rows"
        ):
            raise OrderIdPrefixC()
        source = submission.import_source
        profile = PROFILES[source.profile]
        facts = MAPPED_PROFILES[source.profile]
        if (
            data["currency"] != facts.currency
            or data["timezone"] != profile.timezone
            or data["date_order"] != profile.date_order
        ):
            raise ProfileFactsMismatch()

        # Version numbers of one source are given out one at a time.
        type(source).objects.select_for_update().get(pk=source.pk)
        same = {
            "source": source,
            "digest": mapping.digest,
            "return_convention": convention,
            "currency": data["currency"],
            "timezone": data["timezone"],
            "date_order": data["date_order"],
        }
        version = MappingVersion.objects.filter(**same).order_by("version").first()
        if version is None:
            last = source.versions.aggregate(last=Max("version"))["last"] or 0
            version = MappingVersion.objects.create(
                **same,
                version=last + 1,
                content=mapping.content(),
                heading_row=1,
                unit_price_confirmed=True,
                preview=preview,
                confirmed_by=user,
            )
        sheets = preview.request.get("sheet_names")
        Submission.objects.filter(pk=submission.pk).update(
            mapping_version=version, selected_sheets=sheets
        )
    return version
