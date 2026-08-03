---
name: add-vendor
description: Onboard a CI vendor into ci-cost's pricing catalog. Scrapes the vendor's pricing page, extracts its rate structure, and proposes how its resource classes map onto ci-cost's runner classes — emitting a draft for the maintainer to verify by hand. Use when adding a new vendor to references/pricing-catalog.json, or re-snapshotting an existing one.
---

# add-vendor

Onboards one CI vendor into `references/pricing-catalog.json`.

## What this skill may and may not do

You are deciding two things a script cannot: what a vendor's pricing page
actually says, and which of its machine classes corresponds to which of
ci-cost's runner classes. Vendors don't share a vocabulary, so that second
judgment is genuinely yours.

**You must never write `references/pricing-catalog.json`.** You write a draft.
The maintainer verifies it against the live page and transcribes it by hand.
That human step is what keeps the catalog trustworthy while an LLM is
involved in producing it — the cost math downstream is deterministic table
lookup, and it stays that way because every number in the table was checked
by a person.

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

Check `scripts/pricing_vendors.json`. If the vendor isn't there, add it:

```json
{ "name": "<vendor>", "url": "<pricing page URL>" }
```

Names must be unique and should match the key you'll use in the catalog
(lowercase, hyphenated: `circleci`, `gitlab-ci`, `starsling`).

### 2. Scrape the pricing page

```bash
python3 scripts/scrape_pricing_data.py --vendor <vendor>
```

This needs `FIRECRAWL_API_KEY` in the environment; the repo's `.env` has it.
Output lands in `references/pricing-data.md` (gitignored staging, not a
source of truth).

If the scrape fails, or the page turns out to be rendered client-side and
the markdown is empty of actual prices, **stop and tell the maintainer**.
Do not fill in prices from memory — your training data's idea of a vendor's
pricing is exactly the confident-wrong-number failure above.

### 3. Read the baseline you're mapping onto

ci-cost's runner classes come from `classify_runner_labels` in
`scripts/pull_github_data.py`, and `references/pricing-catalog.json` shows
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

Write `references/vendor-drafts/<vendor>.json`:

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

### 6. Validate and hand off

```bash
python3 scripts/validate_vendor_draft.py references/vendor-drafts/<vendor>.json
```

Fix anything it rejects, then show the maintainer the printed summary and
tell them plainly: this is a draft, every number needs checking against the
live page, and nothing has been written to the catalog. Point out which rows
you were least sure about rather than waiting to be asked.
