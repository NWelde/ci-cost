# Example report — the React repository

This is a real, unedited `ci-cost` run against a public repository, kept here so
you can see the shape of the output before installing anything. It is a
snapshot: the numbers reflect catalog version `0.1.0` and that repo's run
history on the date below, and they will not match what you get today.

Note the sampling caveat at the top — the report leads with the limits of its
own measurement rather than burying them.

---

# CI Cost Audit — `react/react`

Generated 2026-08-06 · catalog version `0.1.0`

> **Sampling caveat — read this first.** A 10-day window was requested, but the
> sampler's default cap of 200 runs was reached after **1.38 days** of history.
> This repo is busy enough that 10 days of runs do not fit in 200 runs, so the
> monthly figures below are extrapolated from roughly a day and a half of
> activity, not from ten days. `low_confidence` came back `false` (the earliest
> sampled run was more than a day old), but a bursty week — a release, a large
> refactor, a CI outage — would move these numbers. Re-run with a higher
> `--max-runs` for a genuinely 10-day picture.

## What CI costs today

**$437.48/month** on GitHub Actions, modeled from 2,574 sampled jobs across 200
runs, extrapolating to **72,912.51 minutes/month** — all of it on one runner
class, `linux-x64-default`.

## The cheapest alternative that can run the whole workload

**runs-on — $72.91/month**, a difference of **$364.56/month** versus GitHub
Actions (about 83% lower). Every vendor in the catalog priced this workload
like-for-like: the repo uses a single standard Linux runner class, which every
vendor supports, so nothing was excluded from any total and no vendor came back
unpriceable.

That also means the comparison here is unusually simple — it is one rate
against another on the same minutes. The spread between vendors is entirely a
per-minute rate difference, not a capability difference.

## Comparison

| Vendor | Modeled monthly cost | Pricing model | Plan tier assumed | Snapshot |
|---|---|---|---|---|
| runs-on | $72.91 | self-hosted compute estimate | Commercial Starter (annual license; AWS compute billed by AWS at spot rates) | 2026-08-04 |
| ubicloud | $116.66 | per-minute by runner class | Premium Runners (pay-as-you-go) | 2026-08-04 |
| blacksmith | $291.65 | per-minute by runner class | Pay-as-you-go | 2026-08-04 |
| depot | $291.65 | per-minute by runner class | Developer ($20/mo base + PAYG overage) | 2026-08-04 |
| starsling | $291.65 | per-minute by runner class | Usage-based (pay-as-you-go) | 2026-08-03 |
| warpbuild | $291.65 | per-minute by runner class | Cloud Runners (pay-as-you-go) | 2026-08-04 |
| **github-actions (current)** | **$437.48** | per-minute by runner class | Team (pay-as-you-go) | 2026-08-02 |
| gitlab-ci | $729.13 | per-minute by runner class | GitLab.com SaaS hosted runners, compute-minutes add-on | 2026-08-03 |

Two things about the table worth reading carefully:

- **runs-on is not a like-for-like billing model even though it is a
  like-for-like *capability* model.** Its figure is a self-hosted compute
  estimate: AWS bills the compute directly at spot rates, and the annual
  license is separate. It is priced against the same minutes as everyone else,
  but the number behaves differently — spot pricing moves, and the operational
  work of running your own runners is not in it.
- **Four vendors tie at $291.65** because the catalog has them at the same
  per-minute rate for standard Linux. On a single-runner-class workload like
  this one, nothing in the cost math distinguishes them.

## Vendors that cannot run the full workload

None. Every vendor in the catalog priced this workload in full
(`is_like_for_like: true` across the board, zero excluded minutes).

## Vendors that could not be priced

None.

## Usage attributed to another vendor

None — no runner labels in this repo were confirmed as already running on a
third-party vendor.

## Provenance

- Catalog version: `0.1.0`
- Rate snapshot dates: GitHub Actions 2026-08-02; GitLab CI and Starsling
  2026-08-03; Blacksmith, Depot, Ubicloud, WarpBuild and runs-on 2026-08-04
- All plan tiers are public, non-negotiated list rates. Enterprise or
  negotiated pricing is not modeled.
- Catalog disclaimer: *rates are a snapshot, not live. Verify against each
  vendor's current pricing page before acting on these numbers.*

The computed figures are deterministic — the same usage profile against the
same pinned catalog always produces the same table. The surrounding prose is
not; it is my reading of what the numbers mean for this repo.
