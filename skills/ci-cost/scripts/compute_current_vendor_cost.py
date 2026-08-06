import argparse
import json
import math
import os
import sys
from datetime import datetime, timezone

import load_pricing_catalog as lpc
import skill_paths

ASSUMED_LINUX_X64_DEFAULT_RATE_NOTE = (
    "linux-x64-default is billed by GitHub as either actions_linux_slim "
    "($0.002/min) or actions_linux ($0.006/min), and nothing in the job "
    "data says which. This report assumes the higher/standard rate so the "
    "total is never understated — treat this line as an upper bound, not a "
    "confirmed number."
)


class MissingRateForRunnerClassError(RuntimeError):
    def __init__(self, missing_classes, vendor):
        super().__init__(
            f"No verified rate for runner class(es) {sorted(missing_classes)!r} "
            f"in vendor {vendor!r}'s rate table. Add them to "
            f"skills/ci-cost/references/pricing-catalog.json before computing cost."
        )
        self.missing_classes = missing_classes


class UsageProfileParseError(RuntimeError):
    pass


REQUIRED_USAGE_PROFILE_FIELDS = ("owner", "repo", "per_class_minutes_monthly")


def validate_usage_profile(usage_profile):
    if not isinstance(usage_profile, dict):
        raise UsageProfileParseError(f"Usage profile must be a JSON object, got {type(usage_profile).__name__}.")
    missing = [field for field in REQUIRED_USAGE_PROFILE_FIELDS if field not in usage_profile]
    if missing:
        raise UsageProfileParseError(f"Usage profile is missing required field(s): {', '.join(missing)}.")

    per_class_minutes = usage_profile["per_class_minutes_monthly"]
    if not isinstance(per_class_minutes, dict):
        raise UsageProfileParseError(
            f"Usage profile 'per_class_minutes_monthly' must be a JSON object, got {type(per_class_minutes).__name__}."
        )
    for runner_class, minutes in per_class_minutes.items():
        if isinstance(minutes, bool) or not isinstance(minutes, (int, float)):
            raise UsageProfileParseError(
                f"Usage profile 'per_class_minutes_monthly[{runner_class!r}]' must be a number, got {minutes!r}."
            )
        if not math.isfinite(minutes) or minutes < 0:
            raise UsageProfileParseError(
                f"Usage profile 'per_class_minutes_monthly[{runner_class!r}]' is {minutes!r} "
                "(must be a finite, non-negative number)."
            )


def load_usage_profile(path):
    with open(path) as f:
        return json.load(f)


def load_vendor_pricing(pricing_catalog_path, vendor):
    catalog = lpc.load_pricing_catalog(pricing_catalog_path)
    rate_table = lpc.get_vendor_rate_table(catalog, vendor)
    vendor_entry = catalog["vendors"][vendor]
    return rate_table, vendor_entry["snapshot_date"], catalog["catalog_version"], vendor_entry


def split_vendor_attributed_minutes(per_class_minutes):
    """Pull out classes a human confirmed already run on a known vendor.

    A 'vendor:<id>' pseudo-class (see pull_github_data.load_runner_label_aliases)
    is not something the audited vendor's rate table could ever price — it is
    a record that this usage belongs to a different vendor entirely. Treating
    it like an ordinary unmatched class would raise MissingRateForRunnerClassError,
    which is the wrong failure: nothing is missing from the catalog, the usage
    is just attributed elsewhere. Returns (priceable_minutes, vendor_attributed)
    where vendor_attributed is a list of {runner_class, monthly_minutes,
    attributed_vendor} for disclosure.
    """
    priceable = {}
    vendor_attributed = []
    for runner_class, minutes in per_class_minutes.items():
        if lpc.is_vendor_attributed_runner_class(runner_class):
            vendor_attributed.append({
                "runner_class": runner_class,
                "monthly_minutes": minutes,
                "attributed_vendor": lpc.vendor_id_from_attribution(runner_class),
            })
        else:
            priceable[runner_class] = minutes
    return priceable, vendor_attributed


def compute_current_vendor_cost(
    usage_profile, rate_table, vendor, base_monthly_cost=0, vendor_entry=None
):
    per_class_minutes, vendor_attributed = split_vendor_attributed_minutes(
        usage_profile["per_class_minutes_monthly"]
    )
    missing_classes = set(per_class_minutes) - set(rate_table)
    if missing_classes:
        raise MissingRateForRunnerClassError(missing_classes, vendor)

    rate_table, free_classes = lpc.rate_table_for_repo_visibility(
        vendor_entry or {}, rate_table, usage_profile.get("repo_visibility")
    )

    line_items = []
    for runner_class, minutes in sorted(per_class_minutes.items()):
        item = {
            "runner_class": runner_class,
            "monthly_minutes": minutes,
            "rate_per_minute": rate_table[runner_class],
            "monthly_cost": minutes * rate_table[runner_class],
        }
        if runner_class in free_classes:
            item["free_on_public_repo"] = True
        line_items.append(item)
    # A None base fee means one exists and can't be priced (see
    # load_pricing_catalog.vendor_base_monthly_cost). It contributes nothing
    # to the total, which the report then has to present as a floor.
    usage_monthly_cost = sum(item["monthly_cost"] for item in line_items)
    total_monthly_cost = usage_monthly_cost + (base_monthly_cost or 0)
    return line_items, total_monthly_cost, vendor_attributed


def render_cost_report(
    usage_profile, line_items, total_monthly_cost, vendor, catalog_snapshot_date, catalog_version,
    vendor_attributed=None, base_monthly_cost=0, base_cost_note=None,
    included_minutes_note=None,
):
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    lines = [
        "# ci-cost report",
        "",
        f"Generated: {generated_at}",
        f"Vendor: {vendor}",
        f"Repo: {usage_profile['owner']}/{usage_profile['repo']}",
        f"Pricing catalog version: {catalog_version}, snapshot: {catalog_snapshot_date} — "
        "verify against the vendor's current pricing page before acting on these numbers.",
        "",
    ]
    if not any(item["monthly_minutes"] > 0 for item in line_items):
        lines.append(
            "**No measured usage.** This audit found no billable runner minutes for "
            "this repository in the sampled window — there were no workflow runs, or "
            "none that consumed billable time. The figures below are what the rate "
            "tables produce for zero usage, not a measurement of this repository's "
            "CI spend. Check that the repository runs GitHub Actions and that the "
            "window is wide enough to contain some of its runs."
        )
        lines.append("")

    if usage_profile.get("low_confidence"):
        lines.append(
            "**Low confidence:** this usage profile is based on limited observed "
            "history — treat the numbers below as a rough estimate, not a "
            "reliable monthly figure."
        )
        lines.append("")

    lines.append("| Runner class | Monthly minutes | Rate ($/min) | Monthly cost |")
    lines.append("| --- | --- | --- | --- |")
    for item in line_items:
        lines.append(
            f"| {item['runner_class']} | {item['monthly_minutes']:.2f} | "
            f"${item['rate_per_minute']:.4f} | ${item['monthly_cost']:.4f} |"
        )
    lines.append("")

    # Without this, a public repo's report is a table of $0.0000 rows with
    # nothing saying why, which reads as a broken audit rather than a free one.
    if any(item.get("free_on_public_repo") for item in line_items):
        lines.append(
            f"Rows priced at $0.0000 are standard hosted runners, which {vendor} does not "
            f"charge for on public repositories. This repository is public. Larger (sized) "
            f"runners are billed on public repositories at their usual rate."
        )
        lines.append("")
    if base_monthly_cost:
        usage_monthly_cost = total_monthly_cost - base_monthly_cost
        lines.append(f"Usage: ${usage_monthly_cost:.2f}/mo")
        lines.append("")
        lines.append(f"Fixed monthly fee: ${base_monthly_cost:.2f}/mo — {vendor}'s plan charges "
                     "this regardless of usage.")
        lines.append("")
    lines.append(f"**Total estimated monthly cost: ${total_monthly_cost:.2f}**")
    lines.append("")
    if base_monthly_cost is None:
        lines.append(
            f"**This total covers usage only.** {vendor} also charges a fixed fee that this "
            f"catalog cannot state as a single number: {base_cost_note} Treat the total above "
            "as a floor, not a figure, and price the fee against your own situation."
        )
        lines.append("")

    if any(item["runner_class"] == "linux-x64-default" for item in line_items):
        lines.append(ASSUMED_LINUX_X64_DEFAULT_RATE_NOTE)
        lines.append("")

    if included_minutes_note:
        lines.append(f"**Included minutes:** {included_minutes_note}")
        lines.append("")

    if vendor_attributed:
        lines.append("**Excluded — already attributed to another vendor:**")
        lines.append("")
        lines.append("| Runner class | Monthly minutes | Attributed vendor |")
        lines.append("| --- | --- | --- |")
        for item in vendor_attributed:
            lines.append(
                f"| {item['runner_class']} | {item['monthly_minutes']:.2f} | {item['attributed_vendor']} |"
            )
        lines.append("")
        lines.append(
            "A human confirmed these labels already run on the named vendor's own "
            "infrastructure, not on the vendor audited above, so they are excluded "
            "from the total rather than priced against it. ci-cost does not yet "
            "price this usage against its actual vendor directly."
        )
        lines.append("")

    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compute current-vendor CI cost from a usage profile and the pricing catalog.")
    parser.add_argument("usage_profile", help="Path to a usage profile JSON file (see pull_github_data.py --output).")
    parser.add_argument(
        "--pricing-catalog",
        default=skill_paths.PRICING_CATALOG_PATH,
        help="Path to the versioned pricing catalog (see load_pricing_catalog.py).",
    )
    parser.add_argument("--vendor", default="github-actions", help="Vendor to read rates for.")
    parser.add_argument("--output", default="ci-cost-report.md", help="Path to write the cost report to.")
    args = parser.parse_args(argv)

    try:
        usage_profile = load_usage_profile(args.usage_profile)
        validate_usage_profile(usage_profile)
        rate_table, catalog_snapshot_date, catalog_version, vendor_entry = load_vendor_pricing(
            args.pricing_catalog, args.vendor
        )
        base_monthly_cost = lpc.vendor_base_monthly_cost(vendor_entry)
        line_items, total_monthly_cost, vendor_attributed = compute_current_vendor_cost(
            usage_profile, rate_table, args.vendor,
            base_monthly_cost=base_monthly_cost, vendor_entry=vendor_entry,
        )
        report = render_cost_report(
            usage_profile, line_items, total_monthly_cost, args.vendor, catalog_snapshot_date, catalog_version,
            vendor_attributed=vendor_attributed,
            base_monthly_cost=base_monthly_cost,
            base_cost_note=vendor_entry.get("base_cost_note"),
            included_minutes_note=vendor_entry.get("included_minutes_note"),
        )
    except (OSError, json.JSONDecodeError, lpc.PricingCatalogError, MissingRateForRunnerClassError, UsageProfileParseError) as e:
        print(f"ci-cost: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, "w") as f:
            f.write(report)
    except OSError as e:
        print(f"ci-cost: failed to write report to {args.output}: {e}", file=sys.stderr)
        sys.exit(1)

    print(report)


if __name__ == "__main__":
    main()
