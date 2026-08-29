# LOCKIN — packages/server: the GitHub sampler and cache

## Behavior

Two slices, built tests-first, one file at a time, per plan/02-github-sampler.md:

1. When given an owner/repo, a GitHub token, and a window in days, the sampler now calls the
   GitHub REST API to measure real Actions usage and produces a `UsageProfile` matching
   `pull_github_data.py`'s output for the same repo and window.
2. When `sampleCiUsageFromGitHub`'s result is looked up by cache key, the system now caches it
   for 15 minutes (LRU-capped at 200 entries) and dedupes concurrent in-flight requests for the
   same key so two simultaneous callers produce one sample instead of two.

## Files changed

- `packages/pricing/src/types.ts` (new) — `UsageProfile`, `RunnerClass`, `VendorEntry`,
  `PricingCatalog`, `LineItem`, `ExcludedLineItem`, `VendorCostResult`, `VendorRecord`,
  `Comparison`, and related types, mirroring the Python JSON field names exactly. This was a
  missing piece of task 01 (only `runnerClass.ts` existed in the `packages-pricing` worktree);
  it had to be backfilled here because task 02 depends on `UsageProfile`. `catalog.ts`,
  `replay.ts`, and `compare.ts` remain unbuilt — out of this run's scope.
- `packages/pricing/src/index.ts` (new) — minimal re-export barrel (`runnerClass.ts` + `types.ts`
  only), so `@ci-cost/pricing`'s declared `main`/`types` entry points actually resolve.
- `packages/server/package.json`, `tsconfig.json`, `vitest.config.ts` (new) — scaffold for the
  new `@ci-cost/server` workspace package. Depends only on `@ci-cost/pricing`; `graphql`/
  `graphql-yoga` are deferred to task 03, which is what actually uses them.
- `packages/server/src/github.ts` (new) — `splitOwnerAndRepo`, `computeJobDurationMinutes`,
  `estimateMaxRuns`, `sampleCiUsageFromGitHub`, `GitHubApiError`, `InvalidRepoArgumentError`.
- `packages/server/src/cache.ts` (new) — `TtlLruCache<V>`, a TTL + LRU map with `wrap(key,
  produce)` that dedupes in-flight promises for the same key.
- `packages/server/test/github.test.ts`, `packages/server/test/cache.test.ts`,
  `packages/server/test/fixtures.ts` (new) — 43 tests total, written and confirmed failing (for
  the right reason — missing module, not a typo) before either implementation file existed.

## How the pieces connect

A caller (task 03's GraphQL resolver, not yet built) will call `sampleCiUsageFromGitHub(owner,
repo, token, options)`. Internally that function:

1. Calls `estimateMaxRuns` (unless `maxRuns` was given explicitly) to size the run cap to the
   repo's own recent activity.
2. Fetches repo visibility, then the windowed run list, capped at `maxRuns`.
3. Fans out job-fetch requests across a bounded worker pool (`JOB_FETCH_CONCURRENCY = 10`,
   matching the Python reference — see note below), classifying each completed job's labels via
   `classifyRunnerLabels` from `@ci-cost/pricing` and accumulating minutes per runner class.
4. Derives `sampled_days`, `extrapolation_factor`, and `per_class_minutes_monthly` from what was
   actually measured, and returns a `UsageProfile`.

`cache.ts` is not yet wired into `github.ts` — the plan treats them as separate files/concerns,
and task 03 (the GraphQL layer) is the natural place to call `cache.wrap(\`${owner}/${repo}@${windowDays}\`,
() => sampleCiUsageFromGitHub(...))`, since that's where a request actually needs deduping across
concurrent callers.

## Deviations from the plan file, and why

The plan doc states `PER_PAGE = 100` and `JOB_FETCH_CONCURRENCY = 8`. The actual Python reference
(`pull_github_data.py`) uses `PER_PAGE = 50` (100 reliably 502s on large job listings, per its own
comment) and `JOB_FETCH_CONCURRENCY = 10`. Per this project's own rule — "when the TS and the
Python disagree about a number, the Python is right and the TS has a bug" — the TS port here uses
the Python's values, not the plan doc's.

## What was deliberately left out

- `packages/pricing`'s `catalog.ts`, `replay.ts`, `compare.ts`, and the bundled pricing catalog
  data — task 01's remaining scope, untouched here beyond the `types.ts`/`index.ts` backfill task
  02 needed.
- Wiring `cache.ts` around `sampleCiUsageFromGitHub` — belongs to whichever file actually calls
  both (task 03's resolver).
- `graphql`/`graphql-yoga` dependencies and any server entrypoint — task 03.

## Verify

- `npm run typecheck` — clean across both workspace packages.
- `npm test -w @ci-cost/pricing` — 12/12 passing.
- `npm test -w @ci-cost/server` — 43/43 passing (32 `github.test.ts`, 11 `cache.test.ts`).
