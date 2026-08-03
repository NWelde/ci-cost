import argparse
import json
import math
import os
import re
import sys
from datetime import datetime, timezone

# The "Verified rate table" section under a vendor's heading in
# references/pricing-data.md must look like:
#
#   ## github-actions
#   ...
#   ### Verified rate table
#
#   | Runner class | Rate ($/min) |
#   | --- | --- |
#   | linux-x64-default | 0.006 |
#
# Runner class values must match pull_github_data.py's classify_runner_labels
# output exactly (e.g. linux-x64-default, linux-arm64, windows-x64, macos).

ASSUMED_LINUX_X64_DEFAULT_RATE_NOTE = (
    "linux-x64-default is billed by GitHub as either actions_linux_slim "
    "($0.002/min) or actions_linux ($0.006/min), and nothing in the job "
    "data says which. This report assumes the higher/standard rate so the "
    "total is never understated — treat this line as an upper bound, not a "
    "confirmed number."
)


class PricingDataParseError(RuntimeError):
    pass


class MissingRateForRunnerClassError(RuntimeError):
    def __init__(self, missing_classes, vendor):
        super().__init__(
            f"No verified rate for runner class(es) {sorted(missing_classes)!r} "
            f"in vendor {vendor!r}'s rate table. Add them to the 'Verified rate "
            f"table' section in references/pricing-data.md before computing cost."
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


def load_usage_profile(path):
    with open(path) as f:
        return json.load(f)


def extract_catalog_generated_date(pricing_data_markdown):
    match = re.search(r"^Generated:\s*(\S+)", pricing_data_markdown, re.MULTILINE)
    if not match:
        raise PricingDataParseError("No 'Generated: <date>' line found in pricing data markdown.")
    return match.group(1)


def extract_vendor_section(pricing_data_markdown, vendor):
    sections = re.split(r"^## (.+)$", pricing_data_markdown, flags=re.MULTILINE)
    for heading, body in zip(sections[1::2], sections[2::2]):
        if heading.strip() == vendor:
            return body
    raise PricingDataParseError(f"No section for vendor {vendor!r} found in pricing data markdown.")


VERIFIED_RATE_TABLE_HEADING = re.compile(r"^### Verified rate table\s*$", re.MULTILINE)
NEXT_HEADING = re.compile(r"^### ", re.MULTILINE)
TABLE_SEPARATOR_ROW = re.compile(r"^\|[\s:|-]+\|$")


def extract_verified_rate_table(vendor_section, vendor):
    headings = list(VERIFIED_RATE_TABLE_HEADING.finditer(vendor_section))
    if not headings:
        raise PricingDataParseError(f"No 'Verified rate table' section found for vendor {vendor!r}.")
    if len(headings) > 1:
        raise PricingDataParseError(
            f"Vendor {vendor!r} has {len(headings)} 'Verified rate table' headings — expected exactly one."
        )

    after_heading = vendor_section[headings[0].end():]
    next_heading = NEXT_HEADING.search(after_heading)
    table_block = after_heading[:next_heading.start()] if next_heading else after_heading

    table_lines = []
    in_table = False
    for line in table_block.splitlines():
        stripped = line.strip()
        if stripped.startswith("|"):
            table_lines.append(stripped)
            in_table = True
        elif in_table:
            break  # first non-pipe line after the table started ends it

    if len(table_lines) < 2:
        raise PricingDataParseError(
            f"Vendor {vendor!r}'s 'Verified rate table' has no data rows — it's still a TODO placeholder."
        )

    header, separator, *data_rows = table_lines
    if not TABLE_SEPARATOR_ROW.match(separator):
        raise PricingDataParseError(
            f"Vendor {vendor!r}'s 'Verified rate table' is missing its header separator row (e.g. '| --- | --- |')."
        )
    if not data_rows:
        raise PricingDataParseError(
            f"Vendor {vendor!r}'s 'Verified rate table' has no data rows — it's still a TODO placeholder."
        )

    rate_table = {}
    for row in data_rows:
        cells = [c.strip() for c in row.strip("|").split("|")]
        if len(cells) != 2:
            raise PricingDataParseError(f"Malformed rate table row for vendor {vendor!r}: {row!r}")
        runner_class, rate_str = cells
        rate_table[runner_class] = parse_rate(runner_class, rate_str, vendor)

    return rate_table


def parse_rate(runner_class, rate_str, vendor):
    try:
        rate = float(rate_str)
    except ValueError as e:
        raise PricingDataParseError(f"Non-numeric rate for {runner_class!r} in vendor {vendor!r}: {rate_str!r}") from e
    if not math.isfinite(rate) or rate < 0:
        raise PricingDataParseError(
            f"Invalid rate for {runner_class!r} in vendor {vendor!r}: {rate_str!r} "
            "(must be a finite, non-negative number)"
        )
    return rate


def load_verified_rate_table(pricing_data_path, vendor):
    with open(pricing_data_path) as f:
        markdown = f.read()
    generated_date = extract_catalog_generated_date(markdown)
    vendor_section = extract_vendor_section(markdown, vendor)
    rate_table = extract_verified_rate_table(vendor_section, vendor)
    return rate_table, generated_date


def compute_current_vendor_cost(usage_profile, rate_table, vendor):
    per_class_minutes = usage_profile["per_class_minutes_monthly"]
    missing_classes = set(per_class_minutes) - set(rate_table)
    if missing_classes:
        raise MissingRateForRunnerClassError(missing_classes, vendor)

    line_items = [
        {
            "runner_class": runner_class,
            "monthly_minutes": minutes,
            "rate_per_minute": rate_table[runner_class],
            "monthly_cost": minutes * rate_table[runner_class],
        }
        for runner_class, minutes in sorted(per_class_minutes.items())
    ]
    total_monthly_cost = sum(item["monthly_cost"] for item in line_items)
    return line_items, total_monthly_cost


def render_cost_report(usage_profile, line_items, total_monthly_cost, vendor, catalog_generated_date):
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    lines = [
        "# ci-cost report",
        "",
        f"Generated: {generated_at}",
        f"Vendor: {vendor}",
        f"Repo: {usage_profile['owner']}/{usage_profile['repo']}",
        f"Pricing catalog snapshot: {catalog_generated_date} — verify against the "
        "vendor's current pricing page before acting on these numbers.",
        "",
    ]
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
    lines.append(f"**Total estimated monthly cost: ${total_monthly_cost:.2f}**")
    lines.append("")

    if any(item["runner_class"] == "linux-x64-default" for item in line_items):
        lines.append(ASSUMED_LINUX_X64_DEFAULT_RATE_NOTE)
        lines.append("")

    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compute current-vendor CI cost from a usage profile and verified rates.")
    parser.add_argument("usage_profile", help="Path to a usage profile JSON file (see pull_github_data.py --output).")
    parser.add_argument(
        "--pricing-data",
        default="references/pricing-data.md",
        help="Path to the pricing data markdown containing the vendor's Verified rate table.",
    )
    parser.add_argument("--vendor", default="github-actions", help="Vendor section name to read rates from.")
    parser.add_argument("--output", default="ci-cost-report.md", help="Path to write the cost report to.")
    args = parser.parse_args(argv)

    try:
        usage_profile = load_usage_profile(args.usage_profile)
        validate_usage_profile(usage_profile)
        rate_table, catalog_generated_date = load_verified_rate_table(args.pricing_data, args.vendor)
        line_items, total_monthly_cost = compute_current_vendor_cost(usage_profile, rate_table, args.vendor)
        report = render_cost_report(usage_profile, line_items, total_monthly_cost, args.vendor, catalog_generated_date)
    except (OSError, json.JSONDecodeError, PricingDataParseError, MissingRateForRunnerClassError, UsageProfileParseError) as e:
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
