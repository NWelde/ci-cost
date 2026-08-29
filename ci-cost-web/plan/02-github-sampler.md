# 02 — `packages/server`: the GitHub sampler and cache

## Goal

Measure a repository's real Actions usage over the GitHub REST API and produce a `UsageProfile`
identical to the one `pull_github_data.py` produces for the same repo and window.

## Prerequisites

Task 01 complete. `@ci-cost/pricing` builds and exports `classifyRunnerLabels` and the types.

## Files to create

```
packages/server/
├── package.json      name @ci-cost/server, deps: @ci-cost/pricing, graphql, graphql-yoga
├── tsconfig.json
├── src/github.ts
└── src/cache.ts
```

## `github.ts`

Port `pull_github_data.py`. Carry these constants over verbatim:

```
PER_PAGE = 100
MIN_RELIABLE_SAMPLE_DAYS = 1.0
MAX_RUNS_FLOOR = 200
MAX_RUNS_CEILING = 2000
MAX_RUNS_SAFETY_MARGIN = 1.2
JOB_FETCH_CONCURRENCY = 8
```

Exports: `GitHubApiError`, `InvalidRepoArgumentError`, `splitOwnerAndRepo`,
`computeJobDurationMinutes`, `sampleCiUsageFromGitHub`.

### Request shape

Every call carries `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`,
`X-GitHub-Api-Version: 2022-11-28`, and a `User-Agent`. A token is required for every request,
including public repos — that matches the CLI and gets the 5,000/hr limit.

Endpoints used:
- `GET /repos/{owner}/{repo}` → visibility
- `GET /repos/{owner}/{repo}/actions/runs` → run list, with `created=>={iso}` for the window
- `GET /repos/{owner}/{repo}/actions/runs/{id}/jobs` → jobs per run

### `splitOwnerAndRepo`

Accept `owner/repo`. Also strip a leading `https://github.com/` and a trailing `.git`, because
people paste URLs. Anything else throws `InvalidRepoArgumentError` with the offending value —
a bare `ValueError` reaching the user as a stack trace on the first thing they type is the
failure mode being avoided.

### `computeJobDurationMinutes(job)`

Returns `null` — meaning zero billable minutes — when any of these hold:
- `job.status !== "completed"`
- `started_at` or `completed_at` missing
- **`runner_id` is falsy**

The third is the one that is easy to lose. GitHub stamps timestamps on jobs that never ran on a
runner: skipped by an `if:` condition (`runner_id` null, timestamps sometimes inverted) or
cancelled while queued (`runner_id` 0, empty steps, but the timestamps can span the whole queue
wait). Without the check, queue time is counted as usage and an empty label list reaches the
classifier.

Throw if `completed_at` precedes `started_at`.

### `estimateMaxRuns(owner, repo, windowDays, token)`

Fetch one page of the most recent runs with **no** `since` filter, so it reflects current
activity regardless of the requested window. With fewer than two runs, return
`{ maxRuns: MAX_RUNS_FLOOR, runsPerDay: null }` — there is nothing to project from. Otherwise
measure the span between the newest and oldest run in that page, clamped to
`MIN_RELIABLE_SAMPLE_DAYS`, derive runs/day, project across `windowDays` with the safety margin,
and clamp to `[MAX_RUNS_FLOOR, MAX_RUNS_CEILING]`.

### `sampleCiUsageFromGitHub(owner, repo, token, { windowDays = 30, maxRuns = null, labelAliases = {} })`

1. If `maxRuns` is null, call `estimateMaxRuns` and record `estimated_runs_per_day`; set
   `max_runs_auto = true`.
2. Fetch visibility.
3. Fetch runs since `now - windowDays`, capped at `maxRuns`.
4. `window_possibly_truncated = runs.length >= maxRuns`. Hitting the cap means the window may
   hold unsampled runs; the monthly figure is still computed from what was fetched, so this is
   surfaced rather than silently under-counting.
5. Fetch jobs for every run through a **bounded worker pool** of 8. Not `Promise.all` over the
   whole list — that opens one socket per run.
6. For each job: skip if duration is null; classify labels; accumulate minutes per class.
7. `rawSampledDays` = days since the earliest run fetched, or `windowDays` if there were no runs.
   `sampled_days = min(windowDays, max(rawSampledDays, MIN_RELIABLE_SAMPLE_DAYS))`.
   `low_confidence = rawSampledDays < MIN_RELIABLE_SAMPLE_DAYS`.
8. `per_class_minutes_monthly[c] = per_class_minutes_sampled[c] / sampled_days * 30`.
9. `extrapolation_factor = 30 / sampled_days`. Set it on the profile as its own field. Do not
   fold it into the minutes.

## `cache.ts`

A TTL + LRU map. 15-minute TTL, 200 entries max, keyed `owner/repo@windowDays`.

Include `wrap(key, produce)` that also dedupes **in-flight** promises, so two people estimating
the same repo at once produce one sample rather than two.

Cache the **profile**, not the comparison. Sampling is the slow, rate-limited part; the pricing
replay is microseconds. Caching only the profile means a catalog change takes effect immediately
instead of waiting out a TTL.

Nothing here is durable. A cold process re-samples, which is correct — the answer is a
measurement of a moving window, not a stored fact.

## Do not

- Do not add a filesystem or Redis cache tier.
- Do not retry a 403 automatically. Surface it; the caller decides.
- Do not swallow a classifier error to keep the sample going. One unknown label means the whole
  profile is wrong.

## Done when

- [ ] A scratch script calls `sampleCiUsageFromGitHub` against a real public repo and prints a
      profile
- [ ] That profile's `per_class_minutes_sampled` matches `pull_github_data.py` on the same repo
      and window, within rounding
- [ ] The same works for a private repo the token can see
- [ ] A repo with zero runs in the window returns a profile with empty minute maps rather than
      throwing
- [ ] Two concurrent calls for the same key produce one set of HTTP requests
