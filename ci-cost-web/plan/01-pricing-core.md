# 01 — `packages/pricing`: the port

## Goal

A framework-free, network-free TypeScript package that prices a usage profile against a vendor
catalog, producing the same numbers as the Python reference for the same input.

This is the highest-value package in the project. It is what a reviewer reads to decide whether
this is engineering or a CRUD demo. Every deviation from the Python is a number that disagrees
with the CLI.

## Prerequisites

Workspace scaffold: root `package.json` with npm workspaces, `tsconfig.base.json`, Node 20+.

Copy `skills/ci-cost/references/pricing-catalog.json` from the Python repo to
`packages/pricing/data/pricing-catalog.json`. Do not edit it.

## Files to create

```
packages/pricing/
├── package.json          name @ci-cost/pricing, type module, vitest + typescript devDeps
├── tsconfig.json         extends ../../tsconfig.base.json, outDir dist, rootDir src
├── vitest.config.ts
├── data/pricing-catalog.json
├── src/types.ts
├── src/runnerClass.ts
├── src/catalog.ts
├── src/replay.ts
├── src/compare.ts
├── src/index.ts          re-exports all of the above
└── test/{fixtures.ts,runnerClass.test.ts,catalog.test.ts,replay.test.ts}
```

## `types.ts`

Mirror the Python JSON field names **exactly** — `per_class_minutes_monthly`, not
`perClassMinutesMonthly`. A `usage-profile.json` emitted by the CLI must load into this package
with no translation layer.

Types: `RunnerClass` (a string alias; the set is open, not a union), `PricingModel`
(`per_minute_by_runner_class` | `credit_based` | `self_hosted_compute_estimate`), `VendorEntry`,
`PricingCatalog`, `UsageProfile`, `LineItem`, `ExcludedLineItem`, `VendorCostResult`,
`Comparison`.

`UsageProfile` fields: `owner`, `repo`, `window_days`, `sampled_days`, `measured_minutes`,
`extrapolation_factor`, `sampled_run_count`, `sampled_job_count`, `max_runs_used`,
`max_runs_auto`, `repo_visibility`, `window_possibly_truncated`, `estimated_runs_per_day`,
`low_confidence`, `per_class_minutes_sampled`, `per_class_minutes_monthly`.

Two fields carry meaning that must not be flattened:

- `base_monthly_cost: number | null` — `null` is a real fixed fee the catalog cannot state.
- `runner_class_equivalents: Record<string, string | null>` — `null` means the vendor was
  *verified* not to offer that class. Key absent means nobody checked. These are different.

## `runnerClass.ts`

Port `RUNNER_LABEL_CLASSES`, `SIZED_RUNNER_PATTERN`, `classifyRunnerLabels`, `runnerClassName`,
`KNOWN_RUNNER_CLASS_PATTERN`, `isKnownRunnerClass`, `isLargerRunnerClass`, and
`UnrecognizedRunnerLabelError`.

Invariants that must survive the port:

- `self-hosted` wins outright over any OS label present alongside it. A self-hosted job also
  carries an OS label; billing it as hosted invents a charge the repo never paid.
- macOS maps with `arch = null` and prices as one class, `macos`. Sized: `macos-{n}-core`.
- Default Linux x64 → `linux-x64-default`, its own bucket. GitHub bills it as either
  `actions_linux_slim` or `actions_linux` and nothing in the job data says which. Do not guess.
- Sized names are **generated** from whatever core count the label carries. `linux-x64-64-core`
  is legal and no catalog enumerates it.
- Python sized pattern: `^(ubuntu|windows|macos)-(?:latest|\d+(?:\.\d+)?)(-arm)?-(\d+)-core[s]?$`
- Alias lookup happens **after** the built-in tables miss, per label, in order.
- Unknown label → throw. Never fall through to a default class.
- `isLargerRunnerClass` = ends with `-core`. It matters only for the public-repo free tier.

`KNOWN_RUNNER_CLASS_PATTERN` and `runnerClassName` must be kept adjacent in the file with a
comment saying they cannot be allowed to drift; the regex is the validator for names the
function generates.

## `catalog.ts`

Exports: `PricingCatalogError`, `loadPricingCatalog(path?)`, `validateCatalog(raw)`,
`getVendorEntry`, `rateTableFor`, `rateTableForRepoVisibility`.

Resolve the bundled catalog path from `import.meta.url`, **never** from `cwd` — once
containerized, cwd is the server's, not this package's. Cache the parsed catalog per process.

`validateCatalog` must reject each of these with its own message:

| Rejection | Why |
|---|---|
| A rate keyed on a class `classifyRunnerLabels` can never emit | A rate nothing maps to can never be charged; it is a silent no-op |
| A non-finite or negative rate | |
| A `pricing_model` outside the three archetypes, including `per_active_user_flat_plus_usage` | A per-seat cost is not a function of the sampled profile; accepting it lets an uncomputable entry pass |
| `credit_based` without a finite non-negative `usd_per_credit` | |
| A class both priced and mapped to `null` | The two code paths disagree about whether those minutes belong in the total |
| Missing `plan_tier`, `source_url`, or `snapshot_date` | Every figure must be traceable to a source and a date |

`base_monthly_cost: null` is **valid** and must pass.

`rateTableForRepoVisibility(vendorEntry, rateTable, repoVisibility)` returns
`{ effective, freeClasses }`. It zeroes only non-sized classes, and only when the repo is public
**and** the vendor sets `standard_runners_free_for_public_repos`. Return the zeroed set so the UI
can say why a line is $0 instead of printing an unexplained zero.

## `replay.ts`

Exports: `UnmappedRunnerClassError`, `UnsupportedPricingModelError`, `replayUsageForVendor`.

One pure function per archetype over `(usageProfile, vendorEntry, vendor)`.
`per_minute_by_runner_class` and `self_hosted_compute_estimate` share an implementation.
`credit_based` gets its own, which keeps `monthly_credits` alongside the dollar figure because
credits are how that vendor's invoice reads.

`splitUsageByVendorAvailability` is the load-bearing function. Three outcomes:

- class present in the rate table → **priced**
- class mapped to `null` in `runner_class_equivalents` → **excluded**, and disclosed
- neither → **throw** `UnmappedRunnerClassError` listing the classes and the vendor

Split availability against the **catalog's own rate table**, then apply visibility zeroing.
Doing it in the other order makes a free class look unavailable.

Derived fields on `VendorCostResult`:

- `usage_monthly_cost` = sum of line-item costs
- `total_monthly_cost` = usage + `(base_monthly_cost ?? 0)`
- `has_unmodeled_fees` = `base_monthly_cost === null`
- `excluded_monthly_minutes` = sum of excluded minutes
- `is_like_for_like` = no excluded line items

Line items sort by runner class. Excluded items sort by runner class.

## `compare.ts`

`buildComparison(usageProfile, catalog = loadPricingCatalog()): Comparison`.

Prices every vendor from the same profile, so the comparison varies only by pricing model and
never by workload. Sort by `total_monthly_cost`, tie-break on vendor id. Put a comment on the
sort saying it exists for output stability and is not a ranking.

## Tests

The test list is a deliverable — it is what gets read. Aim for ~25 tests, each asserting a
decision rather than a getter.

`test/fixtures.ts`: a `usageProfile(overrides)` builder and a `catalog(vendors)` builder.

**runnerClass.test.ts**
- self-hosted precedence over a co-present OS label
- `ubuntu-latest` and `ubuntu-22.04` → `linux-x64-default`
- `ubuntu-24.04-arm` → `linux-arm64`; `windows-11-arm` → `windows-arm64`
- `macos-14` and `macos-latest` → `macos`
- sized generation: `ubuntu-22.04-8-core`, `ubuntu-22.04-arm-16-core`, `macos-latest-12-core`,
  and `ubuntu-latest-64-cores` (a count no catalog lists)
- alias used only after the built-in tables miss
- unknown label throws `UnrecognizedRunnerLabelError`
- every name `runnerClassName` can produce passes `isKnownRunnerClass`
- `isKnownRunnerClass` rejects `linux-x64` and `ubuntu-latest`
- `isLargerRunnerClass` true only for sized classes

**catalog.test.ts**
- one test per rejection in the table above
- `base_monthly_cost: null` accepted
- the bundled snapshot loads and validates
- every vendor in the snapshot has an ISO `snapshot_date` and an `https` `source_url`
- every rate key in the snapshot is a class the classifier can emit

**replay.test.ts**
- rates applied per class, total equals the hand-computed sum
- a fixed fee is added on top of usage
- a `null` fee sets `has_unmodeled_fees` and does not contribute to the total
- a verified-unavailable class is excluded, disclosed, and clears `is_like_for_like`
- an unmapped class throws rather than dropping minutes
- public repo zeroes standard runners and marks `free_on_public_repo`
- public repo still bills sized runners at full rate
- a vendor without a declared free tier is unaffected by public visibility
- credit-based keeps `monthly_credits` and converts at `usd_per_credit`
- `buildComparison` prices every vendor from one profile and orders stably

## Do not

- Do not import anything from `node:http`, `graphql`, or any framework in this package.
- Do not round intermediate values.
- Do not add a "best vendor" or "savings" field. Ranking is out of scope by design.
- Do not rename fields to camelCase here.

## Done when

- [ ] `npm test -w @ci-cost/pricing` passes with ~25 tests
- [ ] `npm run typecheck -w @ci-cost/pricing` clean under `strict` + `noUncheckedIndexedAccess`
- [ ] `packages/pricing/src` contains zero framework or network imports
- [ ] A hand-written fixture profile produces totals you have verified by hand against the rate
      table for at least two vendors, one per-minute and one credit-based
