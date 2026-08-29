# lockin — 05: packages/web, the client

**Behavior:** when a user enters an `owner/repo`, picks a window (7/30/90 days), and clicks
Estimate, the web client fetches an estimate from the local GraphQL server and renders a full
vendor cost ledger — or the correct idle/sampling/no-runs/error state — with every caveat
(extrapolation factor, confidence, exclusions) visible.

Built on branch `integrate/ci-cost-web`, in the worktree at
`.claude/worktrees/packages-pricing/ci-cost-web` (this is where tasks 01–04 were already merged;
the sibling `ci-cost-web/` directory on `master` has none of that yet — see "note on the worktree
layout" below).

## Files changed

- `src/api.ts` — new. The client's sole network boundary. One `fetch("/graphql", ...)` POST per
  `fetchEstimate(repo, windowDays)` call. Hand-written types mirroring the GraphQL schema
  (`Estimate`, `UsageProfile`, `VendorEstimate`, `LineItem`, `ExcludedLineItem`). A GraphQL
  `errors` response, or a non-2xx/unparseable HTTP response, both become a thrown `EstimateError`
  carrying `.code` — the UI branches on that, never on message text.
- `src/components/RepoInput.tsx` — new. Text input + 7/30/90 window `<select>` + Estimate button.
  Enter and the button both call the same `onSubmit(repo, windowDays)` path. Disabled while
  `loading`.
- `src/components/MeasuredSummary.tsx` — new. Renders the measured facts (minutes, sampled
  days/runs/jobs, visibility) as text, the extrapolation factor as `×9.7 to reach a month`, and a
  `<ConfidenceBar>` wired to `extrapolationFactor` / `windowPossiblyTruncated` / `lowConfidence`.
- `src/components/LineItemTable.tsx` — new. Per-runner-class rows (class, monthly minutes,
  rate/min, cost). Credit columns (`creditsPerMinute`/`monthlyCredits`) appear only when at least
  one line item has them. Excluded rows render below with "not available" instead of a cost.
  `baseCostNote` renders under the table when present.
- `src/components/VendorRow.tsx` — new. Vendor name + total + `<ConfidenceBar>` + meta line
  (pricing model, snapshot date). Conditionally renders the three caveats (`excludedMonthlyMinutes
  > 0`, `hasUnmodeledFees`, `needsVerification`) each marked with an `excluded`/`verify` class. The
  row is a button that toggles a `<LineItemTable>`, collapsed by default.
- `src/components/ErrorNotice.tsx` — new. Displays a given `message` verbatim plus a "Try again"
  button; does not re-derive copy from the error code itself (the caller already resolved that).
- `src/App.tsx` — new. Owns the state machine (`idle | sampling | no_runs | error | success`),
  calls `fetchEstimate` directly, and renders the matching state/copy per the plan's table. Keeps
  the last submitted `{repo, windowDays}` so "Try again" resubmits the same query. Result heading
  reads `Estimate for {repo}` — the button's verb, never "Submit".
- `src/main.tsx` — edited. Was rendering a placeholder `<div>ci-cost</div>`; now renders `<App />`.

## How the pieces connect

`main.tsx` mounts `<App>`. `App` renders `<RepoInput>` and holds all state. Submitting calls
`runEstimate`, which sets `sampling`, calls `api.ts`'s `fetchEstimate`, and on success moves to
`success` (state carries the `Estimate` and the submitted repo string); on an `EstimateError` with
code `NO_RUNS` it moves to `no_runs` with the plan's own copy (not the raw server message); any
other error moves to `error` and renders `<ErrorNotice>`, whose retry button re-calls
`runEstimate` with the same last-submitted repo/window. On success, `App` renders
`<MeasuredSummary>` (which owns its own `<ConfidenceBar>`), then one `<VendorRow>` per vendor
(each owning its own `<ConfidenceBar>` and, when expanded, a `<LineItemTable>`), then a footer with
`disclaimer` and `catalog v{catalogVersion}`.

## What was deliberately left out

- **The real GitHub sampler doesn't exist.** `packages/server/src/sampler.ts` is a stand-in stub
  (its own header says so: "STAND-IN for plan/02-github-sampler.md, which has not been built
  yet") that always returns zero measured minutes. I did not build it — that's task 02's scope,
  not task 05's, and rewriting it wasn't part of what was asked. This means task 05's own
  "Done when" item "a real repo produces a full ledger against the local server" is not
  currently satisfiable — every real repo comes back `NO_RUNS`, verified against `vercel/next.js`
  (40,000+ real Actions runs on GitHub) through the live server with a real `gh auth token`
  credential. **The natural next slice is building the real sampler (task 02).**
- No visual/keyboard verification in an actual browser: the Playwright MCP server failed to
  connect this session, so the "keyboard-only pass," "clean at 360px," and "every state reachable
  by hand" items in the Done-when list are unverified. I confirmed instead: `npm run build`
  produces `packages/web/dist`, the Vite dev server serves and compiles the app without errors,
  and the live GraphQL server (with a real token) returns a well-formed `NO_RUNS` error through
  the real API path — but nobody has looked at the rendered page.
- No new npm dependencies (no Apollo/urql/Relay/codegen, no chart library, no `localStorage`),
  per the plan's "Do not" list.

## Note on the worktree layout

This branch (`integrate/ci-cost-web`) already exists checked out at
`.claude/worktrees/packages-pricing/ci-cost-web` (a locked worktree). I did all task-05 work
there rather than in the `ci-cost-web/` directory under the repo's `master` checkout, which has
no `packages/` at all.

## Tests

Sonnet subagent wrote 7 new failing test files first (`api.test.ts`, and one per new component,
plus `App.test.tsx`), confirmed red for the right reason (missing-module errors). I then
implemented each file and reran its test in isolation before moving to the next.

`cd packages/web && npm test` — **9 test files, 73 tests, all passing** (2 pre-existing +
7 new).

Repo-wide `npm test` (all three workspaces) — **pricing 59, server 41, web 73 — 173 passing,
nothing else broken.**

`npm run typecheck` (all three workspaces) — clean.

`npm run build` — succeeds, emits `packages/web/dist`.
