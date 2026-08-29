# 07 — Verification and README

## Goal

Prove the port is a port, and write the four sections a reviewer will actually read.

## Cross-validation against the Python CLI

This is the step that makes the whole project defensible. Do it at the end of task 01 and again
after task 03.

1. Run the Python CLI against a repo: `pull_github_data.py` → `usage-profile.json`, then
   `build_comparison.py` → `comparison.json`.
2. Feed the **same** `usage-profile.json` into `buildComparison` from `@ci-cost/pricing`.
3. Compare every vendor's `total_monthly_cost`, `usage_monthly_cost`, `is_like_for_like`,
   `has_unmodeled_fees`, and every line item's `monthly_cost`.
4. Any difference beyond float representation is a bug in the TS. Fix the TS, not the fixture.

Keep this as a script in `scripts/crossvalidate.ts` and mention it in the README. A reviewer who
sees it knows the numbers are checked rather than asserted.

Then verify the sampler separately: run `pull_github_data.py` and `sampleCiUsageFromGitHub`
against the same repo and window within a few minutes of each other, and compare
`per_class_minutes_sampled`. Small drift is expected — new runs land between the two calls —
but the class breakdown must match.

## Acceptance checklist

- [ ] ~25 pricing tests green
- [ ] `npm run typecheck` clean across workspaces
- [ ] Cross-validation script reports zero mismatches on at least three repos, including one
      public, one private, and one using macOS or a sized runner
- [ ] Every error code in task 03 reachable by hand
- [ ] Keyboard-only pass through the full flow
- [ ] Clean at 360px
- [ ] Public HTTPS URL serving a real estimate

## README

Four sections, in this order, because this is what the referral conversation will be about.

**1. What it does.** One paragraph. One screenshot showing a result with a low-confidence bar,
because that screenshot is the argument.

**2. Why the caveats are in the UI.** No model in the cost path. The measured / extrapolated
split and why the factor is rendered rather than footnoted. `isLikeForLike`.
`hasUnmodeledFees`. Why ordering is not ranking. This is the section that distinguishes the
project from a pricing calculator, and it is the one worth writing carefully.

**3. How the port is verified.** Same catalog snapshot, same runner-class vocabulary, the test
list, the cross-validation script. Link the Python repo as the reference implementation.

**4. Deployment.** Dockerfile, manifests, the GKE steps, and the honest note that replicas do not
share the profile cache.

Do **not** describe this as a rewrite of ci-cost. It is a second interface over the same pricing
mechanics, with the CLI as the reference implementation. That framing is both accurate and
stronger.

## Follow-ups to list, not build

Listing these signals you know what was cut and why, which reads better than an unexplained gap:

- per-user rate limiting on `/graphql`
- a shared cache tier so replicas do not each sample
- streaming progress during a long sample
- a `runner-label-aliases` input for repos with custom labels
