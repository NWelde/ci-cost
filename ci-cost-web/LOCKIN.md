# lockin — 02: packages/server, the real GitHub sampler and cache

**Behavior:** when the server samples a real GitHub repository, it now fetches actual Actions
run/job data from the GitHub REST API — matching `pull_github_data.py`'s algorithm exactly — and
caches profiles per `owner/repo@windowDays` for 15 minutes with in-flight deduplication, instead
of the previous stub that always returned a zero-minute profile.

Built on branch `integrate/ci-cost-web`, in the worktree at
`.claude/worktrees/packages-pricing/ci-cost-web` (same location as tasks 05 and 06).

## Files changed

- `src/sampler.ts` — rewritten. Was a stub that always returned zero measured minutes; now a full
  port of `skills/ci-cost/scripts/pull_github_data.py`. Kept every export the stub had
  (`GitHubApiError`, `InvalidRepoArgumentError`, `splitOwnerAndRepo`, `SampleOptions`,
  `sampleCiUsageFromGitHub`) with the same signatures, so `resolvers.ts` needed no changes — plus
  the new `computeJobDurationMinutes` export the plan calls for. Uses Node's built-in `fetch`
  against `https://api.github.com`, paginates with a generic `fetchAllPagesFromGithubApi` helper
  reused for both the runs list and each run's jobs list, fetches jobs through a bounded
  10-worker pool (`mapWithConcurrency` — not `Promise.all` over the whole run list, which would
  open one socket per run), and reuses `classifyRunnerLabels` from `@ci-cost/pricing` rather than
  reimplementing runner classification.
- `src/cache.ts` — new. `TtlLruCache<V>`, a TTL + LRU map with in-flight promise dedupe via a
  `wrap(key, produce)` method. A cache hit within the TTL skips `produce`; two concurrent `wrap`
  calls for the same key share one in-flight promise instead of firing two samples; a rejected
  `produce` is never cached, so one failed sample doesn't poison the next 15 minutes; past
  `maxEntries`, the least-recently-used key is evicted. Not wired into `resolvers.ts` in this
  task — see "What was deliberately left out."
- `test/sampler.test.ts` — new, written first by a Sonnet subagent. 34 tests covering
  `splitOwnerAndRepo`, `computeJobDurationMinutes` (including the `runner_id` falsy case in all
  three forms — `0`, `null`, `undefined` — which is the easiest part of this port to get subtly
  wrong), and `sampleCiUsageFromGitHub` end to end against a mocked `fetch`: required headers,
  visibility flow-through, pagination across multiple pages, job aggregation across multiple
  runs, classification + monthly-minutes math, `sampled_days`/`low_confidence` clamping,
  `window_possibly_truncated`, 404/403 → `GitHubApiError.status`, `UnrecognizedRunnerLabelError`
  propagation, and `maxRuns` auto-estimation vs. an explicit value.
- `test/cache.test.ts` — new, written first by the same subagent. 8 tests: TTL hit/expiry (via
  `vi.useFakeTimers`), independent keys, in-flight dedupe (the single-most-important case — the
  plan's own Done-when list says "Two concurrent calls for the same key produce one set of HTTP
  requests"), failure not poisoning the cache, and LRU eviction with recency tracking.
- `test/server.test.ts` — edited. Its `"surfaces NO_RUNS when the sampler returns an empty
  profile"` test relied on the *old stub's* default behavior (always zero minutes, no network
  call) to reach `NO_RUNS` without mocking anything. With the sampler now making a real HTTP
  call, that test started hitting the real network with a fake token and got `GITHUB_ERROR`
  instead. Fixed by injecting a fake `sampleUsage` via the resolver's existing
  `ResolverDependencies` injection point (the same pattern `resolvers.test.ts` already used
  elsewhere) rather than exercising the real network — this is fallout from the stub's removal,
  not a new requirement.

## How the pieces connect

`sampleCiUsageFromGitHub` is unchanged as an entry point — `resolvers.ts`'s `estimate` query still
calls it the same way. Internally, it now: (1) estimates a run cap from the repo's recent activity
when none is given, (2) fetches repo visibility, (3) fetches the windowed run list (paginated), (4)
fetches every run's jobs through the bounded worker pool, (5) classifies each completed job's
labels and accumulates minutes per runner class, (6) derives `sampled_days` from the earliest
fetched run and computes `per_class_minutes_monthly` and `extrapolation_factor` from that. `cache.ts`
exists as a standalone, fully-tested module but nothing currently calls its `wrap` — wiring it into
`resolvers.ts`'s default `sampleUsage` is the natural next step to make the "one sample per
concurrent request" behavior real end to end, not just provable in isolation.

## What was deliberately left out

- **`cache.ts` is not wired into `resolvers.ts`.** The plan's "Files to create" for this task lists
  only `src/github.ts` (built here as `src/sampler.ts`, matching the existing file name) and
  `src/cache.ts` — it doesn't ask for the wiring, and the Done-when item about concurrent calls
  producing one set of requests is fully verifiable against `cache.ts` directly (which the tests
  do). Wiring it in is a one-line change in `resolvers.ts`'s `createResolvers` default, but doing
  it here would be scope creep past what this task asked for.
- **The plan doc's stated constants were stale and not followed.** `plan/02-github-sampler.md`
  says `PER_PAGE = 100` and `JOB_FETCH_CONCURRENCY = 8`; the actual current
  `pull_github_data.py` uses `PER_PAGE = 50` (a comment there explains 100 reliably 502'd on large
  job listings, reproduced against `facebook/react`) and `JOB_FETCH_CONCURRENCY = 10`. Ported the
  Python file's real values, since it's the reference implementation and the plan doc had drifted.
- **A repo with genuinely zero Actions runs was not found for a live check.** The mocked unit test
  (`"returns an empty-but-valid profile (not a throw) for zero runs in the window"`) covers this
  path exhaustively; `octocat/Spoon-Knife`, tried as a live candidate, turned out to have real runs
  in its history, so it wasn't useful as a live zero-runs example. Not worth more time hunting for
  one given the unit coverage.

## Tests

Sonnet subagent wrote `test/sampler.test.ts` and `test/cache.test.ts` first, confirmed both red for
the right reason (`Cannot find module '../src/cache.js'`, `computeJobDurationMinutes is not a
function`, and `sampleCiUsageFromGitHub` never calling `fetch` at all) before any implementation
existed. Committed in that red state, then implemented `sampler.ts` and `cache.ts` against it.

`cd packages/server && npx vitest run test/sampler.test.ts test/cache.test.ts` — **42 tests, all
passing on the first implementation attempt** (34 sampler + 8 cache).

Repo-wide `npm test` — **pricing 59, server 83 (41 pre-existing + 42 new), web 73 — 215 passing.**
One pre-existing server test needed updating (see `test/server.test.ts` above); nothing else broke.

`npm run typecheck` and `npm run build` — both clean across all three workspaces.

**Live cross-validation against the Python reference** (the plan's own Done-when item): ran a
scratch script calling `sampleCiUsageFromGitHub("nwelde", "ci-cost", token, { windowDays: 30 })`
against the real GitHub API with a real `gh auth token`, then ran `pull_github_data.py
nwelde/ci-cost --window-days 30` with the same token. Results matched exactly (down to Python's
2-decimal display rounding): `sampled_run_count: 16`, `sampled_job_count: 19`, `measured_minutes:
28.05`, `per_class_minutes_sampled: { "linux-x64-default": 28.05 }`,
`per_class_minutes_monthly: { "linux-x64-default": 32.45 }`. The scratch script itself was deleted
after use, not committed — it was a one-off check with a hardcoded repo and a `gh auth token` call,
not a reusable tool.
