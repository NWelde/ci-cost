# Example report — the React repository

This is a real `ci-cost` run against a public repository, kept here so you can
see the shape of the output before installing anything. It is a snapshot: the
numbers reflect catalog version `0.3.0` and that repo's run history on the date
below, and they will not match what you get today.

Two things worth watching for. The report leads with the limits of its own
measurement rather than burying them. And it reports `facebook/react`'s actual
GitHub Actions spend as **$0.00** — because it is a public repository — while
still pricing the cross-vendor column, which is what makes the comparison
useful rather than vacuous.

---

# CI Cost Audit — `facebook/react`

Generated 2026-08-06 · catalog version `0.3.0`

> **Sampling caveat — read this first.** A 2-day window was requested, but the
> run cap (200, auto-sized from this repo's recent activity) was reached after
> **1.31 days** of history. This repo is busy enough that 2 days of runs do not
> fit in 200 runs — the profile records `window_possibly_truncated: true`. The
> monthly figures below are therefore extrapolated from about a day and a third
> of activity. `low_confidence` came back `false` (the earliest sampled run was
> more than a day old), but a bursty period — a release, a large refactor, a CI
> outage — would move these numbers. Re-run with a higher `--max-runs` for a
> genuinely 2-day picture.

## What this repository pays today

**$0.00/month.**

`facebook/react` is a **public repository**, and GitHub does not charge for
standard hosted runners on public repositories. Every minute measured here fell
into `linux-x64-default`, a standard runner class, so the entire bill is zero.
This is not an error or an empty sample — 3,952 jobs were measured. It is what
the repository actually pays.

Larger (sized) runners *are* billed on public repositories at their usual rate.
React's sampled usage contains none, so nothing is chargeable.

## What was measured

| | |
|---|---|
| Window requested | 2 days |
| History actually sampled | 1.31 days (`window_possibly_truncated: true`) |
| Workflow runs | 200 (cap auto-sized from ~50 runs/day estimate) |
| Jobs | 3,952 |
| Runner classes seen | `linux-x64-default` only |
| Measured minutes | 4,712.90 |
| Extrapolated monthly minutes | 108,071.27 |

## What the same usage would cost elsewhere

Because the current bill is $0.00, **nothing below is a saving** — every vendor
listed would cost more than staying where this repository already is. The table
is useful as a picture of relative pricing, not as a migration case.

| Vendor | Modeled monthly cost | Pricing-model basis | Plan tier assumed | Catalog snapshot |
|---|---:|---|---|---|
| **GitHub Actions** *(current)* | **$0.00** | per-minute by runner class | Team (pay-as-you-go, non-negotiated) | 2026-08-02 |
| runs-on ⚠ | $108.07 | self-hosted compute estimate | Commercial Starter (annual license, cheapest tier; AWS compute billed by AWS at spot rates) | 2026-08-04 |
| ubicloud | $172.91 | per-minute by runner class | Premium Runners (pay-as-you-go, non-negotiated) | 2026-08-04 |
| blacksmith | $432.29 | per-minute by runner class | Pay-as-you-go (non-negotiated) | 2026-08-04 |
| starsling | $432.29 | per-minute by runner class | Usage-based (pay-as-you-go, non-negotiated) | 2026-08-03 |
| warpbuild | $432.29 | per-minute by runner class | Cloud Runners (pay-as-you-go, non-negotiated) | 2026-08-04 |
| depot | $452.29 | per-minute by runner class | Developer ($20/mo base, pay-as-you-go overage) | 2026-08-04 |
| gitlab-ci | $1,080.71 | per-minute by runner class | GitLab.com SaaS hosted runners, compute-minutes add-on | 2026-08-03 |

Every vendor came back `is_like_for_like: true`: react's sampled CI is entirely
`linux-x64-default`, which the whole catalog prices, so no vendor was excluded
for lack of coverage.

## Vendors whose total does not cover their whole cost

**⚠ runs-on — `has_unmodeled_fees: true`.** The $108.07 above is the AWS compute
leg only. RunsOn separately charges a flat annual license fee, from EUR 300/yr
and tiered by monthly runner volume, which this catalog does not model: the
amount depends on a volume tier and is denominated in euros, so no single dollar
figure states it honestly. Treat $108.07 as a floor, not a total. Note also that
`self_hosted_compute_estimate` means this is your own AWS bill for
infrastructure you run, priced at spot rates — not a hosted service price like
the rows beneath it.

**depot** carries a priceable fixed fee, so its total includes it: $432.29 of
minutes plus a $20.00/month plan base = $452.29.

No vendors were unpriceable (`could_not_price` was empty), and no usage was
attributed to another vendor.

## Unverified claims

Four vendors in this catalog carry `has_uncertain_rates: true` — gitlab-ci,
ubicloud, depot and blacksmith. **None of them is reported here**, because not
one of the flagged runner classes is a class react runs: they cover beta
Windows and macOS tiers, an arm64 default inferred by symmetry, and three Depot
classes mapped unavailable. React's usage is entirely `linux-x64-default`, so
none of those claims affected any figure above.

They remain in `comparison.json` under each vendor's `needs_verification`. A
repo that *did* build on macOS or Windows would see the relevant ones raised
next to the numbers they affect — including the case that runs the opposite way
from every other caveat here: Depot's macOS and Windows classes are mapped
unavailable while Depot's own pricing page lists macOS M2 Runners as a plan
feature, so its total may **understate** what it can run rather than overstate
its price.

## Rate caveats from the catalog

- **`github-actions` / `linux-x64-default`** — GitHub bills default
  (non-sized) Linux x64 jobs as either `actions_linux_slim` ($0.002/min) or
  `actions_linux` ($0.006/min), and nothing in the job data indicates which.
  The catalog assumes the higher rate so cost is never understated. This does
  not affect the $0.00 above, but it does bound the counterfactual below.
- **Included minutes** — paid GitHub plans include a monthly allowance of
  Actions minutes account-wide. It is shared across every repository under the
  account, so `ci-cost` discloses it rather than subtracting it from any single
  repo's figure.

## Counterfactual

Had this been a **private** repository, the same 108,071.27 monthly minutes
would model to **$648.43/month** on GitHub Actions at the catalogued Team rate —
which is what makes the third-party column above worth reading at all. Because
of the slim/standard ambiguity noted above, treat that as an upper bound.

## Provenance

- Catalog version: `0.3.0`
- Snapshot dates: github-actions 2026-08-02 · starsling 2026-08-03 · gitlab-ci
  2026-08-03 · warpbuild 2026-08-04 · ubicloud 2026-08-04 · depot 2026-08-04 ·
  blacksmith 2026-08-04 · runs-on 2026-08-04
- **Rates are a snapshot, not live. Verify against each vendor's current
  pricing page before acting on these numbers.**

The computed table is deterministic — a pinned catalog version plus a usage
profile always produce the same figures. This prose is not: it was written by an
agent interpreting those figures.
