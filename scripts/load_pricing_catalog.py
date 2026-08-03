import json
import math

# references/pricing-catalog.json shape:
#
#   {
#     "catalog_version": "0.1.0",
#     "disclaimer": "...",
#     "vendors": {
#       "<vendor-name>": {
#         "pricing_model": one of ALLOWED_PRICING_MODELS,
#         "plan_tier": "...",
#         "source_url": "...",
#         "snapshot_date": "YYYY-MM-DD",
#         "rates": {"<runner_class>": <finite non-negative number>, ...},
#         "notes": {"<runner_class>": "...", ...}   # optional
#       }
#     }
#   }
#
# Runner class keys in "rates" are expected to match pull_github_data.py's
# classify_runner_labels output vocabulary, but this module doesn't enforce
# that itself — an unmatched runner class is caught downstream, at cost
# computation time, by MissingRateForRunnerClassError.

# per_active_user_flat_plus_usage (Buildkite's shape) is deliberately absent:
# seat-based vendors are out of v0, because a per-seat cost isn't a function
# of the sampled usage profile. Listing it here would let such a vendor pass
# validation with no code able to compute it. Add it back alongside the
# validation rules and replay function for it.
ALLOWED_PRICING_MODELS = {
    "per_minute_by_runner_class",
    "credit_based",
    "self_hosted_compute_estimate",
}

REQUIRED_VENDOR_FIELDS = ("pricing_model", "plan_tier", "source_url", "snapshot_date", "rates")
REQUIRED_STRING_VENDOR_FIELDS = ("pricing_model", "plan_tier", "source_url", "snapshot_date")
REQUIRED_CATALOG_STRING_FIELDS = ("catalog_version", "disclaimer")


class PricingCatalogError(RuntimeError):
    pass


def _reject_duplicate_keys(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise PricingCatalogError(f"duplicate key {key!r}")
        seen[key] = value
    return seen


def load_pricing_catalog(path):
    try:
        with open(path) as f:
            catalog = json.load(f, object_pairs_hook=_reject_duplicate_keys)
    except FileNotFoundError as e:
        raise PricingCatalogError(f"Pricing catalog file not found: {path}") from e
    except json.JSONDecodeError as e:
        raise PricingCatalogError(f"Pricing catalog {path} is not valid JSON: {e}") from e
    except PricingCatalogError as e:
        raise PricingCatalogError(f"Pricing catalog {path}: {e}") from e

    validate_pricing_catalog(catalog, path)
    return catalog


def validate_pricing_catalog(catalog, path):
    if not isinstance(catalog, dict):
        raise PricingCatalogError(f"Pricing catalog {path} must be a JSON object, got {type(catalog).__name__}.")

    for field in REQUIRED_CATALOG_STRING_FIELDS:
        if field not in catalog:
            raise PricingCatalogError(f"Pricing catalog {path} is missing '{field}'.")
        if not isinstance(catalog[field], str) or not catalog[field].strip():
            raise PricingCatalogError(f"Pricing catalog {path} '{field}' must be a non-empty string, got {catalog[field]!r}.")

    vendors = catalog.get("vendors")
    if not isinstance(vendors, dict):
        raise PricingCatalogError(f"Pricing catalog {path} 'vendors' must be a JSON object, got {type(vendors).__name__ if vendors is not None else 'missing'}.")
    if not vendors:
        raise PricingCatalogError(f"Pricing catalog {path} has no vendors.")

    for vendor_name, vendor in vendors.items():
        validate_vendor_entry(vendor_name, vendor, path)


def validate_vendor_entry(vendor_name, vendor, path):
    if not isinstance(vendor, dict):
        raise PricingCatalogError(f"Vendor {vendor_name!r} in {path} must be a JSON object, got {type(vendor).__name__}.")

    missing = [field for field in REQUIRED_VENDOR_FIELDS if field not in vendor]
    if missing:
        raise PricingCatalogError(f"Vendor {vendor_name!r} in {path} is missing required field(s): {', '.join(missing)}.")

    for field in REQUIRED_STRING_VENDOR_FIELDS:
        if not isinstance(vendor[field], str) or not vendor[field].strip():
            raise PricingCatalogError(
                f"Vendor {vendor_name!r} in {path}: {field!r} must be a non-empty string, got {vendor[field]!r}."
            )

    pricing_model = vendor["pricing_model"]
    if pricing_model not in ALLOWED_PRICING_MODELS:
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path} has unknown pricing_model {pricing_model!r}. "
            f"Must be one of {sorted(ALLOWED_PRICING_MODELS)}."
        )

    rates = vendor["rates"]
    if not isinstance(rates, dict):
        raise PricingCatalogError(f"Vendor {vendor_name!r} in {path} 'rates' must be a JSON object, got {type(rates).__name__}.")
    if not rates:
        raise PricingCatalogError(f"Vendor {vendor_name!r} in {path} has an empty 'rates' table.")

    for runner_class, rate in rates.items():
        if isinstance(rate, bool) or not isinstance(rate, (int, float)):
            raise PricingCatalogError(
                f"Vendor {vendor_name!r} in {path}: rate for {runner_class!r} must be a number, got {rate!r}."
            )
        if not math.isfinite(rate) or rate < 0:
            raise PricingCatalogError(
                f"Vendor {vendor_name!r} in {path}: rate for {runner_class!r} is {rate!r} "
                "(must be a finite, non-negative number)."
            )

    if "notes" in vendor and not isinstance(vendor["notes"], dict):
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: 'notes' must be a JSON object, got {type(vendor['notes']).__name__}."
        )


def get_vendor_rate_table(catalog, vendor):
    if not isinstance(catalog, dict) or not isinstance(catalog.get("vendors"), dict):
        raise PricingCatalogError("Catalog is missing a valid 'vendors' object — load it with load_pricing_catalog first.")
    vendors = catalog["vendors"]
    if vendor not in vendors:
        raise PricingCatalogError(f"No vendor {vendor!r} in pricing catalog. Known vendors: {sorted(vendors)}.")
    vendor_entry = vendors[vendor]
    if not isinstance(vendor_entry, dict) or "rates" not in vendor_entry:
        raise PricingCatalogError(f"Vendor {vendor!r} in pricing catalog has no 'rates' table.")
    return vendor_entry["rates"]
