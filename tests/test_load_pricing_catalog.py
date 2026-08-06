import json
import math
import os

import pytest

import load_pricing_catalog as lpc

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_CATALOG_PATH = os.path.join(REPO_ROOT, "skills", "ci-cost", "references", "pricing-catalog.json")


# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------

def build_catalog(vendors=None, catalog_version="0.1.0", omit_catalog_version=False):
    catalog = {}
    if not omit_catalog_version:
        catalog["catalog_version"] = catalog_version
    catalog["disclaimer"] = "test disclaimer"
    if vendors is not None:
        catalog["vendors"] = vendors
    return catalog


def build_vendor(
    pricing_model="per_minute_by_runner_class",
    plan_tier="Team",
    source_url="https://example.com/pricing",
    snapshot_date="2026-08-02",
    rates=None,
    base_monthly_cost=0,
    omit_fields=(),
):
    vendor = {
        "pricing_model": pricing_model,
        "plan_tier": plan_tier,
        "source_url": source_url,
        "snapshot_date": snapshot_date,
        "base_monthly_cost": base_monthly_cost,
        "rates": {"linux-x64-default": 0.006} if rates is None else rates,
    }
    for field in omit_fields:
        vendor.pop(field, None)
    return vendor


def write_json(path, data):
    with open(path, "w") as f:
        json.dump(data, f)
    return path


# ---------------------------------------------------------------------------
# load_pricing_catalog(path)
# ---------------------------------------------------------------------------

def test_load_pricing_catalog_happy_path_loads_real_catalog():
    catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)

    assert catalog["catalog_version"] == "0.3.0"
    assert "vendors" in catalog
    assert "github-actions" in catalog["vendors"]

    gha = catalog["vendors"]["github-actions"]
    assert gha["pricing_model"] == "per_minute_by_runner_class"
    assert gha["rates"]["linux-x64-default"] == 0.006
    assert gha["rates"]["macos"] == 0.062


def test_load_pricing_catalog_missing_file_raises_pricing_catalog_error(tmp_path):
    missing_path = tmp_path / "does-not-exist.json"

    with pytest.raises(lpc.PricingCatalogError) as excinfo:
        lpc.load_pricing_catalog(str(missing_path))

    assert "not found" in str(excinfo.value)
    assert str(missing_path) in str(excinfo.value)


def test_load_pricing_catalog_malformed_json_raises_pricing_catalog_error(tmp_path):
    bad_path = tmp_path / "bad.json"
    bad_path.write_text("{ this is not valid json ")

    with pytest.raises(lpc.PricingCatalogError) as excinfo:
        lpc.load_pricing_catalog(str(bad_path))

    assert "not valid JSON" in str(excinfo.value)


def test_load_pricing_catalog_propagates_validation_errors(tmp_path):
    path = write_json(tmp_path / "catalog.json", build_catalog(vendors={}))

    with pytest.raises(lpc.PricingCatalogError, match="no vendors"):
        lpc.load_pricing_catalog(str(path))


# ---------------------------------------------------------------------------
# validate_pricing_catalog
# ---------------------------------------------------------------------------

def test_validate_pricing_catalog_not_a_dict():
    with pytest.raises(lpc.PricingCatalogError, match="must be a JSON object"):
        lpc.validate_pricing_catalog(["not", "a", "dict"], "some/path.json")


def test_validate_pricing_catalog_missing_catalog_version():
    catalog = build_catalog(vendors={"v": build_vendor()}, omit_catalog_version=True)

    with pytest.raises(lpc.PricingCatalogError, match="catalog_version"):
        lpc.validate_pricing_catalog(catalog, "some/path.json")


def test_validate_pricing_catalog_vendors_missing():
    catalog = build_catalog(vendors=None)

    with pytest.raises(lpc.PricingCatalogError, match="'vendors' must be a JSON object"):
        lpc.validate_pricing_catalog(catalog, "some/path.json")


def test_validate_pricing_catalog_vendors_not_a_dict():
    catalog = build_catalog(vendors=["not", "a", "dict"])

    with pytest.raises(lpc.PricingCatalogError, match="'vendors' must be a JSON object"):
        lpc.validate_pricing_catalog(catalog, "some/path.json")


def test_validate_pricing_catalog_empty_vendors():
    catalog = build_catalog(vendors={})

    with pytest.raises(lpc.PricingCatalogError, match="no vendors"):
        lpc.validate_pricing_catalog(catalog, "some/path.json")


# ---------------------------------------------------------------------------
# validate_vendor_entry
# ---------------------------------------------------------------------------

def test_validate_vendor_entry_not_a_dict():
    with pytest.raises(lpc.PricingCatalogError, match="must be a JSON object"):
        lpc.validate_vendor_entry("acme", ["not", "a", "dict"], "some/path.json")


@pytest.mark.parametrize(
    "omit_fields",
    [
        ("pricing_model",),
        ("plan_tier", "source_url"),
        ("pricing_model", "plan_tier", "source_url", "snapshot_date"),
        ("base_monthly_cost",),
    ],
)
def test_validate_vendor_entry_missing_required_fields(omit_fields):
    vendor = build_vendor(omit_fields=omit_fields)

    with pytest.raises(lpc.PricingCatalogError) as excinfo:
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")

    message = str(excinfo.value)
    assert "acme" in message
    assert "missing required field" in message
    for field in omit_fields:
        assert field in message


# 'rates' is no longer a field every vendor must have — which field holds the
# rates depends on the archetype — so a missing rate table is reported by the
# archetype-specific check rather than the generic required-fields one.
def test_validate_vendor_entry_missing_rates_names_the_archetype():
    vendor = build_vendor(omit_fields=("rates",))

    with pytest.raises(lpc.PricingCatalogError) as excinfo:
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")

    message = str(excinfo.value)
    assert "acme" in message
    assert "per_minute_by_runner_class" in message
    assert "rates" in message


def test_validate_vendor_entry_unknown_pricing_model():
    vendor = build_vendor(pricing_model="per_minute")

    with pytest.raises(lpc.PricingCatalogError) as excinfo:
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")

    message = str(excinfo.value)
    assert "acme" in message
    assert "per_minute" in message
    assert "unknown pricing_model" in message


def test_validate_vendor_entry_rates_not_a_dict():
    vendor = build_vendor(rates=["not", "a", "dict"])

    with pytest.raises(lpc.PricingCatalogError, match="'rates' must be a JSON object"):
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")


def test_validate_vendor_entry_empty_rates():
    vendor = build_vendor(rates={})

    with pytest.raises(lpc.PricingCatalogError, match="empty 'rates' table"):
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")


def test_validate_vendor_entry_rate_is_string():
    vendor = build_vendor(rates={"linux-x64-default": "not-a-number"})

    with pytest.raises(lpc.PricingCatalogError, match="must be a number"):
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")


@pytest.mark.parametrize("bad_value", [math.nan, math.inf, -math.inf])
def test_validate_vendor_entry_rate_is_non_finite(bad_value):
    vendor = build_vendor(rates={"linux-x64-default": bad_value})

    with pytest.raises(lpc.PricingCatalogError, match="finite, non-negative"):
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")


def test_validate_vendor_entry_rate_is_negative():
    vendor = build_vendor(rates={"linux-x64-default": -0.01})

    with pytest.raises(lpc.PricingCatalogError, match="finite, non-negative"):
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")


@pytest.mark.parametrize("bool_value", [True, False])
def test_validate_vendor_entry_rate_is_boolean_rejected(bool_value):
    """json.load parses true/false as Python bool, and bool is a subclass of
    int, so isinstance(rate, (int, float)) alone would wrongly accept it.
    The code explicitly guards against this with `isinstance(rate, bool)`
    checked first -- confirm that guard actually rejects booleans."""
    vendor = build_vendor(rates={"linux-x64-default": bool_value})

    with pytest.raises(lpc.PricingCatalogError, match="must be a number"):
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")


def test_validate_vendor_entry_valid_vendor_does_not_raise():
    vendor = build_vendor()
    lpc.validate_vendor_entry("acme", vendor, "some/path.json")


# ---------------------------------------------------------------------------
# get_vendor_rate_table
# ---------------------------------------------------------------------------

def test_get_vendor_rate_table_returns_correct_rates():
    rates = {"linux-x64-default": 0.006, "macos": 0.062}
    catalog = build_catalog(vendors={"acme": build_vendor(rates=rates)})

    result = lpc.get_vendor_rate_table(catalog, "acme")

    assert result == rates


def test_get_vendor_rate_table_unknown_vendor_raises_with_vendor_list():
    catalog = build_catalog(
        vendors={
            "acme": build_vendor(),
            "widgetco": build_vendor(),
        }
    )

    with pytest.raises(lpc.PricingCatalogError) as excinfo:
        lpc.get_vendor_rate_table(catalog, "bogus-vendor")

    message = str(excinfo.value)
    assert "bogus-vendor" in message
    assert "acme" in message
    assert "widgetco" in message


def test_get_vendor_rate_table_on_real_catalog():
    catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)

    rates = lpc.get_vendor_rate_table(catalog, "github-actions")

    assert rates["linux-x64-default"] == 0.006


# ---------------------------------------------------------------------------
# Regression checks for the Opus-review bug fixes (unsafe get_vendor_rate_table
# access, duplicate JSON keys, unvalidated scalar field types, missing
# disclaimer requirement, unvalidated notes shape).
# ---------------------------------------------------------------------------

class TestBugFixRegressions:
    # Finding 1: get_vendor_rate_table must raise PricingCatalogError, not a
    # raw KeyError, when called with a catalog that wasn't validated first.
    def test_finding1_missing_vendors_key_raises_pricing_catalog_error(self):
        with pytest.raises(lpc.PricingCatalogError):
            lpc.get_vendor_rate_table({"catalog_version": "0.1.0"}, "github-actions")

    def test_finding1_vendor_entry_missing_rates_raises_pricing_catalog_error(self):
        catalog = {"vendors": {"acme": {"pricing_model": "credit_based"}}}
        with pytest.raises(lpc.PricingCatalogError):
            lpc.get_vendor_rate_table(catalog, "acme")

    def test_finding1_vendors_not_a_dict_raises_pricing_catalog_error(self):
        with pytest.raises(lpc.PricingCatalogError):
            lpc.get_vendor_rate_table({"vendors": ["not", "a", "dict"]}, "acme")

    # Finding 2: duplicate JSON keys must be rejected, not silently collapsed.
    def test_finding2_duplicate_top_level_key_raises(self, tmp_path):
        path = tmp_path / "catalog.json"
        path.write_text('{"catalog_version": "0.1.0", "catalog_version": "0.2.0", "disclaimer": "x", "vendors": {}}')
        with pytest.raises(lpc.PricingCatalogError):
            lpc.load_pricing_catalog(str(path))

    def test_finding2_duplicate_rate_key_raises(self, tmp_path):
        path = tmp_path / "catalog.json"
        path.write_text(json.dumps({
            "catalog_version": "0.1.0",
            "disclaimer": "x",
            "vendors": {"acme": {}},
        }).replace('"acme": {}', '"acme": {"pricing_model": "per_minute_by_runner_class", "plan_tier": "T", "source_url": "u", "snapshot_date": "2026-08-02", "rates": {"linux-x64-default": 0.006, "linux-x64-default": 0.010}}'))
        with pytest.raises(lpc.PricingCatalogError):
            lpc.load_pricing_catalog(str(path))

    # Finding 3: catalog/vendor scalar fields must be validated as non-empty
    # strings, not just checked for presence.
    @pytest.mark.parametrize("bad_value", [None, 123, ["a"], {}])
    def test_finding3_catalog_version_wrong_type_raises(self, bad_value):
        catalog = build_catalog(vendors={"acme": build_vendor()})
        catalog["catalog_version"] = bad_value
        with pytest.raises(lpc.PricingCatalogError):
            lpc.validate_pricing_catalog(catalog, "test.json")

    @pytest.mark.parametrize("field", ["plan_tier", "source_url", "snapshot_date"])
    @pytest.mark.parametrize("bad_value", [None, 123, ["a"]])
    def test_finding3_vendor_string_field_wrong_type_raises(self, field, bad_value):
        vendor = build_vendor()
        vendor[field] = bad_value
        with pytest.raises(lpc.PricingCatalogError):
            lpc.validate_vendor_entry("acme", vendor, "test.json")

    def test_finding3_empty_string_field_raises(self):
        vendor = build_vendor(plan_tier="   ")
        with pytest.raises(lpc.PricingCatalogError):
            lpc.validate_vendor_entry("acme", vendor, "test.json")

    # Finding 4: catalog-level disclaimer must be required and validated.
    def test_finding4_missing_disclaimer_raises(self):
        catalog = build_catalog(vendors={"acme": build_vendor()})
        del catalog["disclaimer"]
        with pytest.raises(lpc.PricingCatalogError, match="disclaimer"):
            lpc.validate_pricing_catalog(catalog, "test.json")

    def test_finding4_empty_disclaimer_raises(self):
        catalog = build_catalog(vendors={"acme": build_vendor()})
        catalog["disclaimer"] = ""
        with pytest.raises(lpc.PricingCatalogError, match="disclaimer"):
            lpc.validate_pricing_catalog(catalog, "test.json")

    # Finding 6: notes, if present, must be a JSON object.
    def test_finding6_notes_not_a_dict_raises(self):
        vendor = build_vendor()
        vendor["notes"] = ["stale note"]
        with pytest.raises(lpc.PricingCatalogError, match="notes"):
            lpc.validate_vendor_entry("acme", vendor, "test.json")

    def test_finding6_notes_as_dict_is_accepted(self):
        vendor = build_vendor()
        vendor["notes"] = {"linux-x64-default": "an assumption, not a fact"}
        lpc.validate_vendor_entry("acme", vendor, "test.json")  # should not raise


# ---------------------------------------------------------------------------
# Schema v2: archetype-dependent rate fields, and the equivalence map that
# distinguishes "this vendor has no equivalent" from "nobody mapped this yet".
# ---------------------------------------------------------------------------

def build_credit_vendor(
    credits_per_minute=None,
    usd_per_credit=0.0006,
    runner_class_equivalents=None,
    base_monthly_cost=0,
    omit_fields=(),
):
    vendor = {
        "pricing_model": "credit_based",
        "plan_tier": "Performance",
        "source_url": "https://example.com/pricing",
        "snapshot_date": "2026-08-03",
        "base_monthly_cost": base_monthly_cost,
        "credits_per_minute": {"linux-x64-default": 10} if credits_per_minute is None else credits_per_minute,
        "usd_per_credit": usd_per_credit,
    }
    if runner_class_equivalents is not None:
        vendor["runner_class_equivalents"] = runner_class_equivalents
    for field in omit_fields:
        vendor.pop(field, None)
    return vendor


class TestArchetypeDependentRateFields:
    def test_credit_based_vendor_is_valid(self):
        lpc.validate_vendor_entry("circleci", build_credit_vendor(), "test.json")

    def test_credit_based_vendor_missing_credits_per_minute_raises(self):
        vendor = build_credit_vendor(omit_fields=("credits_per_minute",))
        with pytest.raises(lpc.PricingCatalogError, match="credits_per_minute"):
            lpc.validate_vendor_entry("circleci", vendor, "test.json")

    # A credit-based vendor carrying a 'rates' table instead of
    # 'credits_per_minute' is exactly the mistake this split exists to catch.
    def test_credit_based_vendor_with_only_a_rates_table_raises(self):
        vendor = build_credit_vendor(omit_fields=("credits_per_minute",))
        vendor["rates"] = {"linux-x64-default": 0.006}
        with pytest.raises(lpc.PricingCatalogError, match="credits_per_minute"):
            lpc.validate_vendor_entry("circleci", vendor, "test.json")

    @pytest.mark.parametrize("bad_value", [0, -1, math.nan, math.inf, "cheap", None, True])
    def test_credit_based_vendor_bad_usd_per_credit_raises(self, bad_value):
        vendor = build_credit_vendor(usd_per_credit=bad_value)
        with pytest.raises(lpc.PricingCatalogError, match="usd_per_credit"):
            lpc.validate_vendor_entry("circleci", vendor, "test.json")

    def test_credit_based_vendor_missing_usd_per_credit_raises(self):
        vendor = build_credit_vendor(omit_fields=("usd_per_credit",))
        with pytest.raises(lpc.PricingCatalogError, match="usd_per_credit"):
            lpc.validate_vendor_entry("circleci", vendor, "test.json")

    def test_credit_counts_are_validated_like_rates(self):
        vendor = build_credit_vendor(credits_per_minute={"linux-x64-default": -3})
        with pytest.raises(lpc.PricingCatalogError, match="credits_per_minute"):
            lpc.validate_vendor_entry("circleci", vendor, "test.json")

    def test_empty_credit_table_raises(self):
        vendor = build_credit_vendor(credits_per_minute={})
        with pytest.raises(lpc.PricingCatalogError, match="credits_per_minute"):
            lpc.validate_vendor_entry("circleci", vendor, "test.json")

    # Credits are not dollars. Handing a credit table to a caller expecting
    # dollars-per-minute would overstate cost by orders of magnitude, so the
    # dollars-only accessor must refuse rather than guess.
    def test_get_vendor_rate_table_refuses_a_credit_based_vendor(self):
        catalog = build_catalog(vendors={"circleci": build_credit_vendor()})
        with pytest.raises(lpc.PricingCatalogError, match="dollars per"):
            lpc.get_vendor_rate_table(catalog, "circleci")


class TestRunnerClassEquivalents:
    def test_mapped_and_null_entries_are_both_valid(self):
        vendor = build_credit_vendor(
            credits_per_minute={"linux-x64-default": 10},
            runner_class_equivalents={"linux-x64-default": "docker/medium", "macos": None},
        )
        lpc.validate_vendor_entry("circleci", vendor, "test.json")

    def test_priced_class_absent_from_the_map_raises(self):
        vendor = build_credit_vendor(
            credits_per_minute={"linux-x64-default": 10, "macos": 50},
            runner_class_equivalents={"linux-x64-default": "docker/medium"},
        )
        with pytest.raises(lpc.PricingCatalogError, match="macos"):
            lpc.validate_vendor_entry("circleci", vendor, "test.json")

    def test_mapped_class_with_no_price_raises(self):
        vendor = build_credit_vendor(
            credits_per_minute={"linux-x64-default": 10},
            runner_class_equivalents={"linux-x64-default": "docker/medium", "macos": "macos.medium"},
        )
        with pytest.raises(lpc.PricingCatalogError, match="macos"):
            lpc.validate_vendor_entry("circleci", vendor, "test.json")

    @pytest.mark.parametrize("bad_value", ["", "   ", 42, [], {}, True])
    def test_native_class_must_be_a_non_empty_string_or_null(self, bad_value):
        vendor = build_credit_vendor(
            runner_class_equivalents={"linux-x64-default": "docker/medium", "macos": bad_value},
        )
        with pytest.raises(lpc.PricingCatalogError, match="runner_class_equivalents"):
            lpc.validate_vendor_entry("circleci", vendor, "test.json")

    def test_equivalents_not_a_dict_raises(self):
        vendor = build_credit_vendor(runner_class_equivalents=["docker/medium"])
        with pytest.raises(lpc.PricingCatalogError, match="runner_class_equivalents"):
            lpc.validate_vendor_entry("circleci", vendor, "test.json")

    # github-actions is the baseline vocabulary, so it has nothing to map onto
    # and omits the field entirely.
    def test_equivalents_are_optional(self):
        lpc.validate_vendor_entry("github-actions", build_vendor(), "test.json")

    def test_get_unavailable_runner_classes_returns_only_explicit_nulls(self):
        vendor = build_credit_vendor(
            credits_per_minute={"linux-x64-default": 10},
            runner_class_equivalents={"linux-x64-default": "docker/medium", "macos": None},
        )
        catalog = build_catalog(vendors={"circleci": vendor})

        assert lpc.get_unavailable_runner_classes(catalog, "circleci") == {"macos"}

    # The distinction the whole design rests on: a class nobody mapped must
    # not be reported as one the vendor cannot run. Treating the two alike
    # would silently drop those minutes and make the vendor look cheaper.
    def test_unmapped_class_is_not_reported_as_unavailable(self):
        vendor = build_credit_vendor(
            credits_per_minute={"linux-x64-default": 10},
            runner_class_equivalents={"linux-x64-default": "docker/medium"},
        )
        catalog = build_catalog(vendors={"circleci": vendor})

        unavailable = lpc.get_unavailable_runner_classes(catalog, "circleci")
        assert "windows-x64" not in unavailable
        assert unavailable == set()

    def test_vendor_without_equivalents_has_no_unavailable_classes(self):
        catalog = build_catalog(vendors={"github-actions": build_vendor()})

        assert lpc.get_unavailable_runner_classes(catalog, "github-actions") == set()


# ---------------------------------------------------------------------------
# base_monthly_cost
# ---------------------------------------------------------------------------

class TestBaseMonthlyCost:
    def test_zero_is_valid_and_means_no_fixed_fee(self):
        vendor = build_vendor(base_monthly_cost=0)
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")
        assert lpc.vendor_base_monthly_cost(vendor) == 0
        assert lpc.vendor_has_unmodeled_fees(vendor) is False

    def test_positive_fee_is_valid(self):
        vendor = build_vendor(base_monthly_cost=20.0)
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")
        assert lpc.vendor_base_monthly_cost(vendor) == 20.0
        assert lpc.vendor_has_unmodeled_fees(vendor) is False

    # The field is required precisely so that "nobody checked" cannot be
    # written the same way as "verified free".
    def test_omitting_the_field_is_rejected(self):
        vendor = build_vendor(omit_fields=("base_monthly_cost",))
        with pytest.raises(lpc.PricingCatalogError, match="base_monthly_cost"):
            lpc.validate_vendor_entry("acme", vendor, "some/path.json")

    def test_null_with_a_note_is_valid_and_flags_unmodeled_fees(self):
        vendor = build_vendor(base_monthly_cost=None)
        vendor["base_cost_note"] = "Annual license from EUR 300/yr, tiered by runner volume."
        lpc.validate_vendor_entry("acme", vendor, "some/path.json")
        assert lpc.vendor_base_monthly_cost(vendor) is None
        assert lpc.vendor_has_unmodeled_fees(vendor) is True

    # A null with no explanation is the worst of both worlds: the total is
    # understated and nothing says why.
    def test_null_without_a_note_is_rejected(self):
        vendor = build_vendor(base_monthly_cost=None)
        with pytest.raises(lpc.PricingCatalogError, match="base_cost_note"):
            lpc.validate_vendor_entry("acme", vendor, "some/path.json")

    @pytest.mark.parametrize("blank_note", ["", "   "])
    def test_null_with_a_blank_note_is_rejected(self, blank_note):
        vendor = build_vendor(base_monthly_cost=None)
        vendor["base_cost_note"] = blank_note
        with pytest.raises(lpc.PricingCatalogError, match="base_cost_note"):
            lpc.validate_vendor_entry("acme", vendor, "some/path.json")

    def test_negative_fee_is_rejected(self):
        vendor = build_vendor(base_monthly_cost=-5)
        with pytest.raises(lpc.PricingCatalogError, match="base_monthly_cost"):
            lpc.validate_vendor_entry("acme", vendor, "some/path.json")

    @pytest.mark.parametrize("bad_value", [math.nan, math.inf, -math.inf])
    def test_non_finite_fee_is_rejected(self, bad_value):
        vendor = build_vendor(base_monthly_cost=bad_value)
        with pytest.raises(lpc.PricingCatalogError, match="base_monthly_cost"):
            lpc.validate_vendor_entry("acme", vendor, "some/path.json")

    def test_string_fee_is_rejected(self):
        vendor = build_vendor(base_monthly_cost="20")
        with pytest.raises(lpc.PricingCatalogError, match="must be a number or null"):
            lpc.validate_vendor_entry("acme", vendor, "some/path.json")

    # bool is an int subclass in Python, so True would otherwise sail through
    # as a $1/month fee.
    def test_boolean_fee_is_rejected(self):
        vendor = build_vendor(base_monthly_cost=True)
        with pytest.raises(lpc.PricingCatalogError, match="must be a number or null"):
            lpc.validate_vendor_entry("acme", vendor, "some/path.json")


class TestRealCatalogDeclaresEveryFee:
    def test_every_vendor_declares_a_base_monthly_cost(self):
        catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)
        for vendor_name, vendor in catalog["vendors"].items():
            assert "base_monthly_cost" in vendor, vendor_name

    def test_depot_carries_its_twenty_dollar_plan_base(self):
        catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)
        assert catalog["vendors"]["depot"]["base_monthly_cost"] == 20.0

    # RunsOn is the case the null state exists for: its per-minute rates are
    # an AWS pass-through with no markup, which makes it the cheapest row in
    # the table while a separate annual license fee sits outside the total.
    def test_runs_on_records_its_license_fee_as_unpriceable(self):
        catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)
        runs_on = catalog["vendors"]["runs-on"]
        assert lpc.vendor_has_unmodeled_fees(runs_on) is True
        assert "license" in runs_on["base_cost_note"].lower()


# ---------------------------------------------------------------------------
# The public-repo free tier
# ---------------------------------------------------------------------------

class TestLargerRunnerClasses:
    @pytest.mark.parametrize("runner_class", [
        "linux-x64-4-core", "linux-arm64-16-core", "windows-x64-8-core", "macos-12-core",
    ])
    def test_sized_classes_are_larger_runners(self, runner_class):
        assert lpc.is_larger_runner_class(runner_class) is True

    @pytest.mark.parametrize("runner_class", [
        "linux-x64-default", "linux-arm64", "windows-x64", "windows-arm64", "macos",
    ])
    def test_standard_classes_are_not_larger_runners(self, runner_class):
        assert lpc.is_larger_runner_class(runner_class) is False


class TestRateTableForRepoVisibility:
    def _vendor(self, free=True):
        vendor = build_vendor()
        if free:
            vendor["standard_runners_free_for_public_repos"] = True
        return vendor

    def test_private_repo_pays_the_normal_rates(self):
        rates = {"linux-x64-default": 0.006, "linux-x64-4-core": 0.032}

        effective, free_classes = lpc.rate_table_for_repo_visibility(self._vendor(), rates, "private")

        assert effective == rates
        assert free_classes == set()

    def test_public_repo_pays_nothing_for_standard_runners(self):
        rates = {"linux-x64-default": 0.006, "macos": 0.062}

        effective, free_classes = lpc.rate_table_for_repo_visibility(self._vendor(), rates, "public")

        assert effective == {"linux-x64-default": 0, "macos": 0}
        assert free_classes == {"linux-x64-default", "macos"}

    # Larger runners are billed on public repos at the usual rate. Zeroing
    # them too would understate an open-source project that uses them.
    def test_public_repo_still_pays_for_larger_runners(self):
        rates = {"linux-x64-default": 0.006, "linux-x64-16-core": 0.032}

        effective, free_classes = lpc.rate_table_for_repo_visibility(self._vendor(), rates, "public")

        assert effective == {"linux-x64-default": 0, "linux-x64-16-core": 0.032}
        assert free_classes == {"linux-x64-default"}

    # Free-on-public is a per-vendor policy, not a universal one: a
    # third-party runner host charges an OSS project the same as anyone else.
    def test_vendor_without_the_policy_charges_public_repos_normally(self):
        rates = {"linux-x64-default": 0.004}

        effective, free_classes = lpc.rate_table_for_repo_visibility(
            self._vendor(free=False), rates, "public"
        )

        assert effective == rates
        assert free_classes == set()

    def test_unknown_visibility_is_treated_as_billable(self):
        rates = {"linux-x64-default": 0.006}

        effective, _ = lpc.rate_table_for_repo_visibility(self._vendor(), rates, None)

        assert effective == rates

    def test_non_boolean_policy_flag_is_rejected(self):
        vendor = build_vendor()
        vendor["standard_runners_free_for_public_repos"] = "yes"

        with pytest.raises(lpc.PricingCatalogError, match="standard_runners_free_for_public_repos"):
            lpc.validate_vendor_entry("acme", vendor, "some/path.json")

    def test_blank_included_minutes_note_is_rejected(self):
        vendor = build_vendor()
        vendor["included_minutes_note"] = "   "

        with pytest.raises(lpc.PricingCatalogError, match="included_minutes_note"):
            lpc.validate_vendor_entry("acme", vendor, "some/path.json")

    def test_real_catalog_marks_github_actions_free_on_public_repos(self):
        catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)
        gha = catalog["vendors"]["github-actions"]

        assert gha["standard_runners_free_for_public_repos"] is True
        assert "3,000" in gha["included_minutes_note"]

    # Only GitHub gives its own runners away on public repos; a third-party
    # host inheriting that flag would report an OSS project as free on a
    # vendor that would in fact bill it.
    def test_no_other_vendor_claims_the_free_tier(self):
        catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)

        claiming = {
            name for name, vendor in catalog["vendors"].items()
            if vendor.get("standard_runners_free_for_public_repos")
        }
        assert claiming == {"github-actions"}


# ---------------------------------------------------------------------------
# needs_verification — uncertainty carried from the vendor draft
# ---------------------------------------------------------------------------

class TestNeedsVerification:
    def _vendor(self, items):
        vendor = build_vendor()
        vendor["needs_verification"] = items
        return vendor

    def test_absent_means_nothing_was_flagged(self):
        vendor = build_vendor()
        lpc.validate_vendor_entry("acme", vendor, "p.json")
        assert lpc.vendor_needs_verification(vendor) == []
        assert lpc.vendor_has_uncertain_rates(vendor) is False

    def test_empty_list_is_not_uncertain(self):
        vendor = self._vendor([])
        lpc.validate_vendor_entry("acme", vendor, "p.json")
        assert lpc.vendor_has_uncertain_rates(vendor) is False

    def test_a_flagged_class_marks_the_vendor_uncertain(self):
        vendor = self._vendor([{"runner_class": "macos", "issue": "Beta; rate may change."}])
        lpc.validate_vendor_entry("acme", vendor, "p.json")
        assert lpc.vendor_has_uncertain_rates(vendor) is True

    # null is how a concern about the vendor as a whole is recorded.
    def test_null_runner_class_is_allowed(self):
        vendor = self._vendor([{"runner_class": None, "issue": "Whole page was cached."}])
        lpc.validate_vendor_entry("acme", vendor, "p.json")
        assert lpc.vendor_has_uncertain_rates(vendor) is True

    def test_not_a_list_is_rejected(self):
        with pytest.raises(lpc.PricingCatalogError, match="needs_verification"):
            lpc.validate_vendor_entry("acme", self._vendor({"macos": "x"}), "p.json")

    def test_item_must_be_an_object(self):
        with pytest.raises(lpc.PricingCatalogError, match="needs_verification"):
            lpc.validate_vendor_entry("acme", self._vendor(["just a string"]), "p.json")

    @pytest.mark.parametrize("field", ["runner_class", "issue"])
    def test_item_missing_a_field_is_rejected(self, field):
        item = {"runner_class": "macos", "issue": "Beta."}
        del item[field]
        with pytest.raises(lpc.PricingCatalogError, match=field):
            lpc.validate_vendor_entry("acme", self._vendor([item]), "p.json")

    @pytest.mark.parametrize("bad", ["", "   ", None, 42])
    def test_issue_must_be_a_non_empty_string(self, bad):
        item = {"runner_class": "macos", "issue": bad}
        with pytest.raises(lpc.PricingCatalogError, match="issue"):
            lpc.validate_vendor_entry("acme", self._vendor([item]), "p.json")

    @pytest.mark.parametrize("bad", ["", "   ", 42])
    def test_runner_class_must_be_a_non_empty_string_or_null(self, bad):
        item = {"runner_class": bad, "issue": "Beta."}
        with pytest.raises(lpc.PricingCatalogError, match="runner_class"):
            lpc.validate_vendor_entry("acme", self._vendor([item]), "p.json")


class TestRealCatalogUncertainty:
    def test_beta_tiers_are_flagged(self):
        catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)
        flagged = {
            (name, item["runner_class"])
            for name, v in catalog["vendors"].items()
            for item in lpc.vendor_needs_verification(v)
        }
        assert ("gitlab-ci", "macos") in flagged
        assert ("blacksmith", "windows-x64") in flagged

    # The direction that is easy to miss: an uncertain `null` equivalent
    # excludes minutes the vendor may actually be able to run, understating
    # its coverage rather than its price.
    def test_uncertain_exclusions_are_flagged_on_depot(self):
        catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)
        depot = catalog["vendors"]["depot"]
        flagged = {item["runner_class"] for item in lpc.vendor_needs_verification(depot)}
        unavailable = lpc.get_unavailable_runner_classes(catalog, "depot")

        assert {"linux-arm64", "windows-x64", "macos"} <= flagged
        assert {"linux-arm64", "windows-x64", "macos"} <= unavailable

    def test_a_vendor_with_no_flagged_claims_is_not_uncertain(self):
        catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)
        assert lpc.vendor_has_uncertain_rates(catalog["vendors"]["github-actions"]) is False

    # Every flagged runner class must be one classify_runner_labels can
    # produce, or the flag can never be matched to a line item.
    def test_flagged_classes_use_the_real_vocabulary(self):
        import pull_github_data as pgd
        catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)
        for name, v in catalog["vendors"].items():
            for item in lpc.vendor_needs_verification(v):
                if item["runner_class"] is not None:
                    assert pgd.is_known_runner_class(item["runner_class"]), (name, item)
