# lockin: confidence-bar

When `<ConfidenceBar extrapolationFactor truncated lowConfidence />` is rendered, it renders one
horizontal bar whose solid/hatched split reflects `1/extrapolationFactor`, whose height and
confidence styling follow `lowConfidence`, and whose right-edge tick follows `truncated`.

## Files changed

- `ci-cost-web/packages/web/src/components/ConfidenceBar.tsx` — implementation. A single `<div
  data-testid="confidence-bar">` flex row containing a solid fill (`width: 100/factor%`,
  `background: var(--measured)`) and a hatched fill (the remainder, `backgroundImage:
  var(--hatch-extrapolated)`), height 6px normally / 3px when `lowConfidence` (also exposed via
  `data-low-confidence` and a `confidence-bar--low` class so a caller can color a companion dollar
  figure in `--ink-muted` without ConfidenceBar rendering any text itself), and an absolutely
  positioned right-edge tick (`var(--excluded)`) rendered only when `truncated`.
- `ci-cost-web/packages/web/src/components/ConfidenceBar.test.tsx` — written first, by a Sonnet
  subagent, before any implementation. Fixed the component's public DOM contract (test ids, prop
  shape, inline-style conventions) so the implementation had one unambiguous target rather than
  being reverse-engineered from a description.

## How the pieces connect

Consumers (task 05's page/vendor rows) will import `ConfidenceBar` and place it under the measured
summary and under every vendor's dollar figure, per the spec's "same bar everywhere" intent. It
reads no state and does no math beyond the split — `extrapolationFactor`, `truncated`, and
`lowConfidence` all come from already-computed pricing data upstream; this component never
computes or adjusts a number, only renders one. Colors are pulled from the `--measured`,
`--hatch-extrapolated`, and `--excluded` custom properties defined in the `design-tokens` feature
(`styles.css`) via `var(...)` — no hardcoded hex anywhere in the component, enforced by tests.

## Verification

- `npx vitest run src/components/ConfidenceBar.test.tsx`: 11/11 pass. Confirmed first that the
  test failed cleanly on "Cannot find module './ConfidenceBar.js'" against the nonexistent file —
  the correct kind of pre-implementation failure, not a bug in the test.
- Full suite (`npm run test` from `ci-cost-web` root): 31/31 pass (20 from `styles.test.ts` + 11
  from `ConfidenceBar.test.tsx`).
- `npm run typecheck` and `npm run build`: both clean.

## Deliberately left out

- No row expansion, fade-in/stagger animation, or any other page chrome — those belong to task 05
  (web client) and were out of scope for this component.
- No `prefers-reduced-motion` media query inside this component: it renders no transition or
  animation in the first place (asserted by tests), so there is nothing for that query to
  override. The reduced-motion rule from the Motion section applies to row fade-in/stagger, which
  lives in task 05, not here.
- The tick's exact width (2px) and the bar's `position: relative` container styling are
  implementation choices not pinned by the test contract; a future accessibility pass may want to
  reconsider the tick's contrast/size but that's out of scope for this run.

## Task 04 (design system) status

Both decomposed features are done: `design-tokens` (palette, type scale, font loading in
`styles.css`) and `confidence-bar` (the `<ConfidenceBar>` component). Checking task 04's own
"Done when" list against what exists:

- [x] `styles.css` defines every listed token and nothing else defines a raw hex (enforced by the
      styles.css tests + the ConfidenceBar tests asserting no literal hex in its inline styles)
- [x] Fonts load with `display=swap` and a system fallback stack
- [x] `<ConfidenceBar>` renders correctly for factors of 1.2, 9.7, and 23 (tested explicitly)
- [ ] Reduced-motion media query verified in devtools — **not done**. No `@media
      (prefers-reduced-motion: reduce)` block exists yet anywhere in `styles.css`, because the
      motion it would disable (row fade-in/stagger) doesn't exist yet either — that's task 05's
      web-client work, not task 04's design-system tokens. This checklist item can't be
      meaningfully satisfied until there's motion to guard.

## Next slice

Task 05 (web client) is next in the plan sequence: the actual page, vendor rows, and the
fade-in/stagger + reduced-motion media query that the deferred checklist item depends on.

---

# idea: GitHub API rate-limit handling for the sampler

**Problem:** `ci-cost-web/packages/server/src/sampler.ts` (and its Python reference,
`skills/ci-cost/scripts/pull_github_data.py`) has zero rate-limit handling — no retry, no
backoff, no request-rate pacing. It lists a repo's runs, then fires one GitHub API call per run
to fetch that run's jobs through a 10-worker concurrent pool (`JOB_FETCH_CONCURRENCY`). For a
very-active repo (hundreds of runs in the sampling window), this can trip GitHub's rate limit —
today that surfaces as an opaque `GITHUB_RATE_LIMITED` GraphQL error with no retry attempted and
nothing sampled.

**Researched by a subagent** against `github.com/starslingdev/skills` (real clone, real source
read — this is the actual repo behind the `ci-speedup` and `ci-secure` sibling skills mentioned
in this project's README; both are StarSling's own tools, not separate companies):

- `ci-speedup/scripts/collect_runs.py`'s `GhClient` solves the *identical* N+1 (list runs, fetch
  each run's data) problem at real scale, with numbers backed by measured A/B runs against a
  541-run test repo (`gravitational/teleport`): a **token-bucket rate governor** pacing at
  600 req/min (67% of GitHub's documented 900/min secondary limit, aggregate not per-route) with
  a 100-request burst allowance, **on top of** (not instead of) a bounded concurrency pool
  (default width 12 — width 20 measurably tripped the secondary limit on their worst-case repo:
  2x slower, dropped findings). On a 403/429 it retries using the response's own `retry-after`/
  `x-ratelimit-reset` headers, floored at GitHub's documented 60s minimum, jittered, capped at
  300s, 3 attempts — and a discovered block is published to every worker thread, not just the one
  that hit it. A global circuit breaker (2 consecutive full-retry exhaustions, any failure kind)
  aborts the run in bounded time instead of hanging for hours, and every give-up is logged loud
  and counted toward a disclosed partial-coverage flag rather than silently shrinking the sample.
- `ci-secure/scripts/gh_utils.py` takes the opposite, lighter approach: batches everything into
  GraphQL calls (fewer requests to begin with) and just raises a typed `RateLimitError`
  immediately on a rate-limit response, no retry — reasonable for its lighter one-shot config-scan
  use case, not a fit for a heavy per-job sampler like this one.

**Recommendation, prioritized (not yet built — this is a design idea, not a task):**
1. Retry on 403/429 using `retry-after`/`x-ratelimit-reset`, floored ~60s, jittered, 2-3 attempts
   — highest value, lowest risk, directly fixes "opaque error, no retry."
2. A token-bucket pacing the sustained request rate (not just in-flight concurrency) — this is
   the actual fix for tripping the limit on a very-active repo's job-fetch wave.
3. A circuit breaker so a sustained block fails in bounded time instead of every remaining call
   serially burning its own retry budget.
4. Surface partial coverage (reuse or extend `windowPossiblyTruncated`) instead of the whole
   `estimate` query just throwing — lower priority, touches the shared `UsageProfile` shape and
   the UI.
5. Explicitly NOT recommended now: batching runs+jobs into GraphQL to cut request count. Real
   value, but a bigger lift and a port-fidelity question against the Python reference — a separate
   deliberate decision, not bundled into a rate-limit fix.
