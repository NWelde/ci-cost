"""Validate a drafted vendor entry before a human transcribes it.

A draft is the output of the vendor-onboarding skill: a proposed
`pricing-catalog.json` entry, plus the evidence behind every claim in it.
The catalog itself is only ever written by hand, so this script's job is to
make that hand-check cheap — it fails on anything that would make the draft
unverifiable, so the maintainer's attention goes to whether the numbers are
*right* rather than whether the draft is *complete*.

The proposed entry is validated with the real catalog validator, so a draft
that passes here cannot fail once it's pasted into the catalog.
"""

import argparse
import json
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
import pull_github_data as pgd

ALLOWED_CONFIDENCE = ("high", "medium", "low")
UNSURE_CONFIDENCE = ("medium", "low")

REQUIRED_DRAFT_FIELDS = (
    "vendor",
    "drafted_at",
    "baseline_vendor",
    "proposed_entry",
    "evidence",
    "needs_verification",
)

REQUIRED_DRAFT_STRING_FIELDS = ("vendor", "drafted_at", "baseline_vendor")
REQUIRED_EVIDENCE_FIELDS = ("source_quote", "reasoning", "confidence")

# Evidence is keyed by runner class, with one exception: the vendor's fixed
# monthly fee is a claim about the vendor rather than about a class, and it
# needs a source quote for the same reason every rate does. "This vendor
# charges nothing before usage" is a finding about a pricing page, not a
# default — RunsOn's per-minute rates look unbeatable precisely because its
# license fee lives somewhere else on the page.
BASE_MONTHLY_COST_EVIDENCE_KEY = "base_monthly_cost"


class VendorDraftError(RuntimeError):
    pass


def load_vendor_draft(path):
    try:
        with open(path) as f:
            draft = json.load(f)
    except FileNotFoundError as e:
        raise VendorDraftError(f"Vendor draft file not found: {path}") from e
    except json.JSONDecodeError as e:
        raise VendorDraftError(f"Vendor draft {path} is not valid JSON: {e}") from e

    validate_vendor_draft(draft, path)
    return draft


def validate_vendor_draft(draft, path):
    if not isinstance(draft, dict):
        raise VendorDraftError(f"Vendor draft {path} must be a JSON object, got {type(draft).__name__}.")

    missing = [field for field in REQUIRED_DRAFT_FIELDS if field not in draft]
    if missing:
        raise VendorDraftError(f"Vendor draft {path} is missing required field(s): {', '.join(missing)}.")

    for field in REQUIRED_DRAFT_STRING_FIELDS:
        if not isinstance(draft[field], str) or not draft[field].strip():
            raise VendorDraftError(
                f"Vendor draft {path} {field!r} must be a non-empty string, got {draft[field]!r}."
            )

    proposed_entry = draft["proposed_entry"]
    # Validating with the real catalog validator is the point: a draft that
    # passes here cannot fail once it's pasted into pricing-catalog.json.
    try:
        lpc.validate_vendor_entry(draft["vendor"], proposed_entry, path)
    except lpc.PricingCatalogError as e:
        raise VendorDraftError(f"Vendor draft {path} 'proposed_entry' is not a valid catalog entry: {e}") from e

    priced_classes = collect_priced_runner_classes(proposed_entry)
    unavailable_classes = collect_unavailable_runner_classes(proposed_entry)
    validate_runner_class_vocabulary(priced_classes | unavailable_classes, path)

    # A verified-unavailable class is the highest-consequence claim in a
    # draft: it removes minutes from the vendor's total. It needs a source
    # quote just as much as a rate does, so evidence covers both.
    validate_evidence(
        draft["evidence"],
        priced_classes | unavailable_classes | {BASE_MONTHLY_COST_EVIDENCE_KEY},
        path,
    )
    validate_needs_verification(draft, path)


def collect_priced_runner_classes(proposed_entry):
    rate_field = lpc.RATE_FIELD_BY_PRICING_MODEL[proposed_entry["pricing_model"]]
    return set(proposed_entry[rate_field])


def collect_unavailable_runner_classes(proposed_entry):
    equivalents = proposed_entry.get("runner_class_equivalents") or {}
    return {runner_class for runner_class, native in equivalents.items() if native is None}


def validate_runner_class_vocabulary(runner_classes, path):
    # A mistyped class name would survive to the catalog and only surface far
    # downstream, as an unmapped-class failure during a real audit. It is
    # cheap to catch here, while the draft is still in front of someone.
    unknown = sorted(
        runner_class for runner_class in runner_classes if not pgd.is_known_runner_class(runner_class)
    )
    if unknown:
        raise VendorDraftError(
            f"Vendor draft {path}: runner class(es) {unknown} are not names that "
            "classify_runner_labels can produce. Check them against "
            "runner_class_name in scripts/pull_github_data.py."
        )


def validate_evidence(evidence, expected_classes, path):
    if not isinstance(evidence, dict):
        raise VendorDraftError(f"Vendor draft {path} 'evidence' must be a JSON object, got {type(evidence).__name__}.")

    # Every claim needs its source recorded, so verification is a comparison
    # against a quoted line rather than a re-derivation from scratch. An
    # unsourced claim is the one thing that makes a draft more expensive to
    # check than to redo.
    missing_evidence = sorted(expected_classes - set(evidence))
    if missing_evidence:
        raise VendorDraftError(
            f"Vendor draft {path}: {missing_evidence} are priced, marked unavailable, or state the "
            "vendor's fixed monthly fee, but have no entry in 'evidence'. Every claim needs the "
            "source line it came from."
        )

    unexpected_evidence = sorted(set(evidence) - expected_classes)
    if unexpected_evidence:
        raise VendorDraftError(
            f"Vendor draft {path}: 'evidence' covers runner class(es) {unexpected_evidence} that are "
            "neither priced nor marked unavailable in the proposed entry."
        )

    for runner_class, entry in sorted(evidence.items()):
        validate_evidence_entry(runner_class, entry, path)


def validate_evidence_entry(runner_class, entry, path):
    if not isinstance(entry, dict):
        raise VendorDraftError(
            f"Vendor draft {path}: evidence for {runner_class!r} must be a JSON object, got {type(entry).__name__}."
        )

    for field in REQUIRED_EVIDENCE_FIELDS:
        if field not in entry:
            raise VendorDraftError(
                f"Vendor draft {path}: evidence for {runner_class!r} is missing {field!r}."
            )
        if not isinstance(entry[field], str) or not entry[field].strip():
            raise VendorDraftError(
                f"Vendor draft {path}: evidence for {runner_class!r} field {field!r} must be a "
                f"non-empty string, got {entry[field]!r}."
            )

    confidence = entry["confidence"]
    if confidence not in ALLOWED_CONFIDENCE:
        raise VendorDraftError(
            f"Vendor draft {path}: evidence for {runner_class!r} has confidence {confidence!r}. "
            f"Must be one of {list(ALLOWED_CONFIDENCE)}."
        )


def validate_needs_verification(draft, path):
    """Every uncertain claim must be named, as structured data.

    needs_verification entries name the runner class explicitly rather than
    mentioning it in prose. Matching a class name against free text would
    both over- and under-match: 'macos' is a substring of 'macos-12-core',
    so a note about one sized variant would silently discharge the obligation
    for the other.
    """
    needs_verification = draft["needs_verification"]
    if not isinstance(needs_verification, list):
        raise VendorDraftError(
            f"Vendor draft {path} 'needs_verification' must be a JSON array, "
            f"got {type(needs_verification).__name__}."
        )

    flagged_classes = set()
    for item in needs_verification:
        if not isinstance(item, dict):
            raise VendorDraftError(
                f"Vendor draft {path}: every 'needs_verification' item must be a JSON object with "
                f"'runner_class' and 'issue', got {type(item).__name__}."
            )
        for field in ("runner_class", "issue"):
            if field not in item:
                raise VendorDraftError(
                    f"Vendor draft {path}: a 'needs_verification' item is missing {field!r}."
                )
        if not isinstance(item["issue"], str) or not item["issue"].strip():
            raise VendorDraftError(
                f"Vendor draft {path}: 'needs_verification' issue must be a non-empty string, got {item['issue']!r}."
            )
        runner_class = item["runner_class"]
        # null is how a drafter raises a concern about the vendor as a whole
        # rather than about one class.
        if runner_class is None:
            continue
        if not isinstance(runner_class, str) or not runner_class.strip():
            raise VendorDraftError(
                f"Vendor draft {path}: 'needs_verification' runner_class must be a non-empty string "
                f"or null, got {runner_class!r}."
            )
        if runner_class not in draft["evidence"]:
            raise VendorDraftError(
                f"Vendor draft {path}: 'needs_verification' names runner class {runner_class!r}, "
                "which has no entry in 'evidence'."
            )
        flagged_classes.add(runner_class)

    # An uncertain claim that looks confident reads exactly like a verified
    # one, so uncertainty has to be stated out loud. An uncertain row costs
    # the maintainer a minute; an uncertain row presented as certain costs
    # them every report built on it.
    unsure_classes = {
        runner_class
        for runner_class, entry in draft["evidence"].items()
        if entry["confidence"] in UNSURE_CONFIDENCE
    }
    unflagged = sorted(unsure_classes - flagged_classes)
    if unflagged:
        raise VendorDraftError(
            f"Vendor draft {path}: runner class(es) {unflagged} have medium/low confidence but are not "
            "named in 'needs_verification'. Say what you were unsure about."
        )


def render_draft_summary(draft):
    """Render a validated draft for the maintainer to check against the page.

    Assumes the draft has already passed validate_vendor_draft.
    """
    proposed_entry = draft["proposed_entry"]
    pricing_model = proposed_entry["pricing_model"]
    rate_field = lpc.RATE_FIELD_BY_PRICING_MODEL[pricing_model]
    equivalents = proposed_entry.get("runner_class_equivalents") or {}

    lines = [
        f"Vendor:        {draft['vendor']}",
        f"Pricing model: {pricing_model}",
        f"Plan tier:     {proposed_entry['plan_tier']}",
        f"Snapshot:      {proposed_entry['snapshot_date']}",
        f"Source:        {proposed_entry['source_url']}",
        "",
        f"{'Runner class':<24} {rate_field:>18}  {'Confidence':<11} Vendor's own class",
        f"{'-' * 24} {'-' * 18}  {'-' * 11} {'-' * 24}",
    ]
    for runner_class in sorted(proposed_entry[rate_field]):
        rate = proposed_entry[rate_field][runner_class]
        confidence = draft["evidence"][runner_class]["confidence"]
        lines.append(f"{runner_class:<24} {rate:>18}  {confidence:<11} {equivalents[runner_class]}")

    unavailable = sorted(collect_unavailable_runner_classes(proposed_entry))
    if unavailable:
        lines.append("")
        lines.append("Verified unavailable on this vendor (excluded from its total, disclosed in the report):")
        for runner_class in unavailable:
            confidence = draft["evidence"][runner_class]["confidence"]
            lines.append(f"  {runner_class:<24} confidence: {confidence}")

    base_monthly_cost = proposed_entry["base_monthly_cost"]
    base_confidence = draft["evidence"][BASE_MONTHLY_COST_EVIDENCE_KEY]["confidence"]
    lines.append("")
    if base_monthly_cost is None:
        lines.append(
            f"Fixed monthly fee: UNPRICEABLE (confidence: {base_confidence}) — "
            f"{proposed_entry['base_cost_note']}"
        )
        lines.append(
            "  This vendor's total will cover usage only, and it cannot be presented as cheapest."
        )
    elif base_monthly_cost:
        lines.append(f"Fixed monthly fee: ${base_monthly_cost}/mo (confidence: {base_confidence})")
    else:
        lines.append(f"Fixed monthly fee: none — verified $0 (confidence: {base_confidence})")

    if pricing_model == "credit_based":
        lines.append("")
        lines.append(f"usd_per_credit: {proposed_entry['usd_per_credit']}")

    if draft["needs_verification"]:
        lines.append("")
        lines.append("NEEDS VERIFICATION:")
        for item in draft["needs_verification"]:
            scope = item["runner_class"] if item["runner_class"] is not None else "(vendor-wide)"
            lines.append(f"  - {scope}: {item['issue']}")

    lines.append("")
    lines.append(
        "This is a draft. Check every number above against the live pricing page "
        "before copying proposed_entry into skills/ci-cost/references/pricing-catalog.json."
    )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a drafted vendor entry produced by the add-vendor skill.")
    parser.add_argument("draft", help="Path to a vendor draft JSON file, e.g. maintainers/ci-cost/references/vendor-drafts/circleci.json")
    args = parser.parse_args(argv)

    try:
        draft = load_vendor_draft(args.draft)
    except VendorDraftError as e:
        print(f"ci-cost: {e}", file=sys.stderr)
        sys.exit(1)

    print(render_draft_summary(draft))


if __name__ == "__main__":
    main()
