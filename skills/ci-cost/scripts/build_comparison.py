"""Price a measured usage profile against every vendor in the catalog.

Emits facts as JSON, not a report. Every dollar figure here is computed
deterministically from a pinned catalog version and a measured usage profile,
so the numbers are reproducible; how they get explained to a particular team
is the `ci-cost` skill's job, not this script's.

That split is deliberate. Whether a vendor's missing macOS support matters at
all depends on whether the audited repo runs macOS jobs, and baking one
ranking policy in here would either bury that for repos where it's critical
or shout about it for repos where it's irrelevant. So this emits what is
true — totals, exclusions, coverage flags, failures — and makes no claim
about which vendor anyone should prefer.

Vendors are ordered cheapest-first for stable output. That ordering is NOT a
recommendation, because two different things make a total smaller than the
vendor really is: it cannot run part of the workload (`is_like_for_like`), or
it charges a fixed fee this catalog cannot state (`has_unmodeled_fees`). Any
consumer that ranks on `total_monthly_cost` without reading both will mislead.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

import compute_current_vendor_cost as current_vendor_cost
import load_pricing_catalog as lpc
import skill_paths
import replay_cross_vendor_cost as replay

DEFAULT_CATALOG_PATH = skill_paths.PRICING_CATALOG_PATH
DEFAULT_CURRENT_VENDOR = "github-actions"


class ComparisonError(RuntimeError):
    pass


def price_excluded_minutes_on_current_vendor(excluded_line_items, current_vendor_result):
    """What the classes a vendor can't run actually cost you today.

    Turns "excludes 320 macOS minutes" into a dollar figure, which is the
    only form in which the size of the gap is legible. Returns None when the
    current vendor has no rate for those classes either, rather than
    reporting a misleading 0.
    """
    if current_vendor_result is None:
        return None
    # rate_per_minute is already in dollars per minute for every archetype,
    # credit-based included, so it is read rather than re-derived from
    # cost/minutes — which would lose the rate of any class that happens to
    # have zero measured minutes and report None as if the rate were missing.
    rate_by_class = {item["runner_class"]: item["rate_per_minute"]
                     for item in current_vendor_result.line_items}
    total = 0.0
    for item in excluded_line_items:
        runner_class = item["runner_class"]
        if runner_class not in rate_by_class:
            return None
        total += item["monthly_minutes"] * rate_by_class[runner_class]
    return total


SHORT_SAMPLE_DAYS = 7.0


def measured_minutes_of(usage_profile):
    """Minutes actually observed, derived if the profile predates the field.

    A profile written before `measured_minutes` existed still carries
    per_class_minutes_sampled, so the basis is recoverable rather than lost —
    reporting null here would drop the backing for every figure in the report.
    """
    if usage_profile.get("measured_minutes") is not None:
        return usage_profile["measured_minutes"]
    sampled = usage_profile.get("per_class_minutes_sampled")
    return round(sum(sampled.values()), 2) if sampled else None


def extrapolation_factor_of(usage_profile):
    if usage_profile.get("extrapolation_factor") is not None:
        return usage_profile["extrapolation_factor"]
    sampled_days = usage_profile.get("sampled_days")
    return round(30.0 / sampled_days, 2) if sampled_days else None


def is_short_sample(usage_profile):
    """True when the sample is too narrow to carry a monthly claim quietly.

    Below a week, a single release, outage or quiet weekend moves the monthly
    figure substantially, and the extrapolation factor is large enough that
    the headline is mostly assumption. Computed here so the threshold is one
    number in one place rather than a judgement made per report.
    """
    sampled_days = usage_profile.get("sampled_days")
    return sampled_days is not None and sampled_days < SHORT_SAMPLE_DAYS


def has_no_measured_usage(usage_profile):
    """True when the sample found no billable runner minutes at all.

    Distinct from low_confidence, which means the history sampled was too
    short to extrapolate from. This means there was nothing to extrapolate:
    the repo has no Actions runs in the window, or none that consumed
    billable time. Without it, such a repo gets a full vendor table of $0.00
    — plus any vendor's fixed monthly fee, which is charged regardless of
    usage and so is the one non-zero row — and nothing anywhere says the
    audit measured nothing. That reads as a working comparison rather than
    an empty one.
    """
    return not any(
        minutes > 0 for minutes in usage_profile["per_class_minutes_monthly"].values()
    )


def build_vendor_record(result, current_vendor_result, current_vendor, vendor_entry=None):
    excluded = [
        {"runner_class": item["runner_class"], "monthly_minutes": item["monthly_minutes"]}
        for item in result.excluded_line_items
    ]
    record = {
        "vendor": result.vendor,
        "is_current_vendor": result.vendor == current_vendor,
        "pricing_model": result.pricing_model,
        "plan_tier": result.plan_tier,
        "snapshot_date": result.snapshot_date,
        "usage_monthly_cost": result.usage_monthly_cost,
        "base_monthly_cost": result.base_monthly_cost,
        "total_monthly_cost": result.total_monthly_cost,
        "has_unmodeled_fees": result.has_unmodeled_fees,
        "has_uncertain_rates": lpc.vendor_has_uncertain_rates(vendor_entry or {}),
        "is_like_for_like": result.is_like_for_like,
        "line_items": result.line_items,
        "excluded_line_items": excluded,
        "excluded_monthly_minutes": result.excluded_monthly_minutes,
    }
    if result.base_cost_note:
        record["base_cost_note"] = result.base_cost_note
    # The catalog's per-runner-class notes are where a rate's caveats live —
    # a beta tier whose price may move, a class matched to the nearest
    # available size rather than an exact one. Dropping them here left every
    # such caveat sitting in the catalog with nothing downstream able to
    # report it.
    if vendor_entry and vendor_entry.get("notes"):
        record["notes"] = vendor_entry["notes"]
    # Carried from the vendor draft: the specific claims whoever authored this
    # entry was not confident about. A vendor can be understated as well as
    # overstated by one — an uncertain `null` equivalent excludes minutes the
    # vendor may in fact be able to run.
    if vendor_entry and lpc.vendor_needs_verification(vendor_entry):
        record["needs_verification"] = lpc.vendor_needs_verification(vendor_entry)
    # An account-level minute allowance can't be attributed to one repo (see
    # the catalog note), so it is disclosed rather than subtracted.
    if vendor_entry and vendor_entry.get("included_minutes_note"):
        record["included_minutes_note"] = vendor_entry["included_minutes_note"]
    if excluded:
        record["excluded_cost_on_current_vendor"] = price_excluded_minutes_on_current_vendor(
            result.excluded_line_items, current_vendor_result
        )
    return record


def build_comparison(usage_profile, catalog, current_vendor=DEFAULT_CURRENT_VENDOR):
    # Validated up front and in one place: without this, a malformed profile
    # surfaces as a TypeError from deep inside the replay layer, or worse
    # prices non-numeric minutes into a nonsense total.
    try:
        current_vendor_cost.validate_usage_profile(usage_profile)
    except current_vendor_cost.UsageProfileParseError as e:
        raise ComparisonError(str(e)) from e

    vendors = sorted(catalog["vendors"])
    if current_vendor not in catalog["vendors"]:
        raise ComparisonError(
            f"Current vendor {current_vendor!r} is not in the pricing catalog. "
            f"Known vendors: {vendors}."
        )

    # Classes a human confirmed already run on a known vendor (see
    # split_vendor_attributed_minutes) aren't priced against ANY vendor here —
    # they belong to a vendor the audited repo is already on, not to whichever
    # vendor is being replayed. Stripping them before replay keeps that concept
    # out of the replay layer entirely, rather than reusing is_like_for_like
    # (which means "this vendor specifically can't run it") for a different
    # claim ("this usage is already attributed elsewhere").
    priceable_minutes, vendor_attributed_usage = current_vendor_cost.split_vendor_attributed_minutes(
        usage_profile["per_class_minutes_monthly"]
    )
    replay_usage_profile = dict(usage_profile)
    replay_usage_profile["per_class_minutes_monthly"] = priceable_minutes

    # The current vendor is priced through the same replay path as everyone
    # else, so its number can't drift from the ones it's compared against.
    priced = {}
    could_not_price = []
    for vendor in vendors:
        try:
            priced[vendor] = replay.replay_usage_for_vendor(replay_usage_profile, catalog, vendor)
        except replay.UnmappedRunnerClassError as e:
            could_not_price.append({
                "vendor": vendor,
                "reason": "unmapped_runner_class",
                "missing_runner_classes": sorted(e.missing_classes),
                "detail": str(e),
            })
        except replay.UnsupportedPricingModelError as e:
            could_not_price.append({
                "vendor": vendor,
                "reason": "unsupported_pricing_model",
                "missing_runner_classes": [],
                "detail": str(e),
            })

    if current_vendor not in priced:
        failure = next(f for f in could_not_price if f["vendor"] == current_vendor)
        raise ComparisonError(
            f"Could not price the current vendor {current_vendor!r}, so there is nothing to "
            f"compare against: {failure['detail']}"
        )

    current_result = priced[current_vendor]
    records = [
        build_vendor_record(
            result, current_result, current_vendor, vendor_entry=catalog["vendors"][result.vendor]
        )
        for result in priced.values()
    ]
    records.sort(key=lambda r: (r["total_monthly_cost"], r["vendor"]))

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "catalog_version": catalog["catalog_version"],
        "catalog_disclaimer": catalog["disclaimer"],
        "repo": f"{usage_profile['owner']}/{usage_profile['repo']}",
        "current_vendor": current_vendor,
        "current_vendor_monthly_cost": current_result.total_monthly_cost,
        "usage": {
            "per_class_minutes_monthly": dict(usage_profile["per_class_minutes_monthly"]),
            "low_confidence": bool(usage_profile.get("low_confidence")),
            "no_measured_usage": has_no_measured_usage(usage_profile),
            # The basis every monthly figure below rests on. measured_minutes
            # is observed; monthly minutes and therefore every dollar are that
            # number times extrapolation_factor. Reported together so a claim
            # and its backing cannot be separated downstream.
            "sampled_days": usage_profile.get("sampled_days"),
            "measured_minutes": measured_minutes_of(usage_profile),
            "extrapolation_factor": extrapolation_factor_of(usage_profile),
            "short_sample": is_short_sample(usage_profile),
            "sampled_run_count": usage_profile.get("sampled_run_count"),
            "sampled_job_count": usage_profile.get("sampled_job_count"),
            "repo_visibility": usage_profile.get("repo_visibility"),
        },
        "vendors": records,
        "vendor_attributed_usage": vendor_attributed_usage,
        "could_not_price": could_not_price,
        "ordering_note": (
            "vendors are ordered by total_monthly_cost for stable output, which is not a "
            "ranking. Two kinds of vendor sort high on a total that understates them: one "
            "that cannot run part of the workload (is_like_for_like false), and one with a "
            "fixed fee this catalog cannot price (has_unmodeled_fees true, base_monthly_cost "
            "null). Read both flags before comparing any two totals."
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Price a usage profile against every vendor in the catalog and emit the comparison as JSON."
    )
    parser.add_argument("usage_profile", help="Path to a usage profile JSON file (see pull_github_data.py --output).")
    parser.add_argument("--pricing-catalog", default=DEFAULT_CATALOG_PATH)
    parser.add_argument("--current-vendor", default=DEFAULT_CURRENT_VENDOR)
    parser.add_argument("--output", help="Path to write the comparison JSON to. Prints to stdout either way.")
    args = parser.parse_args(argv)

    try:
        with open(args.usage_profile) as f:
            usage_profile = json.load(f)
        catalog = lpc.load_pricing_catalog(args.pricing_catalog)
        comparison = build_comparison(usage_profile, catalog, args.current_vendor)
    except (OSError, json.JSONDecodeError, lpc.PricingCatalogError, ComparisonError) as e:
        print(f"ci-cost: {e}", file=sys.stderr)
        sys.exit(1)

    rendered = json.dumps(comparison, indent=2)
    if args.output:
        try:
            output_dir = os.path.dirname(os.path.abspath(args.output))
            os.makedirs(output_dir, exist_ok=True)
            with open(args.output, "w") as f:
                f.write(rendered + "\n")
        except OSError as e:
            print(f"ci-cost: failed to write {args.output}: {e}", file=sys.stderr)
            sys.exit(1)
    print(rendered)


if __name__ == "__main__":
    main()
