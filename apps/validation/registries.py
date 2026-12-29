"""Code-defined, append-only registries for validation runs (SRS §8.2, §8.5).

Each entry has a SHA-256 digest of its content. Once a version has been used,
it keeps its meaning forever: change nothing here, add a new version instead.
``test_registries`` pins every digest, so an edit to an existing entry fails
the tests.

The source profiles and non-product lists copy the owner-approved forms in
``docs/etl-source-profiles.md`` (§3.3, §3.4, §3.4.1, §4.2); a test compares
them with that document.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from types import MappingProxyType

from etl.row_keys import ROW_KEY_VERSION

from .codes import CheckCode, ClassificationCode, DatasetCheckCode, HoldCode


def canonical_json(value) -> str:
    """The one JSON text used for every digest in this app."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def sha256_hex(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("ascii")).hexdigest()


# --- Hand-off contract and duplicate keys -----------------------------------------------

CONTRACT_VERSIONS = frozenset({"etl-validation-handoff-v1"})
DEFAULT_CONTRACT_VERSION = "etl-validation-handoff-v1"

# The key version is read from the ETL module itself (C8), so a new key rule there
# gives a new input digest here without any edit.
PINNED_ROW_KEY_VERSION = ROW_KEY_VERSION


@dataclass(frozen=True, slots=True)
class EvidenceSchema:
    name: str
    keys: frozenset[str]


# Exact transformation version -> the evidence schema its results must carry
# (contract etl-validation-handoff-v1 §4). A version missing here is refused.
EVIDENCE_SCHEMAS = MappingProxyType(
    {
        "interpretation-v2": EvidenceSchema(
            "interpretation-outcome-v2",
            frozenset(
                {"schema", "timezone_status", "timezone_origin", "issue_code", "conversion_issues"}
            ),
        ),
        "pipeline-v1": EvidenceSchema(
            "date-outcome-v1",
            frozenset({"schema", "timezone_status", "timezone_origin", "issue_code"}),
        ),
    }
)


# --- Rules -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RulesEntry:
    version: str
    definitions: MappingProxyType

    @property
    def digest(self) -> str:
        return sha256_hex({"version": self.version, "definitions": _plain(self.definitions)})


def _plain(value):
    """MappingProxyType and tuples to plain JSON values, for hashing."""
    if isinstance(value, (dict, MappingProxyType)):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _frozen(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _frozen(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_frozen(item) for item in value)
    return value


# The rules-v1 catalogue (SRS §5, §6). The check logic is Gate 5.3; this records what
# each check means, so a different meaning is a new rules version.
_HISTORICAL_RULES = MappingProxyType(
    {
        "rules-v1": RulesEntry(
            "rules-v1",
            _frozen(
                {
                    "row_checks": [
                        {
                            "id": "R01",
                            "code": CheckCode.VALUE_UNREADABLE.value,
                            "inputs": ["conversion_issues"],
                            "hold": HoldCode.HELD_TYPE_UNRESOLVED.value,
                            "fault_type": "type_error",
                        },
                        {
                            "id": "R02",
                            "code": CheckCode.DATE_UNRESOLVED.value,
                            "inputs": ["date_evidence"],
                            "hold": HoldCode.HELD_DATE_UNRESOLVED.value,
                            "fault_type": "format_inconsistency",
                        },
                        {
                            "id": "R03",
                            "code": CheckCode.INVOICE_NUMBER_REQUIRED.value,
                            "inputs": ["raw:invoice_no"],
                            "hold": HoldCode.HELD_INVOICE_MISSING.value,
                            "fault_type": "missing_value",
                        },
                        {
                            "id": "R04",
                            "code": CheckCode.REQUIRED_VALUE_MISSING.value,
                            "inputs": ["raw:stock_code", "raw:quantity", "raw:unit_price"],
                            "hold": HoldCode.HELD_VALUE_MISSING.value,
                            "fault_type": "missing_value",
                        },
                        {
                            "id": "R05",
                            "code": CheckCode.UNIT_PRICE_NEGATIVE.value,
                            "inputs": ["typed:unit_price"],
                            "hold": HoldCode.HELD_PRICE_NEGATIVE.value,
                            "fault_type": "range_violation",
                        },
                        {
                            "id": "R06",
                            "code": CheckCode.SIGN_CONFLICT_UNEXPLAINED.value,
                            "inputs": ["typed:quantity", "typed:invoice_no", "is_cancellation"],
                            "hold": None,
                            "fault_type": "range_violation",
                        },
                    ],
                    "classifications": [
                        {
                            "id": "X01",
                            "code": ClassificationCode.EXCLUDED_NON_PRODUCT.value,
                            "inputs": ["raw:stock_code", "non_product_list"],
                            "match": "trimmed stock code equals a listed code, case-sensitive",
                        },
                        {
                            "id": "X02",
                            "code": ClassificationCode.EXCLUDED_UNIDENTIFIED_CUSTOMER.value,
                            "inputs": ["raw:external_customer_id"],
                            "match": "raw customer ID is null, empty or only whitespace",
                        },
                    ],
                    "holds_without_fault": [
                        {
                            "id": "H01",
                            "code": HoldCode.HELD_TIMEZONE_UNKNOWN.value,
                            "condition": "timezone_status = TIMEZONE_UNKNOWN",
                        }
                    ],
                    "possible_duplicates": {
                        "id": "R07",
                        "code": CheckCode.POSSIBLE_DUPLICATE.value,
                        "key": "row-key-v1",
                    },
                    "dataset_checks": [
                        DatasetCheckCode.RECONCILIATION.value,
                        DatasetCheckCode.BLANK_CUSTOMER_SHARE.value,
                        DatasetCheckCode.FAULT_RATE.value,
                    ],
                    "uses": {
                        "publication": [],
                        "product_demand": [ClassificationCode.EXCLUDED_NON_PRODUCT.value],
                        "customer_value": [
                            ClassificationCode.EXCLUDED_NON_PRODUCT.value,
                            ClassificationCode.EXCLUDED_UNIDENTIFIED_CUSTOMER.value,
                        ],
                    },
                }
            ),
        )
    }
)


def _c1_rules() -> RulesEntry:
    """C1 changes only the input to the existing trimmed, case-sensitive comparison."""
    definitions = _plain(_HISTORICAL_RULES["rules-v1"].definitions)
    x01 = next(item for item in definitions["classifications"] if item["id"] == "X01")
    x01["inputs"] = ["typed:stock_code", "non_product_list"]
    return RulesEntry("rules-v1.1", _frozen(definitions))


# --- Return conventions (import mapping S1.5) ---------------------------------------

# The four conventions a Seller can declare when confirming a column mapping
# (submissions.MappingVersion.ReturnConvention). Template files have no mapping and
# keep the UCI convention, an order number starting with "C".
RETURN_CONVENTIONS = ("INVOICE_PREFIX_C", "NEGATIVE_QUANTITY", "NO_RETURNS", "STATUS_COLUMN")
TEMPLATE_RETURN_CONVENTION = "INVOICE_PREFIX_C"
# Profiles whose files are read through a confirmed mapping, so a convention is declared.
MAPPED_PROFILES = frozenset({"pk-retail"})


def _s15_rules() -> RulesEntry:
    """S1.5 changes only R06: which rows count as returns follows the declared convention."""
    definitions = _plain(_c1_rules().definitions)
    r06 = next(item for item in definitions["row_checks"] if item["id"] == "R06")
    r06["inputs"] = [
        "typed:quantity",
        "typed:invoice_no",
        "is_cancellation",
        "raw:order_status",
        "return_convention",
    ]
    r06["return_marker"] = {
        "INVOICE_PREFIX_C": "is_cancellation",
        "NEGATIVE_QUANTITY": "a negative quantity is a return; never flagged",
        "NO_RETURNS": "none; a negative quantity is flagged NO_RETURNS_DECLARED",
        "STATUS_COLUMN": "trimmed order status equals a listed word, ignoring case",
    }
    # return-status-v1, owner decision D1 (2026-12-26). Stored case-folded.
    r06["return_status_words"] = [
        "canceled",
        "cancelled",
        "refund",
        "refunded",
        "return",
        "returned",
    ]
    return RulesEntry("rules-v1.2", _frozen(definitions))


# rules-v1.1 is retired by S1.5 (owner decision D3): its results stay readable and
# are reported as outdated, so a mapped import can be validated again.
_RETIRED_RULES = MappingProxyType({**_HISTORICAL_RULES, "rules-v1.1": _c1_rules()})
DEFAULT_RULES_VERSION = "rules-v1.2"
RULES = MappingProxyType({**_RETIRED_RULES, DEFAULT_RULES_VERSION: _s15_rules()})
ACTIVE_RULES = frozenset(RULES).difference(_RETIRED_RULES)


# --- Dataset thresholds (D8) -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ThresholdsEntry:
    version: str
    blank_customer_share_max: str  # decimal text, so the digest never depends on floats
    fault_rate_per_check_max: str

    @property
    def digest(self) -> str:
        return sha256_hex(
            {
                "version": self.version,
                "blank_customer_share_max": self.blank_customer_share_max,
                "fault_rate_per_check_max": self.fault_rate_per_check_max,
            }
        )


THRESHOLDS = MappingProxyType({"thresholds-v1": ThresholdsEntry("thresholds-v1", "0.25", "0.05")})
DEFAULT_THRESHOLDS_VERSION = "thresholds-v1"


# --- Non-product lists (§8.5 rule 1: each belongs to exactly one profile) ---------------


@dataclass(frozen=True, slots=True)
class NonProductList:
    profile: str
    version: int
    codes: frozenset[str]

    @property
    def digest(self) -> str:
        return sha256_hex(
            {"profile": self.profile, "version": self.version, "codes": sorted(self.codes)}
        )


_UCI_V1_CODES = frozenset(
    {
        "POST",
        "DOT",
        "C2",
        "23444",
        "23574",
        "M",
        "m",
        "D",
        "S",
        "BANK CHARGES",
        "AMAZONFEE",
        "CRUK",
        "ADJUST",
        "ADJUST2",
        "23595",
        "B",
        "TEST001",
        "TEST002",
        "gift_0001_10",
        "gift_0001_20",
        "gift_0001_30",
        "gift_0001_40",
        "gift_0001_50",
    }
)
_UCI_V2_ADDED = frozenset({"gift_0001_70", "gift_0001_80", "22016", "gift_0001_60", "gift_0001_90"})

NON_PRODUCT_LISTS = MappingProxyType(
    {
        ("uci-online-retail-ii", 1): NonProductList("uci-online-retail-ii", 1, _UCI_V1_CODES),
        ("uci-online-retail-ii", 2): NonProductList(
            "uci-online-retail-ii", 2, _UCI_V1_CODES | _UCI_V2_ADDED
        ),
        ("pk-presentation", 1): NonProductList(
            "pk-presentation", 1, frozenset({"DELIVERY", "COD-FEE"})
        ),
        # Import mapping S1.2: shop files read through a confirmed column mapping.
        ("pk-retail", 1): NonProductList("pk-retail", 1, frozenset({"DELIVERY", "COD-FEE"})),
    }
)


# --- Source profiles (§8.5) ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SourceProfileEntry:
    name: str
    version: int
    date_order: str | None
    timezone: str | None
    provenance: str | None
    permitted_lists: tuple[int, ...]
    default_list: int

    @property
    def date_profile(self) -> dict:
        """The four fields a bound attempt's configuration must equal exactly."""
        return {
            "name": self.name,
            "date_order": self.date_order,
            "timezone": self.timezone,
            "provenance": self.provenance,
        }

    @property
    def digest(self) -> str:
        return sha256_hex(
            {
                "version": self.version,
                "date_profile": self.date_profile,
                "permitted_lists": list(self.permitted_lists),
                "default_list": self.default_list,
            }
        )


SOURCE_PROFILES = MappingProxyType(
    {
        ("uci-online-retail-ii", 2): SourceProfileEntry(
            name="uci-online-retail-ii",
            version=2,
            date_order=None,
            timezone="Europe/London",
            provenance=(
                "UCI Online Retail II (doi:10.24432/C5CG6D): UK-based retailer, prices in "
                "sterling; timezone not stated by the source. Owner-approved assumption "
                "(D2-UCI), supported by the 2026-12-02 daylight-saving profile."
            ),
            permitted_lists=(1, 2),
            default_list=2,
        ),
        ("pk-presentation", 1): SourceProfileEntry(
            name="pk-presentation",
            version=1,
            date_order="DMY",
            timezone="Asia/Karachi",
            provenance=(
                "Synthetic presentation data (docs/presentation-dataset-spec.md). Invoice times "
                "were generated as Pakistan Standard Time (UTC+05:00, no daylight saving). This "
                "is a stated design assumption, not an observation."
            ),
            permitted_lists=(1,),
            default_list=1,
        ),
        ("pk-retail", 1): SourceProfileEntry(
            name="pk-retail",
            version=1,
            date_order="DMY",
            timezone="Asia/Karachi",
            provenance=(
                "Pakistani retail shop files read through a confirmed column mapping "
                "(docs/import-mapping-contract.md). Times are Pakistan Standard Time (UTC+05:00, "
                "no daylight saving), slash dates are day/month/year and amounts are in PKR. The "
                "shop confirms these facts when it confirms its mapping."
            ),
            permitted_lists=(1,),
            default_list=1,
        ),
    }
)


@dataclass(frozen=True, slots=True)
class ListGrant:
    """Append an approved list to an existing profile without changing its digest."""

    profile: str
    profile_version: int
    list_version: int
    make_default: bool = False


@dataclass(frozen=True, slots=True)
class ListPolicy:
    permitted_lists: tuple[int, ...]
    default_list: int


# Existing permissions remain in the frozen v1/v2 profile definitions. For a
# later release append the list and its grant, never a second identical profile.
# The request pins the selected list and digest. Changes to the default affect
# new requests only, never the identity of an explicitly selected older list.
LIST_GRANTS: tuple[ListGrant, ...] = ()


def list_policy(profile: SourceProfileEntry) -> ListPolicy:
    permitted = profile.permitted_lists
    default = profile.default_list
    for grant in LIST_GRANTS:
        if (grant.profile, grant.profile_version) != (profile.name, profile.version):
            continue
        version = grant.list_version
        entry = NON_PRODUCT_LISTS.get((profile.name, version))
        if (
            version in permitted
            or entry is None
            or (entry.profile, entry.version) != (profile.name, version)
        ):
            raise ValueError("Invalid or repeated profile list grant.")
        permitted += (version,)
        if grant.make_default:
            default = version
    return ListPolicy(permitted, default)


def profiles_matching(date_profile) -> list[SourceProfileEntry]:
    """Registered profiles whose four fields equal the bound date profile exactly."""
    if type(date_profile) is not dict or set(date_profile) != {
        "name",
        "date_order",
        "timezone",
        "provenance",
    }:
        return []
    return [entry for entry in SOURCE_PROFILES.values() if entry.date_profile == date_profile]


def registry_digest(kind: str, key) -> str | None:
    """The current digest of one pinned registry entry, or None if it no longer exists."""
    registry = {
        "rules": RULES,
        "thresholds": THRESHOLDS,
        "source_profile": SOURCE_PROFILES,
        "non_product_list": NON_PRODUCT_LISTS,
    }[kind]
    entry = registry.get(key)
    return None if entry is None else entry.digest
