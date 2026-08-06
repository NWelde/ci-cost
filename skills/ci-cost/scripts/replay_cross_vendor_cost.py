"""Replay a measured usage profile through other vendors' pricing mechanics.

The usage profile is measured once, from the audited repo's real run history.
Every vendor is then priced from that same profile, so the comparison varies
only by pricing model, never by workload.

Vendors don't share a pricing shape, so each archetype gets its own pure
function over (usage profile, vendor entry). No network access, no LLM: given
a pinned catalog version and a usage profile, the output is reproducible.
"""

import load_pricing_catalog as lpc


class UnmappedRunnerClassError(RuntimeError):
    """A runner class the audited repo uses that a vendor has no entry for.

    Deliberately distinct from a class the vendor was verified not to offer,
    which is recorded as an explicit null in 'runner_class_equivalents' and
    is excluded from the total instead. Silently treating an unmapped class
    as unavailable would drop those minutes and understate the vendor.
    """

    def __init__(self, missing_classes, vendor):
        super().__init__(
            f"Vendor {vendor!r} has no pricing entry for runner class(es) "
            f"{sorted(missing_classes)!r}. Add them to skills/ci-cost/references/pricing-catalog.json, "
            f"or map them to null there if {vendor!r} has no equivalent."
        )
        self.missing_classes = missing_classes
        self.vendor = vendor


class UnsupportedPricingModelError(RuntimeError):
    def __init__(self, pricing_model, vendor):
        super().__init__(
            f"Vendor {vendor!r} has pricing_model {pricing_model!r}, which the replay "
            f"layer cannot model. Supported: {sorted(REPLAY_FUNCTION_BY_PRICING_MODEL)}."
        )
        self.pricing_model = pricing_model
        self.vendor = vendor


class VendorCostResult:
    """One vendor's modeled cost, plus what it could not run or price.

    excluded_line_items is not a footnote. A vendor that can't run part of
    the workload looks cheap for the wrong reason, so the total and the
    exclusions have to travel together and be reported together.

    has_unmodeled_fees is the same hazard from the other direction: a vendor
    with a real fixed fee this catalog can't state also looks cheap for a
    reason the total doesn't show. Both flags have to be read before any
    vendor here is called cheaper than another.
    """

    def __init__(
        self, vendor, pricing_model, line_items, excluded_line_items, plan_tier, snapshot_date,
        base_monthly_cost=0, base_cost_note=None,
    ):
        self.vendor = vendor
        self.pricing_model = pricing_model
        self.line_items = line_items
        self.excluded_line_items = excluded_line_items
        self.plan_tier = plan_tier
        self.snapshot_date = snapshot_date
        self.base_monthly_cost = base_monthly_cost
        self.base_cost_note = base_cost_note

    @property
    def usage_monthly_cost(self):
        """What the measured minutes cost, before any fixed fee."""
        return sum(item["monthly_cost"] for item in self.line_items)

    @property
    def total_monthly_cost(self):
        """What the vendor costs per month: usage plus its fixed fee.

        A vendor whose fee can't be priced (has_unmodeled_fees) contributes
        nothing here, so its total is the usage leg alone — a floor, not a
        figure. Sorting on this field is therefore still not a ranking, for
        the same reason is_like_for_like exists.
        """
        return self.usage_monthly_cost + (self.base_monthly_cost or 0)

    @property
    def has_unmodeled_fees(self):
        return self.base_monthly_cost is None

    @property
    def excluded_monthly_minutes(self):
        return sum(item["monthly_minutes"] for item in self.excluded_line_items)

    @property
    def is_like_for_like(self):
        """True when the vendor can run the entire measured workload.

        When False, total_monthly_cost prices only part of the workload and
        must never be compared head-to-head against a vendor that can run
        all of it.
        """
        return not self.excluded_line_items


def split_usage_by_vendor_availability(usage_profile, vendor_entry, rate_table, vendor):
    """Partition the measured usage into what this vendor can and cannot run.

    Three cases, and the difference between the last two is the whole point:
    priced (charge it), verified-unavailable (exclude and disclose), and
    unmapped (raise — nobody has checked this one yet).
    """
    per_class_minutes = usage_profile["per_class_minutes_monthly"]
    equivalents = vendor_entry.get("runner_class_equivalents") or {}
    unavailable_classes = {runner_class for runner_class, native in equivalents.items() if native is None}

    priced = {}
    excluded = {}
    unmapped = set()

    for runner_class, minutes in per_class_minutes.items():
        if runner_class in rate_table:
            priced[runner_class] = minutes
        elif runner_class in unavailable_classes:
            excluded[runner_class] = minutes
        else:
            unmapped.add(runner_class)

    if unmapped:
        raise UnmappedRunnerClassError(unmapped, vendor)

    excluded_line_items = [
        {"runner_class": runner_class, "monthly_minutes": minutes}
        for runner_class, minutes in sorted(excluded.items())
    ]
    return priced, excluded_line_items


def replay_per_minute_by_runner_class(usage_profile, vendor_entry, vendor):
    # Availability is split on the catalog's own rate table: whether a class
    # is free on this repo has no bearing on whether the vendor offers it.
    rate_table = vendor_entry["rates"]
    priced, excluded_line_items = split_usage_by_vendor_availability(
        usage_profile, vendor_entry, rate_table, vendor
    )
    rate_table, free_classes = lpc.rate_table_for_repo_visibility(
        vendor_entry, rate_table, usage_profile.get("repo_visibility")
    )

    line_items = []
    for runner_class, minutes in sorted(priced.items()):
        item = {
            "runner_class": runner_class,
            "monthly_minutes": minutes,
            "rate_per_minute": rate_table[runner_class],
            "monthly_cost": minutes * rate_table[runner_class],
        }
        if runner_class in free_classes:
            item["free_on_public_repo"] = True
        line_items.append(item)
    return line_items, excluded_line_items


def replay_credit_based(usage_profile, vendor_entry, vendor):
    credits_per_minute = vendor_entry["credits_per_minute"]
    usd_per_credit = vendor_entry["usd_per_credit"]
    priced, excluded_line_items = split_usage_by_vendor_availability(
        usage_profile, vendor_entry, credits_per_minute, vendor
    )

    # The credit subtotal is kept so the report can show the basis rather
    # than an unexplained dollar figure — credits are how the vendor's own
    # invoice reads.
    line_items = []
    for runner_class, minutes in sorted(priced.items()):
        credits = minutes * credits_per_minute[runner_class]
        line_items.append(
            {
                "runner_class": runner_class,
                "monthly_minutes": minutes,
                "credits_per_minute": credits_per_minute[runner_class],
                "monthly_credits": credits,
                "rate_per_minute": credits_per_minute[runner_class] * usd_per_credit,
                "monthly_cost": credits * usd_per_credit,
            }
        )
    return line_items, excluded_line_items


REPLAY_FUNCTION_BY_PRICING_MODEL = {
    "per_minute_by_runner_class": replay_per_minute_by_runner_class,
    "credit_based": replay_credit_based,
    "self_hosted_compute_estimate": replay_per_minute_by_runner_class,
}


def replay_usage_for_vendor(usage_profile, catalog, vendor):
    vendor_entry = lpc.get_vendor_entry(catalog, vendor)
    pricing_model = vendor_entry.get("pricing_model")

    replay = REPLAY_FUNCTION_BY_PRICING_MODEL.get(pricing_model)
    if replay is None:
        raise UnsupportedPricingModelError(pricing_model, vendor)

    line_items, excluded_line_items = replay(usage_profile, vendor_entry, vendor)
    return VendorCostResult(
        vendor=vendor,
        pricing_model=pricing_model,
        line_items=line_items,
        excluded_line_items=excluded_line_items,
        plan_tier=vendor_entry["plan_tier"],
        snapshot_date=vendor_entry["snapshot_date"],
        base_monthly_cost=lpc.vendor_base_monthly_cost(vendor_entry),
        base_cost_note=vendor_entry.get("base_cost_note"),
    )


def replay_usage_for_all_vendors(usage_profile, catalog, vendors=None):
    """Price the usage profile against every vendor in the catalog.

    Returns results sorted cheapest first. Vendors that cannot run the whole
    workload, and vendors whose fixed fee could not be priced, both sort among
    the rest on a total that understates them, so callers must read
    is_like_for_like and has_unmodeled_fees before presenting any of these as
    a comparison.
    """
    if vendors is None:
        vendors = sorted(catalog["vendors"])
    results = [replay_usage_for_vendor(usage_profile, catalog, vendor) for vendor in vendors]
    return sorted(results, key=lambda result: result.total_monthly_cost)
