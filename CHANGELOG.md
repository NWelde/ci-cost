# Changelog

All notable design and implementation decisions for `ci-cost` are tracked
here, newest first.

## 2026-08-01

- Initial direction chosen: cross-vendor "what would this cost elsewhere"
  comparator, selected from a 10-direction brainstorm against market impact
  and fit with StarSling's existing `ci-speedup` / `ci-score` design
  principles.
- Added `design.md`: measured-usage-pass + modeled-cross-vendor-replay
  architecture, a versioned/snapshotted `pricing-catalog.json` (modeled on
  `ci-score`'s frozen spec) as the answer to keeping vendor pricing data
  from breaking the family's deterministic-and-local posture, and v0 scope
  (GitHub Actions, CircleCI, Buildkite, GitLab CI, one self-hosted
  estimate; no enterprise pricing, no org-wide aggregation, no migration
  cost estimation).
- No code yet — design stage only.
- Added a "Packaging" section to `design.md` clarifying `ci-cost` is an
  installable agent skill (`SKILL.md` + `references/`, installed via
  `npx skills add`, invoked as `/ci-cost` inside the user's own coding
  agent session) rather than a standalone CLI or hosted service.
- Revised "Packaging": corrected an overstatement that the skill needed an
  LLM for scoping, gap-fill, and prioritization. Fact-checked against
  `ci-speedup`'s own README (bundled Python/stdlib scripts do the actual
  work; gap-fill fires only in rare unmatched cases) and revised the
  design to match: `ci-cost`'s core is a plain deterministic script
  (sampling, catalog lookup, table output), testable on its own. The
  skill wrapper adds zero-setup invocation, conversational framing of
  output, and an optional narrow gap-fill step — not a requirement for
  the core computation. Softened the gap-fill language under "Solving the
  pricing-decay problem" to match: v0 flags unmatched labels as unknown
  rather than treating LLM gap-fill as a given.
- Scoped v0 down to a plain script, full stop. Removed all skill-packaging
  detail (`SKILL.md`, `npx skills add`, `/ci-cost` invocation,
  `skills/ci-cost/` paths) from `design.md` — added as an explicit non-goal
  instead, deferred to a later phase once the script itself works and is
  validated standalone. Report file references and vendor-catalog paths
  updated to drop the skill-directory framing.

## 2026-08-02

- Added `scripts/pull_github_data.py`: the data-collection half of
  `ci-cost` (usage-sampling and unrecognized-runner-handling features).
  Talks to the GitHub REST API directly over `urllib` (stdlib only) using a
  token from `GITHUB_TOKEN`/`GH_TOKEN`, lists workflow runs and jobs,
  classifies each job's runner labels against a fixed vocabulary (hard-fails
  loudly on anything unrecognized, per design), computes job duration from
  `started_at`/`completed_at` rather than GitHub's deprecated
  `.../timing` endpoint, and extrapolates sampled minutes per runner class
  to a monthly estimate. Diverges from `design.md`'s assumption of shelling
  out to the `gh` CLI — this talks to the API directly instead; worth
  reconciling in `design.md` later.
- Added a `low_confidence` flag to the usage profile: when a repo's
  observed CI history is younger than `MIN_RELIABLE_SAMPLE_DAYS` (1 day),
  the monthly extrapolation is still computed but flagged as unreliable
  instead of being presented as equally trustworthy as a properly sampled
  repo.
- Fixed an unescaped query-string bug in the API request builder
  (`urllib.parse.urlencode` instead of manual string interpolation) and
  added error handling in `main()` so API/classification failures print a
  clean message instead of a raw traceback.
- Renamed internal functions for readability per the new "Writing code"
  rule in `CLAUDE.md` (e.g. `_request` → `call_github_api`, `_paginate` →
  `fetch_all_pages_from_github_api`).
- Added `tests/pull_github_data/` (40 tests) covering runner
  classification, duration math, timestamp parsing, usage-extrapolation
  math including the `low_confidence` edge case, token handling (fake
  tokens only, never a real ambient one), and pagination — written and
  reviewed via two independent sub-agent passes (test-writing, then
  code review against the tests).

## 2026-08-02 (pricing data)

- Decided the pricing-catalog refresh model: full batch scraping every
  run (no vendor ever skipped based on a diff) combined with diff-based
  review (only manually verify fields that changed vs. the current
  catalog), plus a periodic full-reverify cadence as a backstop against a
  scraper being silently, consistently wrong on one field. No PRs — the
  original `pricing_feature.md` design called for opening a PR per
  refresh, which conflicts with this project's "never merge branches"
  rule; resolved by dropping PRs entirely rather than adding an exception
  to that rule.
- Added `scripts/scrape_pricing_data.py` and `scripts/pricing_vendors.json`:
  a maintainer-only tool that scrapes vendor pricing pages via the
  Firecrawl API (`POST /v2/scrape`) into a staging markdown file
  (`references/pricing-data.md`) for manual verification — it does not
  extract exact rate numbers itself, only produces reading material plus
  a per-vendor "Verified rate table" TODO section. `FIRECRAWL_API_KEY`
  added to `.env` (gitignored). Chose Firecrawl over a from-scratch
  stdlib scraper specifically to handle vendor pages that need JS
  rendering (CircleCI/Buildkite-style calculators); GitHub Actions'
  pricing docs alone wouldn't have needed it.
- `references/pricing-data.md` added to `.gitignore` — it's a
  regenerated staging artifact (like `feature-list.json`/`design.md`),
  not something that should be tracked in git history.
- Added `tests/scrape_pricing_data/` (80 tests, including one live test
  against the real Firecrawl API/real GitHub Actions billing page) via
  the same two-sub-agent test-then-review workflow used for
  `pull_github_data.py`, this time with an Opus review pass. Review found
  and a follow-up fix pass resolved: uncaught exceptions on malformed
  Firecrawl responses that crashed the whole batch over one bad vendor,
  silent truncation that could cut off the actual pricing table with no
  indication anything was lost, a missing `references/` directory
  crashing the write after API calls were already spent, unvalidated
  vendor-list JSON, and a non-zero exit code on partial vendor failure.
  Confirmed clean: API key handling has no leak path into the output
  file, stdout, or any exception message.
- Ran the scraper live against the real GitHub Actions billing page:
  confirmed it currently pulls the real per-minute rate table
  (Linux/Windows/macOS by core count) and storage rates cleanly, no
  truncation needed for this page.
