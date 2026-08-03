---
name: ci-cost
description: Measure what a repository's CI actually costs today and what the same workload would cost on other vendors. Samples real run history via the GitHub API, prices it against a versioned pricing catalog, and explains the comparison for this specific repo. Use when asked what CI costs, whether another CI vendor would be cheaper, or to audit CI spend.
---

# ci-cost

Audits one repository's CI spend and compares it against other vendors.

## Your role

The scripts compute every number. You explain what they mean **for this
repo**. Those are different jobs and the line between them is not negotiable:

- **You never produce, adjust, round, re-derive or sanity-check a figure.**
  If a total reads `58.4032`, you may format it as `$58.40`; you may not
  decide it looks wrong and change it. If a number looks impossible, say so
  and stop — do not correct it.
- **You never fill in a missing rate.** Vendors in `could_not_price` stay
  unpriced. Your training data's idea of a vendor's pricing is exactly the
  kind of confident wrong number this tool exists to avoid.
- **You diagnose, you don't prescribe.** Report the cost difference. Do not
  tell anyone to migrate, and do not frame a vendor as a recommendation.
  Whether a $8/month saving is worth changing CI provider depends on things
  you cannot see.

What you *do* judge is relevance. A repo with no macOS jobs does not need to
hear that a vendor lacks macOS runners. A repo where macOS is 40% of spend
needs that stated up front. That contextual read is the whole reason this is
a skill and not a fixed template.

## Steps

### 1. Sample the repo's real CI usage

```bash
python3 scripts/pull_github_data.py <owner>/<repo> --output usage-profile.json
```

Needs `GITHUB_TOKEN` or `GH_TOKEN`. If it fails on an unrecognized runner
label, that label needs adding to `classify_runner_labels` — say so and stop.

### 2. Build the comparison

```bash
python3 scripts/build_comparison.py usage-profile.json --output comparison.json
```

This prices the usage profile against every vendor in
`references/pricing-catalog.json` and emits facts as JSON.

### 3. Read the comparison before writing anything

Fields that change what you should say:

| Field | What it means |
|---|---|
| `current_vendor_monthly_cost` | measured spend today |
| `vendors[].total_monthly_cost` | modeled monthly cost |
| `vendors[].is_like_for_like` | **false = this vendor cannot run part of the workload** |
| `vendors[].excluded_line_items` | the classes it can't run, with minutes |
| `vendors[].excluded_cost_on_current_vendor` | what those minutes cost today; **absent when nothing is excluded, and `null` when the current vendor has no rate for those classes either** |
| `could_not_price` | vendors that could not be priced at all, each with a `reason` |
| `usage.low_confidence` | the sample was too short to extrapolate reliably |

**`vendors` is sorted by total, and that is not a ranking.** A vendor that
can't run half the workload has a smaller total and sorts to the top. Never
call a vendor cheapest without checking `is_like_for_like`. A partial total
is not comparable to a full one and must never be presented as if it were.

### 4. Write the report

Write to `ci-cost-report.md`. Lead with the measured current spend, then the
cheapest alternative **that can run the whole workload**, with the difference
in dollars per month. If no vendor is cheaper, say that plainly — a report
that finds no saving is a useful result, not a failed one.

Then the comparison table: vendor, modeled monthly cost, pricing-model basis,
plan tier assumed, catalog snapshot date.

Vendors that can't run the full workload go in their own section, never mixed
into the ranking. For each, state what it can't run and what those minutes
cost today — `excluded_cost_on_current_vendor` gives you that figure. If that
field is `null`, the current vendor has no rate for those classes either:
report the excluded minutes and say the cost is not available. Do not
estimate it. The honest framing is "this vendor cannot run X, so its total
covers only part of your workload," not "this vendor is cheaper but."

Vendors in `could_not_price` get named, with the reason quoted from the JSON.
`reason: "unmapped_runner_class"` lists the classes in
`missing_runner_classes` — name them and say they need adding to the catalog.
`reason: "unsupported_pricing_model"` has an empty `missing_runner_classes`;
say the vendor's pricing model can't be modeled yet and use `detail` for the
specifics. Don't quietly drop either kind.

### 5. Always state the provenance

Every report ends with `catalog_version`, the snapshot dates, and the
catalog's own disclaimer: these are snapshotted rates, verify against the
vendor's current pricing page before acting. If `usage.low_confidence` is
true, say at the top that the sample was too short to extrapolate reliably.

The computed table is reproducible from a pinned catalog and a usage profile.
Your prose is not. Don't describe the report as deterministic — the numbers
in it are.
