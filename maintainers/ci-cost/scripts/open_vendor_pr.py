"""Merge a validated vendor draft into the pricing catalog and open a PR.

The draft is written by the add-vendor skill; this script is the deterministic
half. It re-validates the draft, merges `proposed_entry` into
`skills/ci-cost/references/pricing-catalog.json`, re-validates the resulting catalog, then
puts it on a branch and opens a pull request.

The review gate is the PR, not this script. Everything the maintainer needs
in order to check a rate — the line it was quoted from, why that class was
matched, and what the drafter was unsure about — goes into the PR body, so
approving the diff means approving the evidence rather than the number alone.

The catalog is read and rewritten as JSON, so any hand formatting in the file
is normalized to two-space indent. Nothing else about it is touched: existing
vendors are left byte-identical in content, and `catalog_version` is never
bumped automatically, since what a version bump means is the maintainer's call.
"""

import argparse
import json
import os
import subprocess
import sys

import os
import sys

# The skill's modules are the source of truth for catalog schema and pricing
# maths; maintainer tooling reuses them rather than keeping a second copy that
# could drift.
_SKILL_SCRIPTS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
    "skills", "ci-cost", "scripts",
)
if _SKILL_SCRIPTS not in sys.path:
    sys.path.insert(0, _SKILL_SCRIPTS)

import load_pricing_catalog as lpc
import validate_vendor_draft as vvd

DEFAULT_CATALOG_PATH = os.path.join(
    os.path.dirname(_SKILL_SCRIPTS), "references", "pricing-catalog.json"
)
CONFIDENCE_ORDER = {"low": 0, "medium": 1, "high": 2}


class VendorPrError(RuntimeError):
    pass


def merge_draft_into_catalog(catalog, draft, replace=False):
    """Return a new catalog with the draft's vendor entry added.

    Does not mutate the catalog passed in — the caller still needs the
    original if anything downstream fails.
    """
    vendor = draft["vendor"]
    vendors = catalog.get("vendors")
    if not isinstance(vendors, dict):
        raise VendorPrError("Catalog has no 'vendors' object — load it with load_pricing_catalog first.")
    if vendor in vendors and not replace:
        raise VendorPrError(
            f"Vendor {vendor!r} is already in the catalog. Pass --replace to re-snapshot it, "
            "which will overwrite its existing rates."
        )

    merged = dict(catalog)
    merged["vendors"] = dict(vendors)
    entry = dict(draft["proposed_entry"])

    # The draft's uncertainty travels with the entry. Dropping it here — which
    # is what used to happen — meant the validator could enforce that every
    # medium/low-confidence claim was named in needs_verification, and then
    # none of that reached an audit: the catalog could not tell a rate read
    # off a published table from one inferred by symmetry.
    if draft.get("needs_verification"):
        entry["needs_verification"] = draft["needs_verification"]

    merged["vendors"][vendor] = entry
    return merged


def write_catalog(catalog, path):
    with open(path, "w") as f:
        json.dump(catalog, f, indent=2)
        f.write("\n")


def summarize_draft_for_pr(draft):
    """Build the PR body: what is being claimed, and what backs it up."""
    vendor = draft["vendor"]
    entry = draft["proposed_entry"]
    rate_field = lpc.RATE_FIELD_BY_PRICING_MODEL[entry["pricing_model"]]
    equivalents = entry.get("runner_class_equivalents") or {}
    evidence = draft["evidence"]

    lines = [
        f"Adds `{vendor}` to `skills/ci-cost/references/pricing-catalog.json`.",
        "",
        "**This is a proposal, not a verified fact.** Every rate below was read off a "
        "scraped pricing page by an LLM. Check them against the live page before merging — "
        "once merged, these numbers are what every cost comparison is computed from.",
        "",
        f"- Pricing model: `{entry['pricing_model']}`",
        f"- Plan tier: {entry['plan_tier']}",
        f"- Snapshot date: `{entry['snapshot_date']}`",
        f"- Source: {entry['source_url']}",
        "",
        "## Proposed rates",
        "",
        f"| Runner class | {rate_field} | Mapped to | Confidence | Quoted from the page |",
        "| --- | --- | --- | --- | --- |",
    ]

    priced = sorted(
        entry[rate_field],
        key=lambda c: (CONFIDENCE_ORDER.get(evidence[c]["confidence"], 3), c),
    )
    for runner_class in priced:
        ev = evidence[runner_class]
        quote = ev["source_quote"].replace("|", "\\|")
        lines.append(
            f"| `{runner_class}` | {entry[rate_field][runner_class]} | {equivalents.get(runner_class, '')} "
            f"| {ev['confidence']} | {quote} |"
        )

    if entry["pricing_model"] == "credit_based":
        lines += ["", f"`usd_per_credit`: **{entry['usd_per_credit']}**"]

    unavailable = sorted(c for c, native in equivalents.items() if native is None)
    if unavailable:
        lines += [
            "",
            "## Recorded as unavailable",
            "",
            "These runner classes are excluded from this vendor's total and disclosed in the "
            "report. A wrong entry here makes the vendor look cheaper than it is, so these "
            "deserve more scrutiny than the rates above.",
            "",
            "| Runner class | Confidence | Basis |",
            "| --- | --- | --- |",
        ]
        for runner_class in unavailable:
            ev = evidence[runner_class]
            quote = ev["source_quote"].replace("|", "\\|")
            lines.append(f"| `{runner_class}` | {ev['confidence']} | {quote} |")

    flags = draft["needs_verification"]
    if flags:
        lines += ["", "## Needs verification before merge", ""]
        for item in flags:
            scope = f"`{item['runner_class']}`" if item["runner_class"] else "**vendor-wide**"
            lines.append(f"- {scope} — {item['issue']}")

    unsure = sorted(c for c, ev in evidence.items() if ev["confidence"] != "high")
    lines += [
        "",
        "## Checklist",
        "",
        "- [ ] Every rate matches the live pricing page",
        "- [ ] The plan tier is the cheapest standard pay-as-you-go tier, not free or enterprise",
        "- [ ] Each `null` really means the vendor cannot run that class at all",
        "- [ ] Every item under *Needs verification* has been resolved or accepted",
    ]
    if unsure:
        lines.append(f"- [ ] Re-checked the non-high-confidence classes: {', '.join(f'`{c}`' for c in unsure)}")
    lines += ["", f"Draft: `maintainers/ci-cost/references/vendor-drafts/{vendor}.json`"]
    return "\n".join(lines)


def run_git(args, dry_run=False):
    if dry_run:
        print(f"  [dry-run] git {' '.join(args)}")
        return ""
    result = subprocess.run(["git", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise VendorPrError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def open_pull_request(vendor, title, body, base, dry_run=False):
    if dry_run:
        print(f"  [dry-run] gh pr create --base {base} --title {title!r}")
        return "(dry run — no PR opened)"
    result = subprocess.run(
        ["gh", "pr", "create", "--base", base, "--title", title, "--body", body],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise VendorPrError(f"gh pr create failed: {result.stderr.strip()}")
    return result.stdout.strip()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Merge a validated vendor draft into the pricing catalog and open a PR for review."
    )
    parser.add_argument("draft", help="Path to a vendor draft JSON file.")
    parser.add_argument("--catalog", default=DEFAULT_CATALOG_PATH)
    parser.add_argument("--base", default="master", help="Branch to open the PR against.")
    parser.add_argument("--replace", action="store_true", help="Allow overwriting a vendor already in the catalog.")
    parser.add_argument("--dry-run", action="store_true", help="Print the PR body and diff plan without writing or pushing.")
    args = parser.parse_args(argv)

    try:
        draft = vvd.load_vendor_draft(args.draft)
        catalog = lpc.load_pricing_catalog(args.catalog)
        merged = merge_draft_into_catalog(catalog, draft, replace=args.replace)
        # Validate the merged result before it ever reaches disk: a draft can
        # be individually valid and still produce a catalog that isn't.
        lpc.validate_pricing_catalog(merged, args.catalog)
    except (vvd.VendorDraftError, lpc.PricingCatalogError, VendorPrError, OSError) as e:
        print(f"ci-cost: {e}", file=sys.stderr)
        sys.exit(1)

    vendor = draft["vendor"]
    body = summarize_draft_for_pr(draft)
    title = f"Add {vendor} to the pricing catalog"
    branch = f"catalog/add-{vendor}"

    if args.dry_run:
        print(body)
        print()
        print(f"Would create branch {branch!r} and open a PR against {args.base!r}.")
        return

    try:
        run_git(["checkout", "-b", branch])
        write_catalog(merged, args.catalog)
        run_git(["add", args.catalog])
        run_git(["commit", "-m", f"Add {vendor} to the pricing catalog\n\nRates proposed by the add-vendor skill and pending human verification.\nSee the pull request body for the source quote behind each rate."])
        run_git(["push", "-u", "origin", branch])
        url = open_pull_request(vendor, title, body, args.base)
    except VendorPrError as e:
        print(f"ci-cost: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Opened PR for {vendor}: {url}")


if __name__ == "__main__":
    main()
