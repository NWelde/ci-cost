# Changelog

All notable changes to the `ci-cost` skill are documented here. The format
follows [Keep a Changelog](https://keepachangelog.com/); the skill is
unversioned and updates by reinstall from `master`.

> **Note on the pricing catalog.** Vendor rate changes are tracked in
> `references/pricing-catalog.json` and its `catalog_version`, not here. This
> file records decisions about how the tool works; that file records what
> vendors charge, and the two move independently.

## [Unreleased]

### Added

- **2026-10-18** — Added a dashboard screenshot near the top of the README,
  captured from the React app using the deterministic sample fixture. The
  preview links to the frontend source and identifies the figures as demo data.

- **2026-08-06** — **Every monthly figure now states what it was extrapolated
  from.** A monthly number is the measured minutes times `30 / sampled_days`
  times a catalog rate. On `facebook/react` the sample was 1.31 days, so the
  multiplier is **22.9** — the headline dollar figure is roughly 4%
  observation and 96% assumption. That multiplier lived implicitly inside
  `per_class_minutes_monthly` and was never stated, so reports printed dollars
  in the same register as facts.

  Three tiers are now labelled, and the boundary between them is computed
  rather than phrased: **measured** (`usage.measured_minutes` over
  `usage.sampled_days` — the only observed figure), **extrapolated** (monthly
  minutes = measured × `usage.extrapolation_factor`), **modeled** (every
  `total_monthly_cost` = extrapolated × a catalog rate). `usage.short_sample`
  flags a window under seven days, where one release or quiet weekend moves
  the monthly figure materially.

  The factor is emitted by `pull_github_data.py` and, for profiles written
  before the field existed, re-derived in `build_comparison.py` from
  `per_class_minutes_sampled` and `sampled_days` — reporting `null` would drop
  the backing for every figure in the report. A test asserts the stated basis
  reproduces the headline, so a reader checking the arithmetic cannot find the
  report disagreeing with itself.

  SKILL.md phase 4 was rewritten to match: the basis goes in the figure's own
  sentence at first use rather than a closing caveat
  (`**$648.43/mo modeled** — 4,712.9 min measured over 1.31 days, ×22.9 →
  108,071 min/mo, at $0.006/min`), `short_sample` goes in the lead line, and
  two rules were added to the NEVER list — never state a monthly figure
  without its basis, and never pad the report with framing, restatement of a
  number already in a table, or editorialising. `examples/react-audit.md` was
  rewritten in that style: 93 lines, table-first, opening with a Basis section
  that separates what was observed from what was assumed.

- **2026-08-06** — **A vendor's unverified claims now reach the audit.** The
  `add-vendor` pipeline has always collected per-runner-class confidence, and
  `validate_vendor_draft.py` enforces that every `medium`/`low` claim is named
  in `needs_verification` with a stated issue — and then
  `merge_draft_into_catalog` wrote only `proposed_entry`, discarding the lot.
  The catalog could not distinguish a rate read off a published table from one
  inferred by symmetry, and an audit had no machine-readable way to gate on it.

  `needs_verification` is now an optional field on a catalog entry, carried
  through the merge, and `build_comparison.py` emits `has_uncertain_rates`
  beside `is_like_for_like` and `has_unmodeled_fees` — a third way a total can
  be less trustworthy than it looks.

  **Stated issues, not confidence grades.** The field is a list of
  `{runner_class, issue}` rather than a `high`/`medium`/`low` score, because
  the 8 already-merged vendors lost their original confidence data at merge
  time and assigning them a grade now would be exactly the guess this project
  forbids. Nine items were backfilled across gitlab-ci, ubicloud, depot and
  blacksmith by *transcribing* uncertainty those entries' own `notes` already
  stated in prose — beta tiers whose rate may move on GA, ubicloud's arm64
  default inferred by symmetry, blacksmith's macOS tier matched to the nearest
  available size rather than an exact one. No new judgement about any rate was
  made.

  The backfill surfaced something worth naming: **three of Depot's flags are
  uncertain *exclusions*.** Its `linux-arm64`, `windows-x64` and `macos` are
  mapped `null` — removed from its total and from `is_like_for_like` — while
  the vendor's own page lists macOS M2 Runners as a plan feature and shows a
  Windows Runners row with no unavailable marker. If those are in fact offered,
  the catalog is *understating Depot's coverage*, which is the opposite
  direction from every other caveat here. SKILL.md now requires that direction
  to be stated explicitly, because a reader will otherwise assume the error
  runs the usual way.

  SKILL.md also requires an issue to be surfaced **only when its runner class
  appears in the measured usage** (or is `null`). The flag is vendor-wide, but
  reciting a macOS caveat to a Linux-only repo is the same noise the skill
  already avoids elsewhere — on `facebook/react`, four vendors carry the flag
  and not one of the flagged classes is one react runs. Catalog bumped to
  **v0.3.0**.

### Fixed

- **2026-08-06** — **Four first-run defects, cleared for public release.**
  None of these produced a wrong cost figure; all four made a working audit
  look broken, or a broken one look fine.

  **An empty sample looked like a real audit.** A repo with no Actions runs
  in the window got a full eight-vendor table of `$0.00`, `low_confidence:
  false`, and nothing anywhere saying nothing had been measured. Adding fixed
  fees made it worse: a vendor's base fee is charged regardless of usage, so
  `depot` showed $20.00 against zero minutes and became the only non-zero row
  — an empty audit that reads as a very cheap repo. `build_comparison.py` now
  emits `usage.no_measured_usage`, and both the JSON and the report say the
  sample was empty and name the two things that cause it (the repo doesn't
  use Actions, or the window is too narrow). Deliberately kept distinct from
  `low_confidence`, which means there *was* usage but too little history to
  extrapolate from — collapsing them would lose the difference between "we
  measured nothing" and "we measured a little."

  **`ci-cost octocat` raised a traceback.** `args.repo.split("/", 1)` threw a
  bare `ValueError` on the most likely first typo a user makes, while every
  other failure in the codebase reports as `ci-cost: <message>` and exits 1.
  Now `split_owner_and_repo` raises `InvalidRepoArgumentError`, handled like
  everything else.

  **The runner-label alias file created a `references/` directory inside the
  audited repo**, which looks like something that project owns, and SKILL.md
  told the agent it was gitignored — true of *this* repo, false of the user's,
  where it showed up as an unexplained untracked file. Moved to
  `.ci-cost/runner-label-aliases.json`. It stays deliberately relative to the
  working directory, because it records what a particular audited repo calls
  its runners; the dot directory just makes it legible as tool state. SKILL.md
  now instructs the agent to disclose the file and let the user decide whether
  to commit or ignore it, rather than asserting something untrue about their
  repo. No migration path: any existing file at the old location is simply not
  found, and the next audit re-asks for the same human confirmation.

  **`.gitignore` was missing the audit's own intermediate output** —
  `usage-profile.json` and `comparison.json` are the same class of artifact as
  `ci-cost-report.md`, which was already ignored. Added, along with
  `.pytest_cache/` and `.claude/`.

### Changed

- **2026-08-06** — **CI badge temporarily removed from the README.** GitHub
  Actions has been in a `major_outage` for the last hour; every run since
  `76562cb` has died in `Set up job` with `Failed to resolve action download
  info`, before a line of this repo executed. The badge therefore rendered red
  on a public repository for a platform fault rather than a test failure. It
  will be restored once a run completes normally — the suite itself passes on
  Python 3.9 and 3.13 (588 tests), verified locally with `uv` and, for the test
  matrix, in run `1e0301f` on GitHub's own runners before the outage took the
  catalog job with it.

- **2026-08-06** — **README rewritten to match the format of
  [`starslingdev/skills`](https://github.com/starslingdev/skills).** It had
  grown to 453 lines with a table of contents, horizontal rules, and 15 tables
  — including three separate renderings of the same `facebook/react` audit,
  two of them stale. The sibling repo's README is 154 lines with no ToC, no
  dividers and no tables: prose with bold lead-ins, then Install / First run /
  Learn more / For maintainers / License, pointing at deeper docs rather than
  inlining them.

  Now 179 lines and zero tables. The three flags that make a total unreliable
  (`is_like_for_like`, `has_unmodeled_fees`, `has_uncertain_rates`) are stated
  once as prose instead of being explained in three places; the full worked
  example lives only in `examples/react-audit.md`, with its headline — react
  pays $0.00 because it is public, $648.43/mo had it been private — kept in the
  README as two sentences; the ASCII pipeline diagram and repository-layout
  tree were dropped in favour of links to `ARCHITECTURE.md` and
  `maintainers/`. Non-goals moved from a bullet list into a single "Out of
  scope" sentence.

  Removing duplication was also the point: the stale react tables existed
  because the same numbers were maintained in three places, and two of them
  drifted. One copy cannot disagree with itself.

- **2026-08-06** — **README states what `ci-cost` is for, and what it sits
  beside.** Two things were true of the project but absent from its own
  documentation.

  First, it is **not a billing tool** and never was. Sampled run history
  extrapolated to a month is an approximation of a figure GitHub reports
  exactly; presenting the tool as a spend dashboard invites comparison on the
  one axis where it loses. The README now says so in the opening, in the
  non-goals, and calls the tool what it is: an independent, vendor-agnostic
  cost *approximator*, for the two questions a billing page cannot answer —
  what the same workload costs elsewhere, and what a speed improvement is
  worth in dollars.

  Second, a new **"Using it with `ci-speedup` and `ci-score`"** section makes the
  composition explicit. `ci-cost` is the only one of the three that emits
  dollars, which makes it the layer that converts the other two into budget
  terms: before a speed pass it ranks runner classes by spend rather than
  duration (macOS bills 10x Linux, so the slowest job is often not the
  costliest one), and after a pass it prices the minutes removed. The skill's
  frontmatter now names `ci-speedup` and `ci-score` in its non-triggers instead
  of only describing their territory, so the handoff is explicit to whatever
  is routing between skills. No coupling: each skill still runs standalone and
  `ci-cost` consumes nothing from either.

  Also added to the non-goals: `ci-cost` ranks on modeled cost alone. Speed,
  reliability, support and coverage breadth sit outside the model and any of
  them can outweigh the dollar figure — a cheaper vendor here is cheaper, not
  better. Stating that matters more than usual for a tool whose whole claim is
  that it has no preferred answer.

  Removed on the same day: an earlier "Why not just multiply minutes by a
  rate?" section, which argued the case for the tool existing. Once the
  opening stated plainly what `ci-cost` is and is not, and the companion-skill
  section showed where it sits, that section was re-arguing a settled point —
  its billing-tool disclaimer duplicated the opening and the non-goals, and its
  four traps duplicated "Reading the output". The one claim with no other home,
  that every rate is hand-verified against a live pricing page with a source
  quote behind it, moved into "About the rates" where it belongs.

  Corrected on the same day: the section and the skill frontmatter initially
  said `ci-speed`. The skill is named **`ci-speedup`**, and both it and
  `ci-score` live as directories inside a single repository,
  [`starslingdev/skills`](https://github.com/starslingdev/skills), rather than
  as repositories of their own — all three links are now explicit and were
  checked against the live repo rather than assumed. Reading their frontmatter
  also sharpened the composition argument: `ci-speedup` already reports its
  findings in *runner-minutes saved*, which is precisely the unit `ci-cost`
  prices, so the handoff is direct rather than notional. Worth recording that
  `ci-score`'s own non-triggers route "CI speed, cost, or wall-clock audits"
  away and name `ci-speedup` for speed while naming nothing for cost.

- **2026-08-06** — **The test workflow declares `permissions: contents: read`
  explicitly.** It only runs tests and validates JSON, and the repository
  default is already read-only, but inheriting that meant least privilege
  depended on a setting that can be changed elsewhere. Stating it in the
  workflow keeps it true regardless — which matters most for pull requests from
  forks, the route outside vendor-rate contributions arrive by.

  Not yet configurable, and needed before accepting outside contributions:
  **run approval for external contributors.** GitHub gates this per repository
  (Settings → Actions → General → "Approval for running fork pull request
  workflows from contributors"), and the API rejects it outright while the
  repository is private — `Fork PR approval is not allowed for private
  repositories`. Once `ci-cost` is public it must be set to require approval
  for *all* outside contributors, so a maintainer reviews a fork's diff before
  any workflow runs on it. Public repositories default to requiring approval
  only from first-time contributors, which is weaker than intended here.

- **2026-08-06** — **CI runs on master are no longer cancelled by the next
  push.** The concurrency group used `cancel-in-progress: true` for every ref,
  which is right for a branch under active work and wrong for master: pushing a
  follow-up commit killed the run for the one before it, leaving a published
  commit with no verdict — observed immediately, when `55c198f` was cancelled
  by the next push.

  The first attempt at this only set `cancel-in-progress` conditionally, and
  did not work: `ef821ee` and `0f3e71f` were both cancelled afterwards, with
  **zero jobs ever started**. `cancel-in-progress` governs runs that are
  already executing; a run still *queued* when a newer one joins the same
  concurrency group is superseded regardless, which a slow runner queue makes
  easy to hit. The group itself now varies by SHA on master, so every commit
  there gets its own group and is never replaced, while branch and PR runs keep
  sharing a group per ref and still supersede each other.

- **2026-08-06** — **CI no longer runs twice per commit on an open pull
  request.** `on: [push, pull_request]` fired both events for every branch
  push, running the full 3.9/3.13 matrix plus the catalog job twice for
  identical trees. Pushes are now limited to `master`; branch commits are
  covered by their PR, and merges to master still get a direct run.

- **2026-08-06** — **The `facebook/react` example in README.md and
  `examples/react-audit.md` regenerated from a real audit** against catalog
  v0.2.0, replacing figures produced before public-repo pricing existed. The
  example now shows react's actual spend of **$0.00/month** with every
  alternative costing more — a deliberately unflattering demo, and the most
  honest one available: a tool that says "don't migrate, you are already free"
  is one to trust when it says the opposite. It also carries the $650.69
  private-repo counterfactual, the `runs-on` unmodeled-fee caveat, Depot's fee
  split, and a note on why ubicloud's rate is genuinely low rather than a
  catalog error. `examples/react-audit.md` had additionally been showing
  `react/react` rather than `facebook/react`.

### Added

- **2026-08-06** — **CI runs on GitHub Actions, on every push and pull
  request.** Until now the 500-odd tests only ever ran when someone
  remembered to run them, on whatever Python happened to be installed —
  including the merge of PR #17, which landed green only because it was
  checked by hand first. `.github/workflows/tests.yml` adds two jobs.

  The first runs the suite on **Python 3.9 and 3.13**. The README has always
  advertised 3.9+, and nothing had ever verified that claim: every local run
  was 3.12, and no 3.9 interpreter is installed on the development machine,
  so CI is the only place the floor can actually be tested. Both ends of the
  range are covered rather than a middle version, since testing the middle
  would let either end break unnoticed.

  The second validates the **pricing catalog** and every pending vendor
  draft, as its own job rather than a step inside the test run. Catalog PRs
  are the single case where this repo merges routinely (the standing
  exception to the never-merge rule), and a malformed vendor entry is
  precisely the failure that reaches a user as a confident wrong number
  instead of an error — so it gets its own red X rather than being buried in
  a test summary.

  Deliberately not added: a lint or format job (there is no lint step and no
  dependency to pin — the skill is stdlib-only, pytest is the sole dev
  dependency), and any special handling for `catalog/add-*` branches, which
  the push/PR triggers already cover.

- **2026-08-05** — **`--max-runs` is now auto-sized to the repo's own recent
  activity instead of a fixed default, and the skill always tells the user
  what value it used.** `pull_github_data.py` gained `estimate_max_runs`,
  which samples one page of the repo's most recent runs (no `since` filter),
  measures a real runs/day rate from it, and projects that rate across
  `--window-days` with a safety margin, clamped to `[MAX_RUNS_FLOOR=200,
  MAX_RUNS_CEILING=2000]`. `--max-runs` now defaults to this estimate rather
  than a flat `200`; passing `--max-runs N` explicitly still overrides it.
  `UsageProfile`/the JSON output gained `max_runs_used`, `max_runs_auto`,
  `estimated_runs_per_day`, and `window_possibly_truncated` (true when the
  sample actually hit the cap, meaning the requested window may not be fully
  covered). SKILL.md's Phase 1 no longer asks the user to pick a cap up
  front — it runs sampling with the auto-estimate, then always reports back
  what cap was used and why, explains what "max runs" means the first time,
  and — when the cap was hit even after auto-sizing — tells the user this is
  a known limitation of how much history can be pulled quickly and that a
  future version aims to sample more efficiently, rather than silently
  under-counting a busier-than-estimated repo. This supersedes the prior
  approach below of asking the user to set the cap manually before every run.

- **2026-08-05** — **Every catalog vendor must now declare a fixed monthly
  fee, and it is part of the total.** `base_monthly_cost` is a required
  field with the same three-state discipline as `runner_class_equivalents`:
  `0` means verified-no-fee, a number means that much every month, and
  `null` means a real fee exists that cannot be reduced to one figure — in
  which case `base_cost_note` must say what it is, and `has_unmodeled_fees`
  goes true so the vendor can't be presented as cheapest. Omitting the field
  is a hard error, because "nobody checked" and "verified free" read
  identically in a total and the difference is the whole point.

  RunsOn forced this. Its per-minute rates are a pass-through of AWS spot
  pricing with no markup, which makes it the cheapest row in most tables by
  a wide margin, and it separately charges a tiered annual license fee from
  EUR 300/yr. The catalog *knew* this — the vendor's own `notes` said "not
  modeled here" — but `build_comparison.py` never propagated `notes` into
  its output, so the caveat sat in the catalog with nothing downstream able
  to report it. A reader got "cheapest alternative: runs-on, $124.92/mo"
  with a materially incomplete number and no hint it was incomplete. Depot
  was the same failure in the priceable direction: its `plan_tier` string
  literally read "$20/mo base" while the total counted only minutes.

  `total_monthly_cost` is now `usage_monthly_cost` plus the fee, with both
  legs emitted so the arithmetic stays auditable instead of arriving as one
  figure to be taken on trust — and the ordering reflects it, so a vendor
  with cheap minutes and a large fee no longer sorts to the top on the
  minutes alone. `notes` now reach the payload too.

  Rejected: snapshotting an FX rate to price RunsOn's euro fee as a lower
  bound. A currency rate drifts faster than anything else in a catalog whose
  entire claim is reproducibility. Also rejected: dropping such a vendor
  into `could_not_price`, which would remove a real and genuinely cheap
  option over a fee small relative to its usage leg. Catalog bumped to
  **v0.2.0** — the required field is a breaking schema change.

- **2026-08-05** — **Public repositories are no longer billed for standard
  runners, and repo visibility is sampled to know.** GitHub does not charge
  for standard hosted runners on public repos; `ci-cost` did not model that,
  so auditing an open-source project produced a confident four-figure
  monthly spend against a real bill of $0. `pull_github_data.py` now reads
  the repo endpoint for visibility, and the pricing layer zeroes standard
  classes when the vendor's catalog entry declares
  `standard_runners_free_for_public_repos`.

  Two boundaries keep that honest. Larger (sized) runners *are* billed on
  public repos, so only non-sized classes are zeroed. And the flag is
  per-vendor rather than a global rule: a third-party runner host bills an
  open-source project like anyone else, which is exactly what makes the
  cross-vendor comparison meaningful for a public repo. Zeroed lines are
  marked `free_on_public_repo` so the report explains them rather than
  printing a table of bare zeroes that reads as a broken audit.

  A plan's **included minutes** are deliberately handled the opposite way —
  disclosed through `included_minutes_note`, never subtracted. The allowance
  belongs to the account and is shared across every repo under it, and a
  one-repo audit cannot see how much the other repos consumed. Netting it
  out here would attribute an account-wide allowance to a single repo, which
  is a guess dressed as arithmetic. Considered and rejected: asking the user
  their plan tier and subtracting it anyway.

- **2026-08-05** — **`ci-cost` SKILL.md's Phase 1 now asks about the
  `--max-runs` cap in the same breath as the window-days question, instead
  of only mentioning it as an after-the-fact report caveat.** `--max-runs`
  has always been a working flag on `pull_github_data.py` (200 by default,
  independent of `--window-days`), but nothing prompted the user to raise it
  — a busy repo asked for "3 months" would silently get only its newest 200
  runs, with the shortfall surfacing, if at all, as a caveat in the finished
  report rather than a choice offered up front. The skill now names the
  tradeoff before sampling runs: raising the cap costs more API calls and
  wall-clock time (one `list_jobs_for_run` call per additional run, fetched
  10 at a time per the concurrent job-fetching change above) and carries a
  small chance of tripping GitHub's secondary rate limits. No script change
  — `--max-runs` already accepted any value; this is purely the skill
  proactively asking instead of quietly defaulting, mirroring the existing
  precedent of always asking about the window rather than accepting its
  default unconfirmed.

- **2026-08-05** — **Job-history sampling now fetches each run's jobs
  concurrently instead of one at a time.** `sample_ci_usage_from_github`
  needs one `list_jobs_for_run` API call per sampled run (GitHub has no
  endpoint that returns per-runner-class minute totals without walking
  jobs), and that loop was sequential — a real run against facebook/react
  (200 runs, 1763 jobs) meant 1763+ blocking HTTP round trips back to back,
  which is why `--max-runs` defaults to a conservative 200: a busy repo
  exhausts that cap in about a day of history, well short of a useful
  window. The loop now uses a `ThreadPoolExecutor` fixed at
  `JOB_FETCH_CONCURRENCY = 10` (not exposed as a flag — a deliberate scope
  decision, not an oversight) so up to 10 job-fetch requests are in flight
  together; total API call count and rate-limit usage are unchanged, only
  wall-clock time drops. On any failure (a `GitHubApiError`, or an
  `UnrecognizedRunnerLabelError` surfacing from a fetched job), futures that
  haven't started yet are cancelled and the original exception is
  re-raised — matching this codebase's existing fail-loud philosophy rather
  than letting a doomed sample keep burning API calls. Futures already in
  flight are allowed to finish (`ThreadPoolExecutor` has no hard-cancel for
  those); no retry/backoff was added, same single-attempt behavior as
  before. `per_class_minutes`/`job_count` are only ever mutated from the
  main thread as futures are drained via `as_completed`, so no locking is
  needed; `earliest_run_at` is computed from the already-fetched run list
  before the thread pool starts, so it's unaffected by completion order.
  4 new tests in `tests/test_pull_github_data.py::TestSampleUsage`,
  including a `threading.Barrier`-based test proving the fetches are
  actually concurrent rather than serially wrapped in an executor.
  Independently reviewed by a Sonnet subagent; no findings.

- **2026-08-05** — **A label that's already on a known vendor's own
  infrastructure can now be resolved as such, instead of being forced through
  the "which GitHub-hosted class is this?" question, which had no correct
  answer for it.** The existing runner-label-alias escape hatch only ever
  resolved a custom label to a GitHub-hosted class — the right fix for a
  naming quirk like `ubuntu-latest-16-core-oss`, the wrong question for a
  label like `blacksmith-2vcpu-ubuntu`, where the job isn't on GitHub-hosted
  infra under a weird name at all, it's already running on Blacksmith.
  `load_runner_label_aliases` now also accepts a human-confirmed
  `"vendor:<id>"` value, validated against the vendor ids already present in
  `pricing-catalog.json` via a new `known_vendor_ids` param (`main()` loads
  the catalog to supply it; a `vendor:` value is refused if the id isn't a
  real catalog vendor, and refused outright if `known_vendor_ids` wasn't
  supplied at all — an unvalidated vendor id would be a guess).
  `classify_runner_labels` needed no change, since it already returns alias
  values verbatim. Deliberately the *easiest* fix, not the fullest one: it
  requires no catalog schema change and no automatic detection, only a
  slightly better question asked of a human who already knows the answer.
  Automatic detection (label-pattern fingerprints per vendor in the catalog,
  corroborated by job metadata such as a vendor's own setup-action step) was
  scoped and deliberately deferred to a later change.

  Downstream, a `vendor:<id>` pseudo-class must never be priced as a real
  runner class or silently dropped. `compute_current_vendor_cost.py` gained
  `split_vendor_attributed_minutes`, which strips it out before the
  missing-rate check (previously it would have raised
  `MissingRateForRunnerClassError` — the wrong failure, since nothing is
  missing from the catalog) and reports it in a new disclosed report section.
  `build_comparison.py` strips it from the usage profile before replaying
  against every vendor — so `replay_cross_vendor_cost.py` needed no change at
  all and never sees this concept — and reports it once at the top level as
  `vendor_attributed_usage`, deliberately kept separate from
  `is_like_for_like`/`excluded_line_items`, which mean "this vendor
  specifically can't run this class," a different claim from "this usage
  already belongs to a different vendor entirely." `SKILL.md` Phase 1 now
  asks which of the two questions applies before writing any alias, and the
  "never do" list gained a rule against guessing which one or accepting an
  unvalidated vendor id.

### Fixed

- **2026-08-05** — **An authenticated `gh` now actually works.** The README
  and SKILL.md both said an authenticated GitHub CLI was sufficient;
  `read_github_token_from_env` read only `GITHUB_TOKEN` / `GH_TOKEN`. Anyone
  who had run `gh auth login` and exported nothing — the common case — hit
  "No GitHub token found" on the very first command of the audit.
  `read_github_token` now falls back to `gh auth token`. An environment
  token still wins, since exporting one is a deliberate choice of identity
  that must beat whatever account `gh` happens to be logged into. Every
  gh-can't-help case (not installed, not logged in, empty output, timeout)
  returns None so the user gets the missing-token message rather than a
  subprocess traceback.

### Changed

- **2026-08-06** — **README repositioned around the cross-vendor question
  rather than "what did your CI cost?"** Docs only; no behaviour change.

  The old framing led with measuring current spend, which is the half of
  this tool with a better substitute: GitHub's own billing page and usage
  export report exactly what was charged, whereas `ci-cost` samples run
  history against a cap and extrapolates to a month. Leading with an
  estimate of a number the user can look up invited the fair objection that
  they could find their minutes and do the multiplication themselves.

  The README now leads with the part that has no substitute — replaying the
  same usage through other vendors' mechanics — and adds a "Why not just
  multiply minutes by a rate?" section naming the four ways that
  multiplication goes wrong: an omitted fixed fee, a vendor that can't run
  part of the workload, public-repo free tiers, and account-wide plan
  allowances. Those are not hypotheticals — three of the four were live bugs
  in this tool as recently as 2026-08-05 (see the entries above), which is
  the argument for the guardrails existing at all. The section also states
  plainly what `ci-cost` is *not*: a billing dashboard.

  A **planned** roadmap item was added for importing a GitHub usage-export
  CSV instead of sampling, which would remove the estimate from the
  current-spend figure entirely. Explicitly marked not implemented — the
  README describes shipped behaviour, and a roadmap entry is the only honest
  place for it until it exists.

  Also corrected: the Usage section still said the skill asks how many runs
  to cap the sample at, which stopped being true when `--max-runs` became
  auto-sized.

- **2026-08-05** — **Skill always asks for the history window before
  sampling, instead of silently defaulting to 30 days.** Previously
  `SKILL.md` only overrode the default when the user happened to name a
  window unprompted; now step 1 asks every time (suggesting 30 days so the
  user can just confirm), accepts any phrasing (day count, relative range,
  or absolute start date), and the agent converts that into
  `--window-days N` itself — `pull_github_data.py`'s own flag and default
  are unchanged. Also added a report caveat symmetric to the existing
  narrow-window one: a wide window (e.g. 300 days) is still capped at 200
  runs by default, so a busy repo may not get that much history sampled.
- **2026-08-04** — **Cleaned up the repo for public release.** Removed two
  informal scratch/planning docs whose content was already captured cleanly
  in `ARCHITECTURE.md` (`maintainers/ci-cost/pricing-converter-f.md`,
  `tests/pricing_feature.md`, `cross-vendor-replay-requirements.md`).
  Dropped references to sibling third-party products from `README.md` and
  both `SKILL.md` files, replacing the README table with a Roadmap section
  scoping v1 to GitHub Actions as the only usage source and v2 to adding
  other CI providers as sources, not just cross-vendor replay targets.
  Flattened `tests/` from one folder per feature to one module per feature
  with a single root `conftest.py` — the per-feature layout was never
  standard pytest convention and was only ever meant to be temporary.
  Pruned `maintainers/ci-cost/references/vendor-drafts/` down to only the
  vendors not yet merged into the catalog, since a merged vendor's draft is
  redundant with its catalog entry. Fixed a couple of stale doc references
  (`ARCHITECTURE.md` pointing at the gitignored `design.md`; maintainer
  `SKILL.md` implying the repo's own `.env` should hold the Firecrawl key).

### Added

- **2026-08-04** — **Custom runner-label naming can now be resolved
  interactively instead of only failing loudly.** Prompted by hitting
  `vercel/next.js`'s `ubuntu-latest-16-core-oss` labels — real GitHub-hosted
  sized runners wrapped in a non-standard name `SIZED_RUNNER_PATTERN` doesn't
  match. Scoped narrowly on purpose, per the four architecture decisions
  confirmed before building: the script stays non-interactive
  (`pull_github_data.py` still just raises `UnrecognizedRunnerLabelError`),
  resolution happens in `.claude/skills/ci-cost/SKILL.md` Phase 1 by asking
  the user which known GitHub-hosted class the label maps to, the answer
  persists to `references/runner-label-aliases.json` (gitignored, local —
  same reasoning as `feature-list.json`) so the same repo's next audit
  doesn't ask again, and only classes `is_known_runner_class` already accepts
  can be offered — `self-hosted` is never an offerable resolution, and
  `load_runner_label_aliases` rejects it or any unknown class in the file
  with `InvalidRunnerLabelAliasError`. This is a human confirming ground
  truth, not the model guessing, so it doesn't relax the
  never-guess-a-runner-class rule — it gives that rule a real escape hatch
  instead of a permanent dead end. `classify_runner_labels(labels, aliases)`
  checks aliases only after the built-in patterns fail to match, so an alias
  can never override a label the script already understands correctly.

- **2026-08-03** — **Packaged for distribution: `skills/ci-cost/` is the
  installable unit, `maintainers/ci-cost/` never ships.** `npx skills add`
  copies `skills/<name>/` wholesale, so the scripts and the pricing catalog had
  to move inside it. Catalog-authoring tooling — the `add-vendor` skill,
  `scrape_pricing_data.py`, `validate_vendor_draft.py`, `open_vendor_pr.py` —
  is deliberately excluded from a user install: `open_vendor_pr.py` opens pull
  requests against *this* repo, which would make no sense on someone else's.
  Maintainer scripts put the skill's `scripts/` on `sys.path` rather than
  keeping a second copy of the catalog schema that could drift. Added
  `README.md` with install instructions and `ARCHITECTURE.md`'s layout section.

- **2026-08-03** — **`ci-cost` is packaged as a skill wrapping the scripts,
  reversing a stated non-goal.** `design.md` listed agent-skill packaging under
  Non-goals and `CLAUDE.md` said not to add it unless asked. The reasoning for
  the reversal decided the report's whole shape: how a comparison should be
  explained depends on the repo. A vendor with no macOS runners is the headline
  for a repo that builds an iOS app and irrelevant noise for one that doesn't,
  and any fixed report template gets one of those two cases wrong. Interpreting
  computed facts for a specific repo is a judgment; producing the facts is not.
  The scripts stay runnable and tested without an LLM present — a requirement,
  not an accident — so `.claude/skills/ci-cost/SKILL.md` sits on top rather than
  replacing anything. This dissolved three open design questions that would
  otherwise have been hardcoded: how to rank a vendor that can't run the full
  workload, what the report leads with, and how much it editorializes.

- **2026-08-03** — **`scripts/build_comparison.py` prices a usage profile
  against every catalog vendor and emits JSON facts** — no prose, no ranking
  policy, no recommendation field. The current vendor is priced through the
  *same* replay path as everyone else, so its number cannot drift from the ones
  it is compared against. `is_like_for_like` marks a vendor that cannot run part
  of the workload; vendors are ordered cheapest-first for stable output, which
  is deliberately **not** a ranking, since a partial vendor has a smaller total
  and sorts high. An `ordering_note` in the payload says so, because any
  consumer ranking on `total_monthly_cost` alone will mislead.
  `excluded_cost_on_current_vendor` prices the classes a vendor can't run at the
  current vendor's rates — "excludes 320 macOS minutes" is only legible once it
  reads "$19.84/month" — and returns null rather than a misleading 0 when the
  current vendor has no rate for those classes either. A vendor missing a rate
  is recorded in `could_not_price` instead of aborting the comparison, so one
  half-finished catalog entry no longer blocks every other vendor; the current
  vendor still raises, since without it there is no baseline.

- **2026-08-03** — **Catalog updates go through a pull request the `add-vendor`
  skill opens itself** (`scripts/open_vendor_pr.py`), superseding two earlier
  decisions: that the maintainer hand-transcribes entries, and the 2026-08-02
  decision to drop PRs entirely. This moves the human check somewhere weaker — a
  diff can be approved at a glance where retyping a number cannot — so the PR
  body carries the evidence rather than only the figures: the quoted source line
  behind each rate, the mapping reasoning, every `needs_verification` item as a
  blocking note, and a checklist naming the non-high-confidence classes. Rows
  are ordered least-confident first. `CLAUDE.md` gained a narrow exception to
  its never-merge rule covering catalog PRs only.

- **2026-08-03** — **The `add-vendor` skill onboards one vendor into the
  catalog** (`.claude/skills/add-vendor/SKILL.md` + `validate_vendor_draft.py`).
  It scrapes a vendor's pricing page, proposes an equivalence map against the
  `github-actions` baseline, and writes a draft to
  `references/vendor-drafts/<vendor>.json`. `proposed_entry` is validated with
  the real catalog validator, so a draft that passes cannot fail once
  transcribed. Source-quoted evidence is required for every priced class *and*
  every class mapped to `null` — marking a class unavailable removes its minutes
  from that vendor's total, which makes it the highest-consequence claim in a
  draft.

- **2026-08-03** — **Catalog schema v2: rate fields depend on the archetype.**
  `rates` in dollars per minute for the per-minute models; `credits_per_minute`
  plus a positive `usd_per_credit` for `credit_based`. Keeping credits and
  dollars in separate fields leaves a credit-priced vendor's arithmetic auditable
  in the file rather than pre-multiplied into a flat rate. Vendors may also carry
  `runner_class_equivalents`, recording which of their own classes each runner
  class was priced against, validated to agree with the rate table in both
  directions.

- **2026-08-03** — **`scripts/replay_cross_vendor_cost.py`: one pure function
  per pricing archetype** over `(usage_profile, vendor_entry)`. No network, no
  LLM, so a pinned catalog version plus a usage profile always produce the same
  numbers. `replay_credit_based` keeps the credit subtotal in its line items
  rather than collapsing straight to dollars, since credits are how the vendor's
  own invoice reads.

- **2026-08-03** — **Vendor list expanded to 8**: gitlab-ci, starsling,
  blacksmith, warpbuild, depot, runs-on and ubicloud added, alongside
  github-actions. circleci, namespace and tenki have drafts staged but are
  not yet merged. Excluded: Buildkite (seat-based, out of v0), BuildJet
  (shutting down 2026-03-31), Cirrus CI (`cirrus-ci.org` no longer resolves
  in DNS).

- **2026-08-02** — **`references/pricing-catalog.json` and
  `scripts/load_pricing_catalog.py`**: the first real versioned catalog entry
  (github-actions, transcribed from an actual scrape) plus schema validation —
  required fields, string typing, allowed archetypes, finite non-negative rates,
  and duplicate-JSON-key rejection.

- **2026-08-02** — **`scripts/scrape_pricing_data.py`**: a maintainer-only tool
  that scrapes vendor pricing pages via the Firecrawl API into
  `references/pricing-data.md` for manual verification. It does not extract rate
  numbers itself, only reading material plus a per-vendor TODO section. Firecrawl
  was chosen over a from-scratch stdlib scraper specifically to handle vendor
  pages needing JS rendering; GitHub's own pricing docs wouldn't have needed it.

- **2026-08-02** — **`scripts/pull_github_data.py`**: the measured usage pass.
  Talks to the GitHub REST API directly over `urllib` rather than shelling out to
  `gh` as `design.md` assumed, computes job duration from
  `started_at`/`completed_at` rather than the deprecated `.../timing` endpoint,
  and extrapolates sampled minutes per runner class to a monthly estimate. A
  `low_confidence` flag marks a repo whose observed history is too short to
  extrapolate reliably, rather than presenting it as equally trustworthy as a
  properly sampled repo.

- **2026-08-01** — **`design.md`**: measured-usage-pass plus
  modeled-cross-vendor-replay architecture, with a versioned snapshotted
  `pricing-catalog.json` as the answer to vendor pricing decaying under a tool
  that claims to be deterministic.

### Changed

- **2026-08-04** — **The skill now honors a user-requested sample window
  instead of always sampling the hardcoded default.** `pull_github_data.py`
  already accepted `--window-days`/`--max-runs`, but Phase 1 of
  `.claude/skills/ci-cost/SKILL.md` hardcoded the bare invocation with no
  mention of them, so a user asking for "just the last week" or "the full
  month" had no documented path to get it — it only worked when I happened to
  translate the request into a flag myself. Phase 1 now states the default (30
  days / 200 runs) up front and says to override it from a stated request
  instead of applying the default silently. Also notes `low_confidence` means
  the earliest sampled run was under a day old, not that the window was too
  small in general, and that narrowing the window should be disclosed in the
  report, not just in the command. Found from the two facebook/react runs in
  this session: a 40-run sample and a 200-run sample of the same repo, same
  day, extrapolated to 23,702 and 55,922 monthly minutes respectively — a
  2.4x spread from window size alone.

- **2026-08-04** — **The skill now has to tell the user the report exists.**
  Phase 6 added to `.claude/skills/ci-cost/SKILL.md`. Every earlier phase
  described producing `ci-cost-report.md`; none said to mention it afterwards,
  so an audit could finish having written a file the user had no reason to know
  about. The new phase also requires surfacing `low_confidence`, any
  `is_like_for_like: false` vendor and anything in `could_not_price` in that
  same message — those are the findings where not opening the file leads
  directly to a wrong conclusion. Found by running the skill end-to-end for the
  first time.

- **2026-08-04** — **`ci-cost-report.md` is gitignored.** The
  `opt-in-full-report` feature had called it "a gitignoreable
  `ci-cost-report.md`" since it was written, but nothing was ever added to
  `.gitignore`, so a real audit's output — naming the audited repo and its CI
  volume — was one `git add` away from this repo's history.

- **2026-08-03** — **The determinism claim is narrowed to the math, not the
  prose.** `design.md` said the computed comparison is 100% reproducible, which
  stays true of `build_comparison.py`'s output but is not true of an LLM-written
  report. The numbers in a report are reproducible; the wording around them
  isn't, and the doc now says so rather than quietly overclaiming.

- **2026-08-03** — **An LLM is allowed to author the catalog, never to compute
  with it.** Vendors don't share a runner-class vocabulary, so something has to
  decide that GitHub's `linux-x64-default` corresponds to CircleCI's
  `docker/medium`. That judgment is made by an LLM inside a maintainer-invoked
  skill which emits a draft for human verification. The determinism guarantee is
  unaffected: it says a pinned catalog plus a usage profile always produce the
  same numbers, which says nothing about how the catalog's contents were
  originally authored.

- **2026-08-03** — **Per-seat vendors are out of v0, resolving a conflict
  between two project docs.** `design.md` listed Buildkite in v0 coverage while
  `tests/pricing_feature.md` said seat-based vendors are ignored. The latter
  wins: a per-seat cost is not a function of the sampled usage profile, so it
  cannot be computed without new user-supplied input.
  `per_active_user_flat_plus_usage` was removed from `ALLOWED_PRICING_MODELS` —
  with no v0 vendor using it and no validation rules or replay function for it,
  accepting it would let a catalog entry pass validation that nothing could
  compute, surfacing the failure late in the replay layer rather than at load
  time where every other catalog problem does.

- **2026-08-03** — **`compute_current_vendor_cost.py` sources rates through the
  catalog** instead of regex-parsing a "Verified rate table" markdown section out
  of `references/pricing-data.md`. `PricingDataParseError` is gone with it, and
  the report prints the catalog version alongside the snapshot date.

- **2026-08-02** — **Runner classification captures architecture, not just OS**,
  matching the dimensions GitHub's own rate table bills on (`actions_linux` and
  `actions_linux_arm` are different rates). Default non-sized Linux x64 jobs get
  their own explicit `linux-x64-default` bucket, since GitHub bills that as
  either $0.002/min or $0.006/min and nothing in job data indicates which —
  deliberately left unresolved rather than guessed.

### Fixed

- **2026-08-04** — **`per_page=100` made large job listings 502 every time.**
  Sampling `facebook/react` failed reproducibly on one run with 183 jobs.
  Confirmed as a GitHub-side limit, not a transient blip or a bug here:
  against that same URL, `per_page=100` returned 502 on every attempt while
  `per_page=30` and `per_page=50` returned 200. `PER_PAGE` dropped from
  GitHub's documented maximum of 100 to 50. Costs one extra request per 50
  items; the max was not usable on repos with large matrix fan-out.

- **2026-08-04** — **Jobs cancelled while still queued counted queue time as
  billable minutes.** A second instance of the skipped-job bug class, found
  in the same `facebook/react` data: a job cancelled before starting reports
  `runner_id: 0` — not `null` — with empty `steps`, real `labels`, and
  `started_at`/`completed_at` spanning the whole queue wait. Because its
  labels are populated it did not crash the way the skipped-job case did; it
  silently added ~41 minutes of non-billable queue time per job to the usage
  profile, which is worse — a wrong number with no signal. Common in practice,
  since a superseded run gets auto-cancelled on every new push. The guard is
  now a falsy check on `runner_id`, covering both `null` and `0`.

- **2026-08-04** — **Skipped jobs crashed usage sampling with
  `UnrecognizedRunnerLabelError`.** Found by running `pull_github_data.py`
  against `redis/redis` and `facebook/react`: GitHub stamps `started_at`/
  `completed_at` on a job skipped by an `if:` condition even though it never
  ran on any runner — `runner_id` stays `null`, `labels` comes back empty,
  and the two timestamps can land in either order (`completed_at` one second
  *before* `started_at` was observed in the wild). `compute_job_duration_minutes`
  counted these as completed jobs with a spurious near-zero-or-negative
  duration and handed their empty label list to `classify_runner_labels`,
  which correctly refused to guess and aborted the whole sample. This affects
  any repo with conditional jobs in its workflows, which is most real-world
  CI. Fixed by treating `runner_id is None` as "never ran, zero billable
  minutes" and skipping the job before classification, the same way an
  in-progress or queued job is already skipped — and by raising loudly
  instead of silently subtracting minutes if a job with a real runner ever
  produces a negative duration some other way.

- **2026-08-03** — **The skill could not find its own pricing catalog once
  installed.** Default paths were relative strings (`references/pricing-catalog.json`),
  which resolve against the working directory — and an installed skill runs with
  the *user's* repository as cwd, so the catalog was looked for inside their
  project rather than beside the code reading it. Reproduced before the fix:
  running `build_comparison.py` from any other directory failed with "Pricing
  catalog file not found". `skill_paths.py` now resolves everything from
  `__file__`, so it is correct from the repo, from an install under
  `~/.claude/skills/`, or from anywhere else. `SKILL.md` gained a `$SKILL_DIR`
  convention for the same reason — its commands previously assumed cwd was the
  ci-cost checkout.

- **2026-08-03** — **Malformed usage profiles reached a raw traceback.**
  `build_comparison.py` read `per_class_minutes_monthly`, `owner` and `repo`
  with no validation, while `compute_current_vendor_cost.validate_usage_profile`
  already existed and was simply not called. Minutes given as `"500"` raised a
  `TypeError` from inside the replay layer — and against an integer rate would
  not have raised at all, since `"500" * 2` silently produces a string. Negative
  and NaN minutes were priced straight into totals. `KeyError` was also removed
  from `main()`'s except tuple, where it was masking real bugs.

- **2026-08-03** — **A zero-minute excluded class made
  `excluded_cost_on_current_vendor` wrongly `null`**, which by that field's own
  contract means "the current vendor has no rate either" — when it does, and the
  answer is `0.0`. Reachable in practice: `pull_github_data.py` rounds monthly
  minutes to two decimals, so a barely-used class can land on zero. Fixed by
  reading the `rate_per_minute` the replay layer already emits (dollars per
  minute for every archetype, credit-based included) instead of re-deriving it
  as cost divided by minutes.

- **2026-08-03** — **`build_comparison.py`'s output aliased the caller's usage
  profile**, so mutating the returned document mutated the input.

- **2026-08-03** — **`SKILL.md` promised a figure the script may not provide.**
  It said `excluded_cost_on_current_vendor` "gives you that figure" without
  noting the field is absent when nothing is excluded and `null` when the current
  vendor lacks the rate — sitting next to "never fill in a missing rate", exactly
  the ambiguity that yields a fabricated dollar amount. It also told the agent to
  name missing runner classes for every `could_not_price` entry, but the
  `unsupported_pricing_model` branch always emits an empty list.

- **2026-08-03** — **An uncertain rate could reach the maintainer looking
  verified.** `validate_vendor_draft.py` matched runner-class names against free
  prose to decide whether an uncertain class had been flagged, so a note about
  `macos-12-core` silently discharged the obligation for `macos` — one name is a
  prefix of the other. Replaced with structured `{runner_class, issue}` entries,
  so there is no substring matching at all. The test fixtures gained multiple
  runner classes in the same pass, since a single-class fixture is what hid the
  bug.

- **2026-08-03** — **`get_vendor_rate_table` would have handed credits to a
  caller expecting dollars.** It returned whatever sat in `rates` regardless of
  archetype; once a credit-based vendor existed, CircleCI's ~10 credits/min would
  have read as $10/min — overstating cost by roughly three orders of magnitude,
  and looking like a plausible number rather than an error. It now refuses any
  vendor not priced in dollars per minute.

- **2026-08-03** — **A vendor's unavailable runner classes could not be told
  apart from ones nobody had mapped.** An explicit `null` in
  `runner_class_equivalents` now means "verified to have no equivalent" —
  excluded from the total and disclosed — while a class merely absent from the
  map fails loudly. Collapsing the two would let a forgotten mapping silently
  drop minutes from a vendor's total and make it look cheaper than it is, which
  is the exact distortion the exclude-and-disclose design exists to prevent.

- **2026-08-02** — **Unescaped query strings and raw tracebacks in
  `pull_github_data.py`**: `urllib.parse.urlencode` replaced manual string
  interpolation, and `main()` gained error handling so API and classification
  failures print a clean message instead of a stack trace.

## 2026-08-01 — Project start

Initial direction chosen: a cross-vendor "what would this cost elsewhere"
comparator, selected from a 10-direction brainstorm against market impact and
technical feasibility.
