---
name: add-vendor
description: >-
  Onboards one CI vendor into ci-cost's pricing catalog — scraping the
  vendor's pricing page, extracting its rate structure, and proposing how its
  own resource classes map onto ci-cost's runner-class vocabulary, then
  emitting a draft and opening a pull request for the maintainer to verify.
  Use when: (1) adding a new vendor to skills/ci-cost/references/pricing-catalog.json,
  (2) re-snapshotting a vendor whose pricing has changed, (3) resolving a
  "no rate for runner class" failure from an audit. Do not trigger for:
  running a cost audit — use `ci-cost`; editing rates already in the catalog
  by hand; or per-seat vendors, which are out of scope. Maintainer tooling,
  not part of the audit path.
---

# add-vendor

Onboards one CI vendor into `skills/ci-cost/references/pricing-catalog.json`.

## What this skill may and may not do

You are deciding two things a script cannot: what a vendor's pricing page
actually says, and which of its machine classes corresponds to which of
ci-cost's runner classes. Vendors don't share a vocabulary, so that second
judgment is genuinely yours.

**You must never edit `skills/ci-cost/references/pricing-catalog.json` directly.** You write
a draft, then run a script that merges it and opens a pull request. The
maintainer reviews that PR against the live pricing page and merges it, or
doesn't.

The PR is the gate. Everything downstream — every cost comparison the tool
produces — is computed from whatever lands in that catalog, and nothing
downstream can detect a wrong rate. So the PR body has to carry the evidence,
not just the numbers: what line each rate came from, why each class was
matched, and what you were unsure about. A reviewer approving a diff of bare
figures has no way to check anything. That is why the draft's `evidence` and
`needs_verification` fields exist, and why they are enforced.

Two failure modes matter more than being fast:

- **A confident wrong number.** It silently corrupts every report built on
  the catalog, and nothing downstream can detect it. When you are unsure,
  say so — mark the confidence and list it in `needs_verification`. An
  uncertain row costs the maintainer a minute of checking. A wrong row that
  looks certain costs them their trust in the tool.
- **Guessing a class equivalence.** If the vendor genuinely has no
  equivalent for a runner class, that is a real and useful answer — record
  it as `null`. Do not substitute a "close enough" class to make the table
  look complete.

## Steps

### 1. Add the vendor to the scrape list

Check `maintainers/ci-cost/scripts/pricing_vendors.json`. If the vendor isn't there, add it:

```json
{ "name": "<vendor>", "url": "<pricing page URL>" }
```

Names must be unique and should match the key you'll use in the catalog
(lowercase, hyphenated: `circleci`, `gitlab-ci`, `starsling`).

### 2. Scrape the pricing page

```bash
python3 maintainers/ci-cost/scripts/scrape_pricing_data.py --vendor <vendor>
```

This needs `FIRECRAWL_API_KEY` in the environment; the repo's `.env` has it.
Output lands in `maintainers/ci-cost/references/pricing-data.md` (gitignored staging, not a
source of truth).

If the scrape fails, or the page turns out to be rendered client-side and
the markdown is empty of actual prices, **stop and tell the maintainer**.
Do not fill in prices from memory — your training data's idea of a vendor's
pricing is exactly the confident-wrong-number failure above.

### 3. Read the baseline you're mapping onto

ci-cost's runner classes come from `classify_runner_labels` in
`skills/ci-cost/scripts/pull_github_data.py`, and `skills/ci-cost/references/pricing-catalog.json` shows
the `github-actions` entry using them. The vocabulary is:

`linux-x64-default`, `linux-arm64`, `windows-x64`, `windows-arm64`, `macos`,
plus sized variants generated per core count (`linux-x64-4-core`,
`macos-12-core`, …).

Sized variants are open-ended — the name is built from whatever core count
appears in the label, so you cannot enumerate them. Map the classes the
vendor actually offers an equivalent for; the replay layer fails loudly and
names anything missing when a repo turns out to use it.

### 4. Determine the pricing archetype

| If the vendor prices in… | archetype | rate fields |
|---|---|---|
| dollars per minute, by machine class | `per_minute_by_runner_class` | `rates: {class: $/min}` |
| credits consumed per minute | `credit_based` | `credits_per_minute: {class: n}` + `usd_per_credit` |
| cloud instance hours (self-hosted) | `self_hosted_compute_estimate` | `rates: {class: $/min}` |

Do **not** convert credits to dollars yourself, and do not put a `rates`
field on a `credit_based` vendor. Keep credits as credits — the catalog
stores the arithmetic so it stays auditable, and the replay layer does the
multiplication.

Per-seat vendors are out of scope. If the vendor's base plan is priced per
active user, stop and tell the maintainer; `per_active_user_flat_plus_usage`
is deliberately not an accepted pricing model right now.

Use the **cheapest standard pay-as-you-go tier**. Not the free tier, not
enterprise or negotiated pricing.

### 5. Write the draft

Write `maintainers/ci-cost/references/vendor-drafts/<vendor>.json`:

```json
{
  "vendor": "circleci",
  "drafted_at": "YYYY-MM-DD",
  "baseline_vendor": "github-actions",
  "proposed_entry": {
    "pricing_model": "credit_based",
    "plan_tier": "Performance (pay-as-you-go, non-negotiated)",
    "source_url": "https://...",
    "snapshot_date": "YYYY-MM-DD",
    "credits_per_minute": { "linux-x64-default": 10 },
    "usd_per_credit": 0.0006,
    "runner_class_equivalents": {
      "linux-x64-default": "docker/medium",
      "macos": null
    }
  },
  "evidence": {
    "linux-x64-default": {
      "source_quote": "<the line from the page this rate came from>",
      "reasoning": "<why this vendor class matches this runner class>",
      "confidence": "high"
    },
    "macos": {
      "source_quote": "Resource classes: docker, arm. No macOS tier listed.",
      "reasoning": "The pricing page has no macOS section at all.",
      "confidence": "high"
    }
  },
  "needs_verification": [
    { "runner_class": "linux-x64-default", "issue": "<what you were unsure about>" },
    { "runner_class": null, "issue": "<a concern about the vendor as a whole>" }
  ]
}
```

Rules the validator enforces, so get them right the first time:

- `proposed_entry` must be a valid catalog entry — it's checked with the
  real catalog validator.
- Runner class names must be ones `classify_runner_labels` can actually
  produce. `linux-x64-4-core` is valid; `linux-x64-4core`, `linux-x64` and
  `ubuntu-latest` are not.
- **Every priced class AND every class you mark `null` needs an `evidence`
  entry** with a `source_quote` you actually saw on the page. A `null` is
  the highest-consequence claim in the draft — it removes those minutes
  from the vendor's total — so it has to be sourced, not just asserted.
- `runner_class_equivalents` must cover every priced class, and must not
  name a priced class that has no rate.
- `needs_verification` items are objects, not prose strings. Each names a
  `runner_class` (or `null` for a vendor-wide concern) plus an `issue`.
  Every class with `medium` or `low` confidence must appear as its own
  item — flagging a neighbouring class does not count.

### 6. Validate the draft

```bash
python3 maintainers/ci-cost/scripts/validate_vendor_draft.py maintainers/ci-cost/references/vendor-drafts/<vendor>.json
```

Fix anything it rejects. It checks `proposed_entry` with the real catalog
validator, so a draft that passes here cannot fail once it's in the catalog.

### 7. Preview the pull request

```bash
python3 maintainers/ci-cost/scripts/open_vendor_pr.py maintainers/ci-cost/references/vendor-drafts/<vendor>.json --dry-run
```

This writes nothing and pushes nothing — it prints the exact PR body. Read
it as the reviewer will: rates are listed least-confident first, unavailable
classes get their own section, and every `needs_verification` item appears as
a blocking note. If the body doesn't give a reviewer enough to check a rate
without opening the vendor's page themselves, the draft's evidence is too
thin. Go back and fix it.

### 8. Open the pull request

```bash
python3 maintainers/ci-cost/scripts/open_vendor_pr.py maintainers/ci-cost/references/vendor-drafts/<vendor>.json
```

Creates `catalog/add-<vendor>`, commits the catalog change, pushes, and opens
a PR via `gh`. Add `--replace` to re-snapshot a vendor already in the catalog;
without it the script refuses rather than silently overwriting rates.

Then tell the maintainer the PR is open, that nothing is merged, and which
rows you were least confident about — rather than waiting to be asked. If any
rate is `medium` or `low` confidence, say so in your own words too; do not
rely on them reading the whole table.

## What this skill must NEVER do

The scannable rule list; each is detailed in the step named in parentheses.

- **Edit `skills/ci-cost/references/pricing-catalog.json` directly.** You write a draft and
  open a PR; the catalog changes only through review (steps 5–8).
- **Fill in a rate from memory.** If the scrape fails or the page renders
  client-side and carries no prices, stop and say so. Your training data's idea
  of a vendor's pricing is exactly the confident-wrong-number that silently
  corrupts every report built on the catalog (step 2).
- **Guess a class equivalence to make the table look complete.** If the vendor
  genuinely has no equivalent, `null` is the correct and useful answer — but it
  must be sourced, since it removes those minutes from the vendor's total
  (steps 3, 5).
- **Present an uncertain mapping as confident.** Mark it `medium`/`low` and name
  it in `needs_verification`. An uncertain row costs the maintainer a minute; an
  uncertain row that looks certain costs them the whole catalog's credibility
  (step 5).
- **Convert credits to dollars yourself**, or put a `rates` field on a
  `credit_based` vendor. The catalog stores the arithmetic so it stays auditable
  (step 4).
- **Open the PR without reading its body as the reviewer will.** If it doesn't
  give them enough to check a rate without opening the vendor's page, the
  evidence is too thin — fix the draft (step 7).
- **Accept a per-seat vendor.** `per_active_user_flat_plus_usage` is
  deliberately not a valid pricing model; stop and tell the maintainer (step 4).
