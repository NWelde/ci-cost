import json
import math
import os

import pytest

import load_pricing_catalog as lpc

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REAL_CATALOG_PATH = os.path.join(REPO_ROOT, "references", "pricing-catalog.json")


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
    omit_fields=(),
):
    vendor = {
        "pricing_model": pricing_model,
        "plan_tier": plan_tier,
        "source_url": source_url,
        "snapshot_date": snapshot_date,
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

    assert catalog["catalog_version"] == "0.1.0"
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
        ("rates",),
        ("plan_tier", "source_url"),
        ("pricing_model", "plan_tier", "source_url", "snapshot_date", "rates"),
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
