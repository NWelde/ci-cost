import json
import math

# skills/ci-cost/references/pricing-catalog.json shape:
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
#         "base_monthly_cost": <$/month> | null,    # required, see below
#         "base_cost_note": "...",                  # required iff base is null
#         <rate fields, which depend on pricing_model — see below>,
#         "standard_runners_free_for_public_repos": true,  # optional
#         "included_minutes_note": "...",           # optional
#         "runner_class_equivalents": {...},        # optional, see below
#         "notes": {"<runner_class>": "...", ...},  # optional
#         "needs_verification": [                   # optional, see below
#           {"runner_class": "macos" | null, "issue": "..."}
#         ]
#       }
#     }
#   }
#
# "base_monthly_cost" is the vendor's fixed monthly charge before a single
# minute is run — a platform fee, a subscription floor, an amortized license.
# It is required rather than optional, and the three states are distinct in
# the same way runner_class_equivalents' are:
#
#   0      verified: this vendor charges nothing before usage
#   <n>    verified: this much every month regardless of usage
#   null   a fee exists and cannot be reduced to one number — the vendor's
#          total prices only the usage leg, and 'base_cost_note' must say
#          what the unmodeled fee is
#
# Omitting the field is not a fourth state meaning "probably zero"; it fails
# validation, because "nobody checked" reads identically to "verified free"
# in a total and the difference is the whole point. RunsOn is the case that
# forced this: its per-minute rates are a pass-through of AWS spot pricing
# with no markup, which makes it the cheapest vendor in the table by a wide
# margin, while it separately charges a tiered annual license fee in euros
# that no single dollar figure honestly captures.
#
# The rate fields differ per pricing_model, so that a credit-priced vendor's
# arithmetic stays visible in the catalog instead of being pre-multiplied
# into a flat rate:
#
#   per_minute_by_runner_class    "rates": {"<runner_class>": <$/min>}
#   credit_based                  "credits_per_minute": {"<runner_class>": <n>}
#                                 "usd_per_credit": <$ per credit>
#   self_hosted_compute_estimate  "rates": {"<runner_class>": <$/min>}
#
# Runner class keys are expected to match pull_github_data.py's
# classify_runner_labels output vocabulary, but this module doesn't enforce
# that itself — an unmatched runner class is caught downstream, at cost
# computation time, by MissingRateForRunnerClassError.
#
# "runner_class_equivalents" records which of the vendor's own native classes
# each runner class was matched to, so a rate can be audited back to what it
# was priced against. github-actions omits it: it is the baseline vocabulary,
# so it has nothing to map onto. A value of null is a positive statement that
# the vendor has no equivalent at all — the replay layer excludes that class
# from the vendor's total and discloses the exclusion in the report. A class
# simply absent from the map is NOT the same thing: it means nobody has
# mapped it yet, and it must fail loudly. Collapsing the two would let a
# forgotten mapping silently drop minutes from a vendor's total and make it
# look cheaper than it is.
#
#   "runner_class_equivalents": {
#     "linux-x64-default": "docker/medium",   # mapped
#     "macos": null                           # verified unavailable
#   }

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

REQUIRED_VENDOR_FIELDS = (
    "pricing_model", "plan_tier", "source_url", "snapshot_date", "base_monthly_cost",
)
# base_monthly_cost is required but is a number or null, not a string, so the
# string-shape check covers a subset of the required fields rather than all.
REQUIRED_STRING_VENDOR_FIELDS = ("pricing_model", "plan_tier", "source_url", "snapshot_date")
REQUIRED_CATALOG_STRING_FIELDS = ("catalog_version", "disclaimer")

# Which field holds the per-runner-class rate mapping, per archetype. Every
# archetype has exactly one; what the numbers mean differs (dollars per
# minute vs credits per minute), which is why the field name does too.
RATE_FIELD_BY_PRICING_MODEL = {
    "per_minute_by_runner_class": "rates",
    "credit_based": "credits_per_minute",
    "self_hosted_compute_estimate": "rates",
}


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

    rate_field = RATE_FIELD_BY_PRICING_MODEL[pricing_model]
    if rate_field not in vendor:
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path} has pricing_model {pricing_model!r} "
            f"and so must define {rate_field!r}."
        )
    rate_table = validate_rate_table(vendor_name, vendor[rate_field], rate_field, path)

    if pricing_model == "credit_based":
        validate_usd_per_credit(vendor_name, vendor, path)

    if "runner_class_equivalents" in vendor:
        validate_runner_class_equivalents(
            vendor_name, vendor["runner_class_equivalents"], rate_table, rate_field, path
        )

    validate_base_monthly_cost(vendor_name, vendor, path)
    validate_needs_verification(vendor_name, vendor, path)

    if "standard_runners_free_for_public_repos" in vendor and not isinstance(
        vendor["standard_runners_free_for_public_repos"], bool
    ):
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: 'standard_runners_free_for_public_repos' must be "
            f"true or false, got {vendor['standard_runners_free_for_public_repos']!r}."
        )

    if "included_minutes_note" in vendor and (
        not isinstance(vendor["included_minutes_note"], str) or not vendor["included_minutes_note"].strip()
    ):
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: 'included_minutes_note' must be a non-empty string, "
            f"got {vendor['included_minutes_note']!r}."
        )

    if "notes" in vendor and not isinstance(vendor["notes"], dict):
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: 'notes' must be a JSON object, got {type(vendor['notes']).__name__}."
        )


def validate_base_monthly_cost(vendor_name, vendor, path):
    base_monthly_cost = vendor["base_monthly_cost"]

    if base_monthly_cost is None:
        note = vendor.get("base_cost_note")
        if not isinstance(note, str) or not note.strip():
            raise PricingCatalogError(
                f"Vendor {vendor_name!r} in {path} has 'base_monthly_cost': null, which means a "
                "fixed fee exists but cannot be reduced to one number, and so must also define a "
                "non-empty 'base_cost_note' saying what that fee is."
            )
        return

    if isinstance(base_monthly_cost, bool) or not isinstance(base_monthly_cost, (int, float)):
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: 'base_monthly_cost' must be a number or null, "
            f"got {base_monthly_cost!r}."
        )
    if not math.isfinite(base_monthly_cost) or base_monthly_cost < 0:
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: 'base_monthly_cost' is {base_monthly_cost!r} "
            "(must be a finite, non-negative number, or null)."
        )


def vendor_base_monthly_cost(vendor_entry):
    """The vendor's fixed monthly fee, or None when it can't be priced.

    None is not zero and callers must not coerce it to zero: it means a real
    fee exists that this catalog cannot state, so any total computed without
    it is a floor rather than a figure.
    """
    return vendor_entry["base_monthly_cost"]


def vendor_has_unmodeled_fees(vendor_entry):
    return vendor_entry["base_monthly_cost"] is None


# "needs_verification" survives from the vendor draft that produced the entry.
# The add-vendor pipeline records per-class confidence and forces every
# medium/low claim to be named here with a stated issue; until this field
# existed the whole thing was discarded at merge time, so the catalog could
# not distinguish a rate read off a published table from one inferred by
# symmetry. An empty or absent list is not a claim that everything was
# verified — it means nothing was flagged, which for entries authored before
# this field simply means nobody recorded it either way.
def vendor_needs_verification(vendor_entry):
    return vendor_entry.get("needs_verification") or []


def vendor_has_uncertain_rates(vendor_entry):
    return bool(vendor_needs_verification(vendor_entry))


def validate_needs_verification(vendor_name, vendor, path):
    items = vendor.get("needs_verification")
    if items is None:
        return
    if not isinstance(items, list):
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: 'needs_verification' must be a JSON array, "
            f"got {type(items).__name__}."
        )
    for item in items:
        if not isinstance(item, dict):
            raise PricingCatalogError(
                f"Vendor {vendor_name!r} in {path}: every 'needs_verification' item must be a "
                f"JSON object with 'runner_class' and 'issue', got {type(item).__name__}."
            )
        for field in ("runner_class", "issue"):
            if field not in item:
                raise PricingCatalogError(
                    f"Vendor {vendor_name!r} in {path}: a 'needs_verification' item is missing {field!r}."
                )
        if not isinstance(item["issue"], str) or not item["issue"].strip():
            raise PricingCatalogError(
                f"Vendor {vendor_name!r} in {path}: 'needs_verification' issue must be a non-empty "
                f"string, got {item['issue']!r}."
            )
        runner_class = item["runner_class"]
        # null is how a concern about the vendor as a whole is recorded,
        # rather than one about a single runner class.
        if runner_class is None:
            continue
        if not isinstance(runner_class, str) or not runner_class.strip():
            raise PricingCatalogError(
                f"Vendor {vendor_name!r} in {path}: 'needs_verification' runner_class must be a "
                f"non-empty string or null, got {runner_class!r}."
            )


def validate_rate_table(vendor_name, rate_table, rate_field, path):
    if not isinstance(rate_table, dict):
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path} {rate_field!r} must be a JSON object, got {type(rate_table).__name__}."
        )
    if not rate_table:
        raise PricingCatalogError(f"Vendor {vendor_name!r} in {path} has an empty {rate_field!r} table.")

    for runner_class, rate in rate_table.items():
        if isinstance(rate, bool) or not isinstance(rate, (int, float)):
            raise PricingCatalogError(
                f"Vendor {vendor_name!r} in {path}: {rate_field} for {runner_class!r} must be a number, got {rate!r}."
            )
        if not math.isfinite(rate) or rate < 0:
            raise PricingCatalogError(
                f"Vendor {vendor_name!r} in {path}: {rate_field} for {runner_class!r} is {rate!r} "
                "(must be a finite, non-negative number)."
            )
    return rate_table


def validate_usd_per_credit(vendor_name, vendor, path):
    if "usd_per_credit" not in vendor:
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path} has pricing_model 'credit_based' "
            "and so must define 'usd_per_credit'."
        )
    usd_per_credit = vendor["usd_per_credit"]
    if isinstance(usd_per_credit, bool) or not isinstance(usd_per_credit, (int, float)):
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: 'usd_per_credit' must be a number, got {usd_per_credit!r}."
        )
    if not math.isfinite(usd_per_credit) or usd_per_credit <= 0:
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: 'usd_per_credit' is {usd_per_credit!r} "
            "(must be a finite, positive number)."
        )


def validate_runner_class_equivalents(vendor_name, equivalents, rate_table, rate_field, path):
    if not isinstance(equivalents, dict):
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: 'runner_class_equivalents' must be a JSON object, "
            f"got {type(equivalents).__name__}."
        )

    for runner_class, native_class in equivalents.items():
        if native_class is None:
            continue
        if not isinstance(native_class, str) or not native_class.strip():
            raise PricingCatalogError(
                f"Vendor {vendor_name!r} in {path}: 'runner_class_equivalents[{runner_class!r}]' must be a "
                f"non-empty string naming the vendor's own class, or null if the vendor has no equivalent. "
                f"Got {native_class!r}."
            )

    # The equivalence map and the rate table have to describe the same set of
    # runner classes. A class mapped to a native class but left out of the
    # rate table has no price; a priced class missing from the map has no
    # record of what it was priced against, and is indistinguishable from one
    # nobody has mapped yet.
    mapped_classes = {runner_class for runner_class, native in equivalents.items() if native is not None}
    priced_classes = set(rate_table)

    mapped_but_unpriced = sorted(mapped_classes - priced_classes)
    if mapped_but_unpriced:
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: runner class(es) {mapped_but_unpriced} appear in "
            f"'runner_class_equivalents' but have no entry in {rate_field!r}."
        )

    priced_but_unmapped = sorted(priced_classes - mapped_classes)
    if priced_but_unmapped:
        raise PricingCatalogError(
            f"Vendor {vendor_name!r} in {path}: runner class(es) {priced_but_unmapped} are priced in "
            f"{rate_field!r} but absent from 'runner_class_equivalents'. Add the vendor's own class name, "
            "or null if the vendor has no equivalent."
        )


# A runner-class name of the form "vendor:<id>" is not a real priceable
# class — it means a human confirmed that this label's jobs already run on
# a vendor already in this catalog, not on the vendor being audited. It
# exists so an unrecognized self-hosted-looking label can be resolved to
# "already on a known vendor" instead of forcing the only other choice
# today, "which GitHub-hosted class is this," which is the wrong question
# for a repo that isn't running on GitHub-hosted infrastructure for that
# class at all. See load_runner_label_aliases in pull_github_data.py.
VENDOR_ATTRIBUTION_PREFIX = "vendor:"


def is_vendor_attributed_runner_class(runner_class):
    return isinstance(runner_class, str) and runner_class.startswith(VENDOR_ATTRIBUTION_PREFIX)


def vendor_id_from_attribution(runner_class):
    return runner_class[len(VENDOR_ATTRIBUTION_PREFIX):]


def is_larger_runner_class(runner_class):
    """True for a sized runner class, e.g. 'linux-x64-16-core'.

    The distinction matters only for the public-repo free tier: GitHub gives
    away its standard hosted runners on public repositories but bills larger
    runners there at the same rate as anywhere else. classify_runner_labels
    names every sized class with a '-<n>-core' suffix and never gives a
    standard class one.
    """
    return isinstance(runner_class, str) and runner_class.endswith("-core")


def rate_table_for_repo_visibility(vendor_entry, rate_table, repo_visibility):
    """The rate table to bill against, given whether the repo is public.

    Vendors bill public repositories the same as private ones unless the
    catalog says otherwise, so this is the identity function for all but the
    vendor that declares a free tier. Returns the classes it zeroed, so the
    report can say why a line is $0 instead of printing an unexplained zero.
    """
    if repo_visibility != "public" or not vendor_entry.get("standard_runners_free_for_public_repos"):
        return rate_table, set()

    free_classes = {
        runner_class for runner_class in rate_table if not is_larger_runner_class(runner_class)
    }
    effective = {
        runner_class: (0 if runner_class in free_classes else rate)
        for runner_class, rate in rate_table.items()
    }
    return effective, free_classes


DOLLARS_PER_MINUTE_PRICING_MODELS = {"per_minute_by_runner_class", "self_hosted_compute_estimate"}


def get_vendor_entry(catalog, vendor):
    if not isinstance(catalog, dict) or not isinstance(catalog.get("vendors"), dict):
        raise PricingCatalogError("Catalog is missing a valid 'vendors' object — load it with load_pricing_catalog first.")
    vendors = catalog["vendors"]
    if vendor not in vendors:
        raise PricingCatalogError(f"No vendor {vendor!r} in pricing catalog. Known vendors: {sorted(vendors)}.")
    vendor_entry = vendors[vendor]
    if not isinstance(vendor_entry, dict):
        raise PricingCatalogError(f"Vendor {vendor!r} in pricing catalog is not a JSON object.")
    return vendor_entry


def get_vendor_rate_table(catalog, vendor):
    """Return a {runner_class: dollars-per-minute} table.

    Only valid for archetypes whose rates are already denominated in dollars
    per minute. A credit-based vendor's numbers are credits, not dollars, so
    returning them here would silently overstate its cost by several orders
    of magnitude — callers wanting to price any vendor should go through the
    replay layer instead.
    """
    vendor_entry = get_vendor_entry(catalog, vendor)
    pricing_model = vendor_entry.get("pricing_model")
    if pricing_model not in DOLLARS_PER_MINUTE_PRICING_MODELS:
        raise PricingCatalogError(
            f"Vendor {vendor!r} has pricing_model {pricing_model!r}, which is not priced in dollars per "
            f"minute, so it has no plain rate table. Expected one of {sorted(DOLLARS_PER_MINUTE_PRICING_MODELS)}."
        )
    if "rates" not in vendor_entry:
        raise PricingCatalogError(f"Vendor {vendor!r} in pricing catalog has no 'rates' table.")
    return vendor_entry["rates"]


def get_unavailable_runner_classes(catalog, vendor):
    """Runner classes this vendor was verified to have no equivalent for.

    These are the explicit nulls in 'runner_class_equivalents'. A class that
    is merely absent from that map is not returned here — it is unmapped, not
    unavailable, and must fail loudly at replay time instead of being quietly
    excluded from the vendor's total.
    """
    vendor_entry = get_vendor_entry(catalog, vendor)
    equivalents = vendor_entry.get("runner_class_equivalents") or {}
    return {runner_class for runner_class, native in equivalents.items() if native is None}
