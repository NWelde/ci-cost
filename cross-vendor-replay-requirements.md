# cross-vendor-replay — requirements

Requirements for unblocking and building the `cross-vendor-replay` feature
(currently `status: deferred` in `feature-list.json`). This document records
the decisions made on 2026-08-03 and specifies what has to be built. It does
not cover `comparison-report`, which consumes this feature's output and is a
separate work item.

## Decisions made

### LLM placement

An LLM decides which runner classes are equivalent across vendors. It runs
**only at catalog-authoring time**, inside a maintainer-invoked skill, and it
never writes `pricing-catalog.json` directly — it emits a draft for manual
verification.

This does not weaken `design.md`'s "no LLM in the cost-computation path"
claim. The determinism guarantee is that a pinned catalog version plus a
usage profile always produce the same numbers. How the catalog's contents
were originally authored is outside that guarantee, and a human verification
step sits between the LLM and the catalog.

### Vendor scope

| Vendor | Archetype | Status |
|---|---|---|
| `github-actions` | `per_minute_by_runner_class` | already in catalog |
| `circleci` | `credit_based` | to add |
| `gitlab-ci` | `per_minute_by_runner_class` | to add |
| `starsling` | `per_minute_by_runner_class` | to add |

**Per-seat vendors are out of v0.** This resolves a conflict between two
existing docs: `design.md` listed Buildkite (`per_active_user_flat_plus_usage`)
in v0 coverage, while `tests/pricing_feature.md` said seat-based vendors are
ignored. `pricing_feature.md` wins — a seat-based cost is not a function of
the sampled usage profile alone, so it cannot be computed without new
user-supplied input. `design.md` must be updated to match.

`self_hosted_compute_estimate` remains undecided and stays an open question.

### Unsupported classes

When a vendor has no equivalent for a runner class the audited repo actually
uses (e.g. CircleCI has no ARM64 Windows), the vendor's cost is still
reported — for the classes it *can* run — accompanied by an explicit
disclosure of what was excluded. A vendor must never look cheap merely
because it cannot run part of the workload.

### Catalog schema

`load_pricing_catalog.py` validates a different required-field set per
`pricing_model`, so a credit-based vendor's arithmetic stays visible and
auditable in the catalog rather than being pre-multiplied into a flat rate.

## Work items

### 1. Catalog schema v2 (`scripts/load_pricing_catalog.py`)

Validation becomes archetype-dependent. Fields required of every vendor stay
as they are today (`pricing_model`, `plan_tier`, `source_url`,
`snapshot_date`). The rate fields diverge:

`per_minute_by_runner_class`:
```json
"rates": { "<canonical_class>": 0.006 }
```

`credit_based`:
```json
"credits_per_minute": { "<canonical_class>": 10 },
"usd_per_credit": 0.0006
```

Both non-GitHub archetypes additionally carry an equivalence map recording
which vendor-native class each canonical class was matched to. This is
audit metadata — it documents *why* a rate was assigned — and is also how
unsupported classes are expressed:

```json
"runner_class_equivalents": {
  "linux-x64-default": "docker/medium",
  "linux-arm64":       "arm.medium",
  "macos":             null
}
```

`null` means **deliberately unsupported** — the maintainer confirmed this
vendor has no equivalent. A **missing key** means **not yet mapped** and must
fail loudly, consistent with the existing
`MissingRateForRunnerClassError` behaviour. The two cases must not be
conflated; that distinction is the whole reason for the explicit `null`.

Validation must reject: a class present in `runner_class_equivalents` with a
non-null value but absent from the rate table, and vice versa. The two
structures have to agree.

**Done:** `per_active_user_flat_plus_usage` has been removed from
`ALLOWED_PRICING_MODELS` in `scripts/load_pricing_catalog.py`. No v0 vendor
uses it and no validation rules exist for it, so leaving it allowed would let
a catalog entry pass validation that nothing can compute. Restore it
alongside the validation rules and replay function when a seat-based vendor
is genuinely added. `self_hosted_compute_estimate` is equally unimplemented
but stays listed, because whether to build it is still an open question
below.

### 2. Canonical runner class vocabulary

The equivalence maps are keyed on the vocabulary that
`classify_runner_labels` in `pull_github_data.py` emits. That vocabulary is
**open-ended for sized runners** — `runner_class_name` will produce
`linux-x64-4-core`, `linux-x64-16-core`, `macos-12-core` and so on for any
core count GitHub offers. A catalog cannot enumerate these ahead of time.

Requirement: an unmapped class fails loudly with an "add to catalog" message
naming the vendor and the class, exactly as the current-vendor path already
does. No inference of a sized class's rate from a smaller one. This means
onboarding a vendor only has to cover the classes a given repo actually uses,
and the failure tells the maintainer precisely what to add.

### 3. Replay engine (`scripts/replay_cross_vendor_cost.py`)

One pure function per archetype, each taking `(usage_profile, vendor_entry)`
and returning a per-class breakdown, a total, and the list of excluded
classes with their minutes.

- `per_minute_by_runner_class` — minutes x rate. Reuses the same arithmetic
  as `compute_current_vendor_cost.py`; extract the shared logic rather than
  duplicating it.
- `credit_based` — minutes x credits/min x $/credit. The intermediate credit
  total should be retained in the result so the report can show the basis.

No network access. No LLM. Given a catalog version and a usage profile the
output is fully reproducible.

### 4. Vendor-onboarding skill

A maintainer-invoked skill covering the full flow for one vendor:

1. Scrape the vendor's pricing page using the existing
   `scripts/scrape_pricing_data.py`.
2. Extract the rate structure and identify the vendor's native resource
   classes.
3. Propose an equivalence map against the `github-actions` baseline, with
   stated reasoning per row (specs compared, why that match).
4. Write a **draft** entry to `references/vendor-drafts/<vendor>.json`.

The skill must not modify `references/pricing-catalog.json`. Every proposed
rate needs its source (page section or quoted line) recorded in the draft so
verification is a comparison, not a re-derivation. Where the LLM is unsure of
an equivalence it should say so explicitly rather than committing to a
confident-looking wrong answer — an unsure row costs the maintainer a minute,
a wrong row silently corrupts every future report.

Per `CLAUDE.md`, skill packaging for `ci-cost` *itself* is a deferred
non-goal. This is unrelated to that: it is maintainer tooling for authoring
the catalog, not packaging of the audit tool.

### 5. Tests

New folder `tests/replay_cross_vendor_cost/`, per the per-feature layout
`CLAUDE.md` mandates for now. Must cover: each archetype's arithmetic,
credit-to-dollar conversion, `null` vs missing equivalence keys, mixed
supported/unsupported workloads, and a usage profile whose classes the vendor
only partially covers.

`tests/load_pricing_catalog/` needs extending for the archetype-dependent
validation rules.

### 6. Documentation to reconcile

- `design.md` — remove Buildkite from v0 coverage, add Starsling, and record
  the LLM-at-authoring-time decision so it does not read as contradicting the
  "no LLM" claim.
- `feature-list.json` — `cross-vendor-replay` deferred to in-progress; add
  the onboarding skill as a feature. Also: the `current-vendor-cost` entry is
  **stale**, still saying it is not wired to `pricing-catalog.json` when the
  working tree has already done exactly that.
- `CHANGELOG.md` — record the scope change and the reasoning.

## Open questions

- `self_hosted_compute_estimate`: pin a cloud provider's on-demand rates with
  an assumed utilization, or require the user to supply an instance rate?
  Unresolved; it is the only archetype that is an estimate rather than
  published pricing.
- Starsling authors the sibling `ci-speedup` and `ci-score` tools that
  `design.md` positions `ci-cost` alongside. Whether the report should
  disclose that relationship when Starsling appears in a comparison is
  raised but undecided.
- Whether the equivalence map should also record the specs compared (vCPU,
  RAM) rather than only the resulting class name. Storing them makes a stale
  mapping detectable when a vendor silently changes what a class means; not
  storing them keeps the catalog smaller.
