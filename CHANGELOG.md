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

## 2026-08-03

- Expanded `classify_runner_labels` in `pull_github_data.py` to capture
  architecture (x64/arm64), not just OS — matching the dimensions GitHub's
  own scraped rate table actually bills on (`actions_linux` vs
  `actions_linux_arm` are different rates). Also normalized sized-runner
  class names to use `linux`/`windows` consistently instead of the raw
  `ubuntu`/`windows` label prefix. Default (non-sized) Linux x64 jobs get
  their own explicit `linux-x64-default` bucket, since GitHub bills that
  as either $0.002/min or $0.006/min and nothing in job data indicates
  which — deliberately left unresolved rather than guessed.
- Added `scripts/compute_current_vendor_cost.py`: reads a usage-profile
  JSON file plus a per-vendor "Verified rate table" markdown section in
  `references/pricing-data.md`, computes current-vendor cost only (no
  cross-vendor comparison — deferred, per design.md's non-goal). Assumes
  the higher rate for `linux-x64-default` and states that assumption as a
  caveat in the rendered report. Added a matching `--output` flag to
  `pull_github_data.py` so usage profiles can be saved to a file instead
  of only printed to stdout.
- Built and reviewed via the sub-agent test-then-review workflow (Sonnet
  writes tests, Opus reviews). Review found and a follow-up fix pass
  resolved: `main()` crashing with a raw traceback on wrong-shape usage
  profiles, `nan`/`inf`/negative rate values parsing silently instead of
  being rejected, unguarded output-file writes, a rate table missing its
  header separator row silently dropping the first data row instead of
  erroring, an unrelated second markdown table getting merged into the
  rate table, a four-hash heading accidentally matching the three-hash
  pattern, and sub-cent line-item costs rounding to a misleading $0.00.
  Regression tests for all of these were kept (not deleted after
  confirming the fix, per updated preference).
- Added `references/pricing-catalog.json`: the first real, versioned
  pricing catalog entry (github-actions), with rates transcribed from the
  actual Firecrawl scrape of GitHub's billing docs. Added
  `scripts/load_pricing_catalog.py` to load and validate it (required
  fields, string typing, allowed pricing-model archetypes, finite/
  non-negative rates, duplicate-JSON-key rejection). Same review pass
  found and fixed: `get_vendor_rate_table` raising a raw `KeyError`
  instead of a typed error on an unvalidated catalog, silently-collapsed
  duplicate JSON keys, unvalidated scalar field types (`catalog_version`,
  `plan_tier`, `source_url`, `snapshot_date` could be `null`/wrong type
  and still pass), a missing/unvalidated catalog-level `disclaimer`
  field, and an unvalidated `notes` field shape. Regression tests kept.
- **Known integration gap:** `compute_current_vendor_cost.py` still reads
  rates from the ad-hoc `references/pricing-data.md` table, not from the
  new `references/pricing-catalog.json`. Rewiring it to use
  `load_pricing_catalog.py` is the next logical step before cross-vendor
  replay becomes possible.
- **Integration gap above now closed:** `compute_current_vendor_cost.py`
  reads rates through `load_pricing_catalog.py` instead of regex-parsing
  a "Verified rate table" markdown section out of
  `references/pricing-data.md`. Deleted `PricingDataParseError` and the
  markdown-shape comment block along with it; the report now prints the
  catalog version alongside the snapshot date, and
  `MissingRateForRunnerClassError` points the maintainer at
  `references/pricing-catalog.json`. Usage-profile validation also gained
  per-class minute checks (must be finite, non-negative numbers).

## 2026-08-03 (cross-vendor replay groundwork)

- Started the `cross-vendor-replay` feature branch and wrote
  `cross-vendor-replay-requirements.md`, resolving the decisions that had
  the feature blocked at `status: deferred`.
- **Vendor scope settled, resolving a doc conflict.** `design.md` listed
  Buildkite (`per_active_user_flat_plus_usage`) in v0 coverage while
  `tests/pricing_feature.md` said seat-based vendors are ignored. The
  latter wins: a per-seat cost is not a function of the sampled usage
  profile, so it cannot be computed without new user-supplied input.
  First-pass vendors are github-actions (have), circleci
  (`credit_based`), gitlab-ci, and starsling (both
  `per_minute_by_runner_class`). `design.md` still needs updating to
  match.
- Removed `per_active_user_flat_plus_usage` from
  `ALLOWED_PRICING_MODELS` in `scripts/load_pricing_catalog.py`. With no
  v0 vendor using it and no validation rules or replay function for it,
  leaving it accepted would let a catalog entry pass validation that
  nothing could compute — the failure would surface late, in the replay
  layer, instead of at load time where every other catalog problem does.
  A comment records why it is absent and what to restore alongside it.
  `self_hosted_compute_estimate` is equally unimplemented but stays
  listed, since whether to build it is still an open question.
- **LLM placement decided.** An LLM proposes cross-vendor runner-class
  equivalences, but only at catalog-authoring time inside a
  maintainer-invoked onboarding skill, and it never writes
  `pricing-catalog.json` — it emits a draft for manual verification. This
  does not weaken `design.md`'s "no LLM in the cost-computation path"
  claim: determinism is the guarantee that a pinned catalog version plus a
  usage profile always produce the same numbers, which says nothing about
  how the catalog's contents were originally authored, and a human
  verification step sits in between.
- **Catalog schema to become archetype-dependent**, so a credit-based
  vendor stores credits/minute and $/credit separately rather than having
  the conversion pre-multiplied into a flat rate — keeping the arithmetic
  auditable in the file.
- **Unsupported vs unmapped runner classes must stay distinguishable.**
  A vendor that genuinely cannot run a job type (no macOS machines, say)
  gets an explicit `null` in its equivalence map, and its cost is reported
  for the classes it does cover plus a disclosure of the excluded minutes.
  A class simply missing from the map is an error, not an exclusion. If
  both were represented by absence, forgetting to map a class would
  silently drop those minutes from that vendor's total and make it look
  cheaper than it is — the exact distortion the exclude-and-disclose
  choice exists to prevent.
- Noted, undecided: whether the report should disclose that Starsling
  authors the sibling `ci-speedup`/`ci-score` tools when Starsling appears
  in a comparison it produces.
- **Implemented catalog schema v2** in `scripts/load_pricing_catalog.py`:
  - `rates` is no longer a field every vendor must carry. Which field
    holds the per-class rates now depends on the archetype
    (`RATE_FIELD_BY_PRICING_MODEL`): `rates` for the dollars-per-minute
    archetypes, `credits_per_minute` plus a positive `usd_per_credit` for
    `credit_based`. A missing rate table is now reported by an
    archetype-specific error naming the pricing model, rather than by the
    generic missing-required-fields check.
  - `get_vendor_rate_table` now refuses any vendor not priced in dollars
    per minute instead of returning whatever sits in `rates`. Previously
    it would have handed a credit-based vendor's credit counts to a caller
    expecting dollars — CircleCI's ~10 credits/min read as $10/min,
    overstating cost by three orders of magnitude. Added
    `get_vendor_entry` as the shared, typed lookup underneath it.
  - Added optional `runner_class_equivalents`, recording which of the
    vendor's own native classes each runner class was priced against.
    Validation requires it to agree with the rate table in both
    directions: a mapped class with no price, or a priced class missing
    from the map, both raise. `github-actions` omits the field entirely,
    being the baseline vocabulary.
  - Added `get_unavailable_runner_classes`, returning only the explicit
    nulls. A class absent from the map is deliberately not returned — it
    is unmapped, not unavailable, and must fail loudly at replay time.
  - 28 new tests covering the archetype split, credit validation, the
    equivalence-map agreement rules, and the unmapped-vs-unavailable
    distinction. Suite: 211 passed, 1 skipped.
<<<<<<< HEAD

## 2026-08-03 (vendor onboarding)

- Added the `add-vendor` skill (`.claude/skills/add-vendor/SKILL.md`) plus
  `scripts/validate_vendor_draft.py` and 100 tests. The skill scrapes a
  vendor's pricing page, extracts its rate structure, and proposes an
  equivalence map against the `github-actions` baseline — writing a draft
  to `references/vendor-drafts/<vendor>.json`. It never writes
  `references/pricing-catalog.json`; that stays a hand transcription.
- `validate_vendor_draft.py` validates `proposed_entry` with the real
  catalog validator, so a draft that passes cannot fail once transcribed.
  It also requires source-quoted evidence for every priced class *and*
  every class mapped to `null` — marking a class unavailable removes its
  minutes from that vendor's total, which makes it the highest-consequence
  claim in a draft.
- An Opus review pass found and a fix pass resolved: `needs_verification`
  originally matched runner-class names against free prose, so a note
  about `macos-12-core` silently discharged the obligation for `macos`
  (one name is a prefix of the other) and a low-confidence rate reached
  the maintainer looking verified. Replaced with structured
  `{runner_class, issue}` entries — no substring matching. Also added:
  runner-class names validated against `pull_github_data`, type checks on
  `drafted_at`/`baseline_vendor`, and evidence required for `null`
  mappings. Test fixtures gained multiple runner classes, since a
  single-class fixture is what hid the prefix bug.
- Added `is_known_runner_class` to `pull_github_data.py`, matching every
  name `runner_class_name` can return. A mistyped class in a draft is now
  caught while it's still in front of a person, rather than surfacing much
  later as an unmapped-class failure during a real audit.
- **Vendor list expanded to 11.** Added gitlab-ci, starsling, blacksmith,
  warpbuild, namespace, depot, runs-on, ubicloud, tenki. Excluded:
  Buildkite (seat-based, out of v0), BuildJet (shutting down 2026-03-31),
  and Cirrus CI (`cirrus-ci.org` no longer resolves in DNS).
- Ran the skill for real against circleci, gitlab-ci and starsling. Three
  drafts in `references/vendor-drafts/`, tracked in git deliberately — a
  rejected draft is evidence of what was proposed and why it wasn't taken.
  - **gitlab-ci**: 4 priced, 1 verified-unavailable. Rates are
    `cost_factor x $0.01`, both inputs sourced. `windows-arm64` is `null` —
    GitLab's cost-factor table enumerates every hosted runner it offers and
    has no Windows Arm64 at any size. Windows and macOS are Beta, so both
    are medium confidence. Sized Linux classes deliberately unmapped: the
    factors exist but the page gives no vCPU counts, so there is no sourced
    basis for matching them to GitHub's `-4-core` labels.
  - **starsling**: 6 priced, 4 verified-unavailable. Linux/Ubuntu only, so
    macOS and both Windows classes are `null` at high confidence.
    `linux-x64-default` is high confidence because the table's GitHub
    column reads $0.006/min, exactly matching ci-cost's existing
    github-actions rate — independent corroboration of the row alignment.
    `linux-arm64: null` is inferred rather than stated, and flagged as such.
  - **circleci**: 1 priced, low confidence, and **blocked**. Its pricing
    page carries no credits-per-minute table at all — only per-plan
    availability — so the single rate comes from an FAQ example naming
    "Linux Medium", which is not a resource-class name the page uses
    elsewhere. Separately, CircleCI charges 25,000 credits/month per active
    user beyond 5, drawing on the same credit pool as compute. That makes
    it a usage/seat hybrid, which the `credit_based` archetype cannot model
    and which sits against the decision to keep per-seat vendors out of v0.
    Needs a scope decision before it can go in the catalog.
- Two scrape limitations worth recording, both hit by Firecrawl *and* by an
  independent fetch: Starsling's rate table ends in a "Show 4 larger
  runners" control that neither tool can click, and no page states whether
  Starsling offers Arm. Resolving either needs a browser that can interact
  with the page.
- `pricing_vendors.json` allows one URL per vendor, but GitLab's pricing
  genuinely spans two pages — cost factors in the docs, dollars on the
  marketing site. Worked around by scraping the second URL separately; a
  temporary `gitlab-ci-compute-price` pseudo-vendor was used and then
  removed, since leaving it would let the skill mint a bogus catalog vendor
  by that name. If multi-page pricing is common, the schema should take a
  list of URLs per vendor.
=======
- Added `scripts/replay_cross_vendor_cost.py`: one pure function per
  archetype over `(usage_profile, vendor_entry)`, no network access and no
  LLM, so a pinned catalog version plus a usage profile always produce the
  same numbers. `replay_per_minute_by_runner_class` handles the
  dollars-per-minute models; `replay_credit_based` multiplies minutes by
  credits/minute by $/credit and keeps the credit subtotal in the result,
  since credits are how the vendor's own invoice reads.
  `replay_usage_for_all_vendors` prices every catalog vendor from the one
  measured profile and sorts cheapest first, so the comparison varies only
  by pricing model and never by workload.
- `VendorCostResult` carries `excluded_line_items` alongside the total
  rather than as a footnote, plus an `is_like_for_like` flag. A vendor that
  cannot run part of the workload otherwise sorts to the top on a partial
  total and reads as the cheap option — the flag is what stops a caller
  presenting a partial total as a comparison.
- `split_usage_by_vendor_availability` partitions measured usage three
  ways: priced, verified-unavailable (excluded and disclosed), and unmapped
  (raises `UnmappedRunnerClassError`). The last two are deliberately not
  the same case.
- Noted while writing the tests: sized runner class names are generated
  from core count by `runner_class_name`, so `linux-x64-64-core` and the
  like can never be enumerated in a catalog ahead of time. An equivalence
  map is therefore always partial by design, and the fail-loudly path is
  the mechanism that tells the maintainer which entry to add. Covered by
  `test_unmapped_class_raises_when_vendor_has_no_equivalence_map`.
- Reconciled `design.md` with the shipped decisions: Buildkite marked
  deferred in the archetype table, v0 coverage now lists Starsling instead,
  the pricing-catalog schema question closed out, and a paragraph added
  distinguishing LLM-at-catalog-authoring-time from the LLM-free
  cost-computation path. Added the Starsling self-interest disclosure as an
  open question.
- Suite: 234 passed, 1 skipped.
>>>>>>> cross-vendor-replay-engine

## 2026-08-03 (catalog PRs)

- **Reversed the "no PRs" and hand-transcription decisions.** Catalog
  updates now go through a pull request the `add-vendor` skill opens
  itself, reviewed and merged on GitHub. This supersedes two earlier
  decisions: the 2026-08-02 entry above dropping PRs entirely (to avoid
  conflicting with "never merge branches"), and the 2026-08-03 decision
  that the maintainer transcribes `proposed_entry` into
  `references/pricing-catalog.json` by hand. `CLAUDE.md` now carries a
  narrow exception to the never-merge rule covering catalog PRs only;
  feature branches are still never merged.
- **What this changes about the guarantee.** The claim was previously "an
  LLM never writes `pricing-catalog.json`", enforced by making the
  maintainer retype each number — which forces engagement with every value.
  The check now happens at PR review instead. That is genuinely weaker: a
  diff can be approved at a glance in a way retyping cannot. The
  compensation is that `open_vendor_pr.py` puts the evidence in the PR body
  rather than only the numbers — the quoted source line behind each rate,
  the reasoning for each class mapping, every `needs_verification` item as a
  blocking note, and a checklist naming the non-high-confidence classes
  explicitly. A reviewer approving a diff of bare figures could check
  nothing; the point of the body is that approving it means approving the
  evidence.
- Added `scripts/open_vendor_pr.py` and `tests/open_vendor_pr/` (23 tests).
  It re-validates the draft, merges `proposed_entry` into the catalog,
  re-validates the merged result with the real catalog validator (a draft
  can be individually valid and still produce an invalid catalog), then
  branches, commits, pushes and opens the PR via `gh`.
  - Refuses to overwrite a vendor already in the catalog unless `--replace`
    is passed, so a re-run cannot silently replace verified rates.
  - Never bumps `catalog_version` — what a version bump signifies is the
    maintainer's call, and doing it automatically would misrepresent the
    change.
  - `--dry-run` prints the exact PR body and writes nothing, so the skill
    can check the body is reviewable before anything is pushed.
  - PR rows are ordered least-confident first, since the reviewer's
    attention should land on the weakest claim rather than the first
    alphabetically.
- Rates are read and rewritten as JSON, so hand formatting in
  `pricing-catalog.json` is normalized to two-space indent. Existing vendor
  entries are otherwise untouched.

## 2026-08-03 (comparison report, and ci-cost becomes a skill)

- **Reversed the agent-skill non-goal.** `design.md` listed skill packaging
  under Non-goals and `CLAUDE.md` said not to add it unless asked. Nathan
  asked. `ci-cost` is now a skill (`.claude/skills/ci-cost/SKILL.md`) that
  *wraps* the scripts; the scripts stay runnable and testable without an LLM,
  so nothing already built was discarded and the cost math is still
  verifiable in isolation.
- The reasoning, worth recording because it decided the report's whole
  shape: how a comparison should be explained depends on the repo. A vendor
  with no macOS runners is the headline for a repo that builds an iOS app and
  irrelevant noise for one that doesn't. Any fixed template gets one of those
  two wrong. Interpreting computed facts for a specific repo is a judgment;
  producing the facts is not. So the deterministic layer emits facts and
  takes no position on ranking.
- This dissolved three open design questions that would otherwise have been
  hardcoded: how to rank a vendor that can't run the full workload, what the
  report leads with, and how much the report editorializes. All three move to
  the skill, per repo.
- Added `scripts/build_comparison.py` and `tests/build_comparison/`
  (28 tests). Prices a usage profile against every catalog vendor and emits
  JSON — no prose, no ranking policy, no recommendation field.
  - The current vendor is priced through the *same* replay path as everyone
    else, so its number cannot drift from the ones it is compared against.
  - `is_like_for_like` marks a vendor that cannot run part of the workload.
    Vendors are ordered cheapest-first for stable output, which is
    deliberately **not** a ranking: a partial vendor has a smaller total and
    sorts high. An `ordering_note` in the output says so, because any
    consumer ranking on `total_monthly_cost` alone will mislead.
  - `excluded_cost_on_current_vendor` prices the classes a vendor can't run
    at the current vendor's rates. "Excludes 320 macOS minutes" is only
    legible once it reads "$19.84/month". Returns null rather than a
    misleading 0 when the current vendor has no rate for those classes either.
  - **Resolved the unmapped-class question**: a vendor missing a rate for a
    class the repo uses is recorded in `could_not_price` with the missing
    class names, instead of aborting the whole comparison. Never silent, but
    one half-finished catalog entry no longer blocks every other vendor. The
    exception is the current vendor — without it there is no baseline, so
    that still raises.
- `SKILL.md` carries the prohibitions explicitly, since an LLM writing a cost
  report drifts toward advice and toward "correcting" figures: never produce,
  adjust, round or re-derive a number; never fill in a missing rate; never
  recommend migrating. Formatting `58.4032` as `$58.40` is allowed; deciding
  a number looks wrong and changing it is not.
- Narrowed `design.md`'s determinism claim. It said the computed comparison
  is 100% reproducible, which stays true of `build_comparison.py`'s output
  but is not true of an LLM-written report. The numbers are reproducible; the
  prose isn't, and the doc now says so rather than quietly overclaiming.
- Opus review pass on `build_comparison.py` found and fixed four defects:
  - **Malformed usage profiles reached a raw traceback.** The script read
    `per_class_minutes_monthly`, `owner` and `repo` with no validation, while
    `compute_current_vendor_cost.validate_usage_profile` already existed and
    was simply not called. Minutes given as `"500"` raised a `TypeError` from
    inside the replay layer — and against an integer rate would not have
    raised at all, since `"500" * 2` silently produces a string. Negative and
    NaN minutes were priced straight into the totals. Now validated up front,
    with `KeyError` removed from `main()`'s except tuple where it was masking
    real bugs.
  - **A zero-minute excluded class made `excluded_cost_on_current_vendor`
    wrongly `null`**, which per its own contract means "the current vendor
    has no rate either" — when in fact it does and the answer is `0.0`.
    Reachable in practice, since `pull_github_data.py` rounds monthly minutes
    to two decimals and a barely-used class can land on `0.0`. Fixed by
    reading the `rate_per_minute` the replay layer already emits (dollars per
    minute for every archetype, credit-based included) instead of
    re-deriving it as cost/minutes.
  - **The output aliased the caller's usage profile**, so mutating the
    returned document mutated the input.
  - **`SKILL.md` promised a figure the script may not provide.** It said
    `excluded_cost_on_current_vendor` "gives you that figure" without noting
    the field is absent when nothing is excluded and `null` when the current
    vendor lacks the rate — next to "never fill in a missing rate", exactly
    the ambiguity that yields a fabricated dollar amount. It also told the
    agent to name missing runner classes for every `could_not_price` entry,
    but the `unsupported_pricing_model` branch always emits an empty list.
    Both now documented per `reason`.
- Judged acceptable and left alone: sort determinism (ties break on vendor
  name), float accumulation, and `is_like_for_like` flagging a vendor over a
  zero-minute excluded class — that last one is a false alarm rather than a
  false "cheaper", so it errs on the safe side of the central invariant.
- 12 regression tests added, including the first `credit_based` fixture in
  this suite, pinning that a credit-priced current vendor yields dollars
  rather than credits. Suite: 397 passed, 1 skipped.
