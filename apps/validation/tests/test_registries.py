"""Gate 5.2: the append-only registries (SRS §8.2, §8.5). Database-free.

The profile forms and non-product lists are compared with the owner-approved
register, docs/etl-source-profiles.md, so neither can drift from it silently.
Every digest is pinned: editing an existing entry fails here. Add a new version
instead, with owner approval, and pin its digest.
"""

import ast
import re
from pathlib import Path

import pytest

from validation import registries
from validation.codes import ClassificationCode

DOCS = Path(__file__).resolve().parents[3] / "docs"
REGISTER = (DOCS / "etl-source-profiles.md").read_text(encoding="utf-8")


def _section(start: str, end: str) -> str:
    begin = REGISTER.index(start)
    return REGISTER[begin : REGISTER.index(end, begin)]


def _profile_blocks():
    """Every SourceDateProfile(...) form in the register's Python code blocks."""
    forms = []
    for block in re.findall(r"```python\n(.*?)```", REGISTER, flags=re.S):
        call = ast.parse(block, mode="eval").body
        if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "SourceDateProfile":
            forms.append({kw.arg: ast.literal_eval(kw.value) for kw in call.keywords})
    return forms


def _table_codes(text: str, *, only_added: bool = False):
    codes = set()
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not line.startswith("|") or len(cells) < 2:
            continue
        match = re.fullmatch(r"`([^`]+)`", cells[0])
        if match is None:
            continue
        if only_added and not cells[-1].startswith("Added"):
            continue
        codes.add(match.group(1))
    return codes


def test_profile_forms_equal_the_owner_approved_register():
    forms = _profile_blocks()
    for key in (("uci-online-retail-ii", 2), ("pk-presentation", 1)):
        assert registries.SOURCE_PROFILES[key].date_profile in forms


def test_non_product_lists_equal_the_owner_approved_register():
    v1 = _table_codes(
        _section("### 3.4 Non-product code list v1", "**Flagged but not on the list**")
    )
    added = _table_codes(_section("#### 3.4.1 List v2", "### 3.5"), only_added=True)
    lists = registries.NON_PRODUCT_LISTS
    assert len(v1) == 23 and len(added) == 5
    assert lists[("uci-online-retail-ii", 1)].codes == v1
    assert lists[("uci-online-retail-ii", 2)].codes == v1 | added
    assert len(lists[("uci-online-retail-ii", 2)].codes) == 28
    row = next(line for line in REGISTER.splitlines() if "Non-product codes, list v1" in line)
    assert set(re.findall(r"`([^`]+)`", row.split("|")[2])) == {"DELIVERY", "COD-FEE"}
    assert lists[("pk-presentation", 1)].codes == {"DELIVERY", "COD-FEE"}


def test_each_list_belongs_to_one_profile_with_valid_permissions():
    for (name, version), profile in registries.SOURCE_PROFILES.items():
        assert profile.name == name and profile.version == version
        assert profile.default_list in profile.permitted_lists
        for list_version in profile.permitted_lists:
            entry = registries.NON_PRODUCT_LISTS[(name, list_version)]
            assert entry.profile == name and entry.version == list_version
    owners = {entry.profile for entry in registries.NON_PRODUCT_LISTS.values()}
    assert owners == {profile.name for profile in registries.SOURCE_PROFILES.values()}
    assert registries.SOURCE_PROFILES[("uci-online-retail-ii", 2)].permitted_lists == (1, 2)
    assert registries.SOURCE_PROFILES[("uci-online-retail-ii", 2)].default_list == 2
    assert registries.SOURCE_PROFILES[("pk-presentation", 1)].permitted_lists == (1,)
    assert registries.SOURCE_PROFILES[("pk-retail", 1)].permitted_lists == (1,)
    assert registries.NON_PRODUCT_LISTS[("pk-retail", 1)].codes == {"DELIVERY", "COD-FEE"}


# Pinned digests. A failure here means an existing registry entry changed meaning.
PINNED = {
    ("rules", "rules-v1"): "c42ae50dbd857f6d479812b6d99b60e46cb57057c70d6d3e013a926edc133322",
    (
        "rules",
        "rules-v1.1",
    ): "b72f5cd16a766672f34af9be886b6dc426147ce6208d281c3a0a9905eaf1156e",
    # Import mapping S1.5 (added 2026-12-26).
    (
        "rules",
        "rules-v1.2",
    ): "cc35bb68bbc92852cd7571e30457127c01ccb74d3eff981af83a1e8146cc7b82",
    (
        "thresholds",
        "thresholds-v1",
    ): "d0889758677d08905286620b0695d8b250dc854d0cf9e1550ce0781a7482a995",
    (
        "source_profile",
        ("uci-online-retail-ii", 2),
    ): "c02b138b12c5506731fd4a447e71b767eeb2b6586e38aca47d1bf65e27f10a53",
    (
        "source_profile",
        ("pk-presentation", 1),
    ): "2e1e00b33bf3eeaaddc96871f355e21db75a55c7284e4cee39c1e819412d8646",
    (
        "non_product_list",
        ("uci-online-retail-ii", 1),
    ): "08f1bcb16e2bead5ca4683807052ff6eade0f968e8aceb39dc29a173fab72ada",
    (
        "non_product_list",
        ("uci-online-retail-ii", 2),
    ): "6ab00cf091394c3f9508d43b43ca136e1aecfc653bbd5e4128f79d3590f0c1ed",
    (
        "non_product_list",
        ("pk-presentation", 1),
    ): "7d879b16563f1e34e0fad8c7babce639b12e3630cc251a1445e0c126921c4728",
    # Import mapping S1.2 (added 2026-12-25).
    (
        "source_profile",
        ("pk-retail", 1),
    ): "f7973e915684137590844312c7fd9f9b0df3d1042ad5821b0f95e938d1596321",
    (
        "non_product_list",
        ("pk-retail", 1),
    ): "a11cb18fbc069909053b493e8d6502d559018c2fea81dfa483a6590508dae60d",
}


@pytest.mark.parametrize(("kind", "key"), list(PINNED))
def test_registry_digests_are_pinned(kind, key):
    assert registries.registry_digest(kind, key) == PINNED[(kind, key)]


def test_c1_changes_only_the_stock_code_input_and_keeps_history():
    # rules-v1.1 is retired by S1.5 (test_return_conventions) but keeps its meaning.
    assert "rules-v1.1" in registries.RULES
    previous = registries._plain(registries.RULES["rules-v1"].definitions)
    x01 = next(item for item in previous["classifications"] if item["id"] == "X01")
    assert x01["inputs"] == ["raw:stock_code", "non_product_list"]
    assert x01["match"] == "trimmed stock code equals a listed code, case-sensitive"
    x01["inputs"][0] = "typed:stock_code"
    assert registries._plain(registries.RULES["rules-v1.1"].definitions) == previous


def test_digests_are_canonical_and_independent_of_order():
    assert registries.sha256_hex({"b": 1, "a": [1, 2]}) == registries.sha256_hex(
        {"a": [1, 2], "b": 1}
    )
    with pytest.raises(ValueError):
        registries.sha256_hex({"rate": float("nan")})
    assert registries.registry_digest("rules", "rules-v99") is None


def test_thresholds_v1_are_the_owner_decided_values():
    entry = registries.THRESHOLDS["thresholds-v1"]
    assert (entry.blank_customer_share_max, entry.fault_rate_per_check_max) == ("0.25", "0.05")


def test_evidence_schemas_follow_the_contract():
    schemas = registries.EVIDENCE_SCHEMAS
    assert set(schemas) == {"interpretation-v2", "pipeline-v1"}
    assert schemas["interpretation-v2"].name == "interpretation-outcome-v2"
    assert schemas["interpretation-v2"].keys == {
        "schema",
        "timezone_status",
        "timezone_origin",
        "issue_code",
        "conversion_issues",
    }
    assert schemas["pipeline-v1"].name == "date-outcome-v1"
    assert schemas["pipeline-v1"].keys == {
        "schema",
        "timezone_status",
        "timezone_origin",
        "issue_code",
    }


def test_contract_and_row_key_versions():
    assert registries.CONTRACT_VERSIONS == {"etl-validation-handoff-v1"}
    assert registries.PINNED_ROW_KEY_VERSION == "row-key-v1"


def test_rules_v1_uses_match_the_policy_table():
    uses = registries.RULES["rules-v1"].definitions["uses"]
    assert tuple(uses["publication"]) == ()
    assert tuple(uses["product_demand"]) == (ClassificationCode.EXCLUDED_NON_PRODUCT,)
    assert set(uses["customer_value"]) == set(ClassificationCode.values)


def test_registries_cannot_be_modified_at_runtime():
    with pytest.raises(TypeError):
        registries.SOURCE_PROFILES[("new", 1)] = None
    with pytest.raises(TypeError):
        registries.RULES["rules-v1"].definitions["uses"] = {}
    with pytest.raises(AttributeError):
        registries.NON_PRODUCT_LISTS[("pk-presentation", 1)].codes.add("X")


def test_a_profile_matches_only_on_all_four_fields():
    pk = dict(registries.SOURCE_PROFILES[("pk-presentation", 1)].date_profile)
    assert [entry.name for entry in registries.profiles_matching(pk)] == ["pk-presentation"]
    assert registries.profiles_matching({**pk, "provenance": pk["provenance"] + " "}) == []
    assert registries.profiles_matching({**pk, "timezone": "UTC"}) == []
    assert registries.profiles_matching({**pk, "extra": 1}) == []
    assert registries.profiles_matching(None) == []
    assert registries.profiles_matching([pk]) == []
