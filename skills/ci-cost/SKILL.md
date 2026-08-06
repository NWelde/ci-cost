---
name: ci-cost
description: >-
  Measures what a repository's CI actually costs today and what the same
  workload would cost on other vendors — sampling real GitHub Actions run
  history for per-runner-class minutes, pricing it against a versioned
  snapshotted rate catalog, and replaying the same usage through each other
  vendor's pricing mechanics (per-minute, credit-based, self-hosted
  estimate). Use when: (1) asked what a repo's CI costs, (2) asked whether
  another CI vendor would be cheaper, (3) auditing or budgeting CI spend,
  (4) re-costing after CI usage or vendor pricing changed.
  Do not trigger for: making CI faster or diagnosing CI speed (use
  `ci-speedup`); CI best-practice or posture audits (use `ci-score`);
  enterprise or negotiated pricing; org-wide multi-repo aggregation; or
  estimating the effort of actually migrating a CI provider.
---

# ci-cost — Cross-Vendor CI Cost Audit for GitHub Actions

Measures one repository's real CI spend and replays that same measured usage
through other vendors' pricing mechanics, producing a report that leads with
current monthly cost and the cheapest alternative **that can actually run the
workload**.

**The scripts compute every number; you explain what they mean for this repo.**
Those are different jobs and the boundary is not negotiable. Cost math is
deterministic — a pinned catalog version plus a usage profile always produce
the same figures — and it stays that way because nothing in the computation
path is an LLM. What needs judgment is relevance: a repo with no macOS jobs
does not need to hear that a vendor lacks macOS runners, and a repo where macOS
is 40% of spend needs that stated first. A fixed report template gets one of
those two cases wrong every time. That contextual read is the entire reason
this is a skill and not a script with a print statement.

## The one invariant that matters

**A vendor whose total does not cover the whole cost must never be presentable
as a cheaper alternative.** Such a total is smaller than the vendor really is,
so it sorts to the top and reads as the bargain. Two different flags mark the
two ways this happens, and both must be read before calling anything cheapest:

- **`is_like_for_like: false`** — the vendor cannot run part of the workload,
  so its total prices only the classes it can run. Starsling has no macOS
  runners, so for an iOS repo it scores $20.00/mo against GitHub's $49.84 —
  while being unable to build the app at all.
- **`has_unmodeled_fees: true`** (equivalently `base_monthly_cost: null`) — the
  vendor charges a fixed fee the catalog cannot state as one number, so its
  total is the usage leg alone. RunsOn is the live case: its per-minute rates
  are an AWS pass-through with no markup, which makes it the cheapest row in
  most tables, while a separate tiered annual license fee in euros sits outside
  the figure entirely.
- **`has_uncertain_rates: true`** — whoever authored this vendor's catalog
  entry was not confident about one of its claims, and said so. The specific
  claims are in `needs_verification`, each with a `runner_class` (or `null` for
  a vendor-wide concern) and a stated `issue`. This flag cuts both ways: a beta
  rate may rise, and an uncertain `null` equivalent may be *excluding* minutes
  the vendor can actually run, understating its coverage rather than its price.

A vendor carrying either flag can still be reported — it may well be the right
answer — but only with the gap stated in the same breath, never as a bare
"cheapest" or a bare dollar difference.

## Phases

**Paths.** `$SKILL_DIR` below is the directory holding this `SKILL.md` — the
scripts and the pricing catalog ship beside it. Resolve it once and reuse it;
the audit runs with the *user's* repository as the working directory, so a
path relative to cwd points into their project, not into the skill.

1. **Sample the repo's real CI usage.**
   ```bash
   python3 "$SKILL_DIR/scripts/pull_github_data.py" <owner>/<repo> --output usage-profile.json
   ```
   Needs `GITHUB_TOKEN` or `GH_TOKEN`. If it fails with
   `UnrecognizedRunnerLabelError`, do not guess which class the label belongs
   to yourself — but you can ask the user, since a human confirming ground
   truth is not the same thing as the model guessing:

   - First ask which kind of label this is — don't assume it's a naming quirk
     on top of GitHub-hosted infra. There are two different questions, and
     asking the wrong one is itself a source of confusion:
     1. **Is this a custom name for a GitHub-hosted runner?** (e.g. a repo's
        `ubuntu-latest-16-core-oss` actually being GitHub's stock 16-core
        Linux runner.) If so, ask which known GitHub-hosted class it maps to,
        offering **only** the classes `is_known_runner_class` accepts (e.g.
        `linux-x64-16-core`, `windows-arm64`, `macos-4-core`) — never offer
        `self-hosted` as an option to resolve into. Write `{label:
        runner_class}` into `.ci-cost/runner-label-aliases.json`.
     2. **Is this label a runner already provided by a vendor in the pricing
        catalog** (list the vendors under `vendors` in
        `$SKILL_DIR/references/pricing-catalog.json`) **rather than GitHub's
        own infrastructure under a different name?** If the user confirms
        which catalog vendor, write `{label: "vendor:<vendor-id>"}` — e.g.
        `{"blacksmith-2vcpu-ubuntu": "vendor:blacksmith"}` — using the exact
        vendor id as it appears in the catalog. This is not an alias to a
        GitHub-hosted price; it tells `ci-cost` the usage already belongs to
        that vendor, so it gets excluded and disclosed rather than priced
        against the vendor being audited (see Phase 4).
   - Either way, write into `.ci-cost/runner-label-aliases.json` (create it
     if absent, merge into it if present — never overwrite other entries),
     then re-run `pull_github_data.py`. The script reads this file
     automatically via its `--label-aliases` default and resolves the label
     without raising. It persists, so the same repo's next audit doesn't ask
     again.
   - If the user says it's genuinely self-hosted with no known vendor,
     doesn't know, or the label doesn't correspond to any GitHub-hosted SKU
     or catalog vendor, stop as before: say the label needs adding to the
     catalog, and don't write an alias for it.

   The path is relative to the working directory, so this lands in a
   `.ci-cost/` directory inside **the repo being audited** — it records what
   that repo calls its runners, so it belongs there rather than in the
   installed skill. Nothing gitignores it for them, so say plainly that you
   created it and that they may want to commit it (their next audit reuses
   it) or add `.ci-cost/` to their `.gitignore`. Do not edit their
   `.gitignore` yourself.

   **Always ask the user how much run history to sample before running this
   command — every time, not just when it's ambiguous.** Suggest 30 days as
   the default so they can just confirm it, but accept any way they answer:
   a day count ("300"), a relative range ("the last 2 weeks," "3 months"),
   or an absolute start point ("since March 1"). Convert whatever they say
   into an integer and pass it as `--window-days N` — the script's own
   default only applies if you skip asking, which you should not do.

   **You do not need to ask about `--max-runs` up front.** `--max-runs` is the
   cap on how many workflow runs get sampled — each additional run beyond the
   cap is one more GitHub API call, so the cap exists to bound wall-clock time
   and stay well under GitHub's secondary rate limits, not to limit accuracy
   on purpose. Left unset, `pull_github_data.py` auto-sizes it: it samples the
   repo's own recent run frequency and projects that rate across the
   requested window (with headroom), clamped to a sane range, so a quiet repo
   and a very active one don't get the same fixed number. Just run the
   command with `--window-days` and let it pick the cap — only pass
   `--max-runs N` yourself if the user has explicitly stated a number.

   **After running it, always tell the user what cap was used and why** —
   don't let this happen silently. Read `max_runs_used` and
   `max_runs_auto` from the output:
   - If `max_runs_auto` is true, say something like: "Sampled up to
     `max_runs_used` runs (auto-sized from this repo's recent activity of
     about `estimated_runs_per_day` runs/day over the `window_days`-day
     window you asked for)." Briefly explain what the cap is if it's the
     first time this repo has been audited in the conversation: it bounds how
     many runs get fetched, to keep the pull fast and avoid GitHub's
     secondary rate limits.
   - If `window_possibly_truncated` is true, the cap was actually hit — there
     may be more runs in the requested window than got sampled, so the
     monthly extrapolation could undercount a repo that's busier than its
     own recent-activity estimate suggested. Say so plainly. If `max_runs_auto`
     is also true (the auto-estimate itself wasn't enough), mention this is a
     known limitation of how much GitHub Actions history can be pulled
     quickly, and that a future version of `ci-cost` aims to sample more
     efficiently here — for now, the reported numbers still reflect exactly
     what was sampled, just say the sample may not reach the full window.
   - If the user wants a larger or smaller cap than the auto-estimate, that's
     a normal override — pass their number as `--max-runs N` and skip the
     auto-sizing explanation.

   Two more things worth surfacing regardless of window/cap:
   - `usage.low_confidence` in the output means the *earliest sampled run* was
     under a day old, not that the window/count was too small in general — a
     wide window on a quiet repo can still come back `low_confidence: true`.
   - A narrower window trades accuracy for speed: fewer days of a bursty repo
     can extrapolate to a very different monthly figure than a wider one. If
     you narrow the window, say so in the report, not just in this command.

2. **Build the comparison.**
   ```bash
   python3 "$SKILL_DIR/scripts/build_comparison.py" usage-profile.json --output comparison.json
   ```
   Prices the profile against every vendor in the skill's bundled
   `references/pricing-catalog.json`
   and emits facts as JSON.

3. **Read the comparison before writing anything.**

   | Field | What it means |
   |---|---|
   | `current_vendor_monthly_cost` | measured spend today |
   | `vendors[].total_monthly_cost` | modeled monthly cost — usage plus fixed fee |
   | `vendors[].usage_monthly_cost` | the measured minutes alone |
   | `vendors[].base_monthly_cost` | fixed monthly fee; `0` = verified none, **`null` = one exists and can't be priced** |
   | `vendors[].base_cost_note` | what that unpriceable fee is — present only when `base_monthly_cost` is `null` |
   | `vendors[].has_unmodeled_fees` | **true = the total is a floor, not a figure** |
   | `vendors[].has_uncertain_rates` | **true = a claim in this entry is flagged unverified** |
   | `vendors[].needs_verification` | those claims: `runner_class` (or `null`) plus `issue` |
   | `vendors[].notes` | per-runner-class caveats from the catalog (beta tiers, nearest-size matches) |
   | `vendors[].included_minutes_note` | a plan allowance that exists but was **not** subtracted |
   | `usage.repo_visibility` | `"public"` or `"private"` |
   | `vendors[].line_items[].free_on_public_repo` | this class costs $0 because the repo is public |
   | `vendors[].is_like_for_like` | **false = cannot run part of the workload** |
   | `vendors[].excluded_line_items` | the classes it can't run, with minutes |
   | `vendors[].excluded_cost_on_current_vendor` | what those minutes cost today — **absent when nothing is excluded, `null` when the current vendor has no rate for them either** |
   | `could_not_price` | vendors that could not be priced, each with a `reason` |
   | `vendor_attributed_usage` | classes a human confirmed already run on a *different*, known vendor — excluded from every vendor's total, not just one |
   | `usage.low_confidence` | the sample was too short to extrapolate reliably |
   | `usage.no_measured_usage` | **true = nothing was measured at all** — see below |
   | `usage.measured_minutes` | minutes actually observed — the only figure here that is a fact |
   | `usage.extrapolation_factor` | what those minutes were multiplied by to reach a month |
   | `usage.short_sample` | **true = sample under 7 days**; say so in the lead line |

   `vendors` is sorted by total, and **that ordering is not a ranking** — the
   payload's own `ordering_note` says so.

   Three things about the totals, each of which changes what you can say:

   - **`total_monthly_cost` already includes `base_monthly_cost`.** Don't add
     the fee again, and don't present `usage_monthly_cost` as the vendor's
     cost. Showing the split is useful ("$179.46 of minutes plus a $20.00/mo
     plan fee"); presenting either half as the total is wrong.
   - **A `null` base fee is not a zero.** The vendor's total covers usage only.
     Say what `base_cost_note` says and call the total a floor. Never estimate
     the fee, convert a currency, or pick a number out of the tier range.
   - **`included_minutes_note` is disclosed, not deducted.** A plan allowance
     belongs to the account and is shared across every repo under it, which a
     one-repo audit cannot see. Report the allowance exists and that the total
     does not net it out. Never subtract it yourself.

4. **Write the report** to `ci-cost-report.md`.

   **Every figure carries its basis.** Nothing in this payload except
   `usage.measured_minutes` was observed. Monthly minutes are that number
   times `usage.extrapolation_factor`; every dollar is those minutes times a
   catalog rate. A report that prints the dollars without the multiplier is
   presenting an assumption as a measurement. Three tiers, and each figure is
   labelled with which one it is:

   | Tier | Field | What it is |
   |---|---|---|
   | measured | `usage.measured_minutes` over `usage.sampled_days` | observed |
   | extrapolated | `usage.per_class_minutes_monthly` | measured × `extrapolation_factor` |
   | modeled | every `total_monthly_cost` | extrapolated × catalog rate |

   State the basis at first use of a monthly figure, in the figure's own
   sentence. Not a footnote, not a closing caveat:

   > **$648.43/mo modeled** — 4,712.9 min measured over 1.31 days,
   > ×22.9 → 108,071 min/mo, at $0.006/min.

   **If `usage.short_sample` is true, the headline says so** — the sample is
   under a week, so one release, outage or quiet weekend moves the monthly
   figure materially. Say it in the lead line, not below the table.

   **Structure: table first, prose only where a table cannot carry it.** Lead
   line, then the comparison table, then flagged vendors, then provenance. No
   framing, no editorialising, no restating a number in words after showing it
   in a table. If a sentence does not carry a figure, a basis, or a caveat
   that changes a decision, cut it.

   Lead with measured current spend and the cheapest alternative *that can run
   the whole workload and whose full cost is known*, with the difference in
   dollars per month. If nothing is cheaper, say so plainly — a report that
   finds no saving is a result, not a failure.

   **If `usage.no_measured_usage` is true, stop and say that instead.** There
   is no audit to write: the sample found no billable runner minutes, so every
   figure in the payload is what the rate tables produce for zero usage. Do not
   present the vendor table as a comparison — a reader seeing rows of `$0.00`
   (and one vendor's fixed monthly fee as the only non-zero number, since that
   is charged regardless of usage) will read it as a working audit of a very
   cheap repo. Give `usage.sampled_run_count`, and name the two causes: the
   repo may not use GitHub Actions, or the window may be too narrow to contain
   any of its runs. Offer to re-run wider. Distinct from `low_confidence`,
   which means there *was* usage but too little history.

   **If `usage.repo_visibility` is `"public"`, say so in the lead line.**
   GitHub does not charge for standard hosted runners on public repositories,
   so measured spend will be $0 or near it, and a reader who misses that
   sentence will think the audit broke. Sized runners are still billed, so a
   public repo with a non-zero total is normal and the sized classes are why.
   Cross-vendor totals are *not* zeroed — a third-party host bills an
   open-source project like anyone else, which is what makes the comparison
   meaningful.

   Then the comparison table: vendor, modeled monthly cost, pricing-model
   basis, plan tier assumed, catalog snapshot date. Where `base_monthly_cost`
   is non-zero, show the split — a plan fee is seen, not inferred.

   Vendors with `has_uncertain_rates: true` keep their figures; the
   uncertainty is about a claim, not the arithmetic. **Report only the issues
   that bear on this repo.** Each `needs_verification` item names a
   `runner_class`; one naming a class absent from
   `usage.per_class_minutes_monthly` affected no number here, and repeating it
   is the same noise as telling a Linux-only repo that a vendor lacks macOS
   runners. Surface an item when its class appears in the measured usage or is
   `null`. When one applies, put it beside the figure it affects — and if the
   uncertain claim is a `null` equivalent, say the vendor may run *more* than
   its exclusions suggest, so the total may understate it. That is the
   opposite direction from every other caveat here.

   Vendors with `has_unmodeled_fees: true` stay in the table, with the fee
   named every time the total is quoted. Quote `base_cost_note` and call the
   total a floor. Such a vendor is never the bare answer to "what's cheapest":
   if it sorts top, say it is cheapest *on minutes* and its fixed fee is
   unpriced.

   Vendors that can't run the full workload go in their own section, never in
   the ranking. State what each can't run and what those minutes cost today.
   If `excluded_cost_on_current_vendor` is `null`, report the excluded minutes
   and say the cost is unavailable — do not estimate it. The honest framing is
   "this vendor cannot run X, so its total covers only part of your workload,"
   never "this vendor is cheaper but."

   Vendors in `could_not_price` get named with the reason quoted from the
   JSON. `unmapped_runner_class` lists them in `missing_runner_classes` — name
   those and say they need adding to the catalog. `unsupported_pricing_model`
   carries an empty list; say the pricing model can't be modeled yet and use
   `detail`.

   If `vendor_attributed_usage` is non-empty, name each runner class, its
   minutes, and the vendor it's attributed to, in its own section — distinct
   from `could_not_price` and from any vendor's `excluded_line_items`. Say
   plainly that this usage was excluded from every vendor's total including
   the current vendor's, because it already runs elsewhere, and that `ci-cost`
   doesn't yet price it against that vendor directly.


5. **State the provenance.** Every report ends with `catalog_version`, the
   snapshot dates, and the catalog's disclaimer: these are snapshotted rates,
   verify against the vendor's current pricing page before acting. If
   `usage.low_confidence` is true, say at the top that the sample was too short
   to extrapolate reliably.

6. **Tell the user the report was written, and where.** The report is a file,
   not conversation output — say plainly that it went to `ci-cost-report.md`
   and name the path. Without this the audit finishes silently and the user has
   no reason to know a file exists, let alone to go open it. If
   `usage.low_confidence` is true, or any vendor came back
   `is_like_for_like: false` or unpriced, say so here too: those are the cases
   where reading the file actually matters, and they are exactly the cases a
   user who skips it will get wrong. Same for a non-empty `vendor_attributed_usage`.

## What this skill must NEVER do

The scannable rule list; each is detailed in the phase named in parentheses.

- **Produce, adjust, round, re-derive or sanity-check a figure.** Formatting
  `58.4032` as `$58.40` is presentation and is fine. Deciding a number looks
  wrong and changing it is not — if a figure looks impossible, say so and stop
  (phases 3–4).
- **Fill in a missing rate or a missing fee.** Vendors in `could_not_price`
  stay unpriced, a `null` excluded cost stays unavailable, and a `null`
  `base_monthly_cost` stays unpriced — do not convert the currency, pick a
  point in the tier range, or otherwise turn `base_cost_note` into a number.
  Your training data's idea of a vendor's pricing is exactly the
  confident-wrong-number this tool exists to avoid (phases 3–4).
- **Subtract an included-minutes allowance.** `included_minutes_note` is
  disclosed, never netted out: the allowance is account-wide and this audit
  sees one repo (phase 3).
- **Quote a figure affected by an unverified claim without saying so.** When a
  `needs_verification` item names a runner class this repo actually uses, its
  issue goes next to the number, not in a footnote — and if that claim is a
  `null` equivalent, say the vendor's coverage may be wider than its exclusions
  suggest. Equally: **do not recite issues about classes this repo never
  runs** (phase 4).
- **Call a vendor cheapest without checking both `is_like_for_like` and
  `has_unmodeled_fees`** — or mix such a total into the ranked table, or
  compare it head-to-head with a complete one ("The one invariant that
  matters").
- **State a monthly figure without its basis.** Every dollar is
  `measured_minutes` × `extrapolation_factor` × a catalog rate. The multiplier
  belongs in the same sentence as the figure the first time it appears, not in
  a closing caveat (phase 4).
- **Pad the report.** No framing sentences, no restating in prose a number
  already shown in a table, no editorialising about what the result means for
  the reader's judgement. If a sentence carries no figure, basis, or caveat
  that changes a decision, it does not belong (phase 4).
- **Report a public repo's $0 without saying it is a public repo.** A table of
  zeroes with no explanation reads as a broken audit rather than a free one
  (phase 4).
- **Present a comparison when `no_measured_usage` is true.** Nothing was
  measured, so there is nothing to compare; report the empty sample and why
  it happens instead (phase 4).
- **Prescribe.** Report the cost difference; never tell anyone to migrate and
  never frame a vendor as a recommendation. Whether an $8/month saving justifies
  changing CI provider depends on things you cannot see (phase 4).
- **Present the report as deterministic.** The computed table is reproducible
  from a pinned catalog and a usage profile; your prose is not. The numbers are
  deterministic, the report isn't (phase 5).
- **Drop a vendor silently.** Anything unpriceable is named with its reason
  (phase 4).
- **Omit the provenance.** No report ships without the catalog version, snapshot
  dates and the verify-before-acting disclaimer (phase 5).
- **Edit the bundled `references/pricing-catalog.json`.** Rates change through the
  `add-vendor` skill and a reviewed pull request, never from an audit run.
- **Write a runner-label alias without the user explicitly confirming it, or
  offer `self-hosted` as a resolvable option.** An unconfirmed guess written
  to `.ci-cost/runner-label-aliases.json` misprices every future audit of
  that repo silently, since the script trusts the file (phase 1).
- **Write a `vendor:<id>` alias for an id not present in the pricing
  catalog's `vendors`, or guess which kind of question (GitHub-hosted naming
  vs. already-on-a-known-vendor) applies without asking.** The whole point is
  that these are two different claims; picking one for the user is the same
  kind of guess this tool exists to avoid (phase 1).
