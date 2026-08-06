# ci-cost

**Third-party CI runners advertise big savings. What is the switch actually
worth for *your* workload?**

`ci-cost` measures your repository's real GitHub Actions usage, then replays
those exact minutes through every other vendor's pricing mechanics — including
the fixed fees the pricing pages bury, and the vendors that cannot run your
jobs at all.

Nothing is estimated from guesswork, no numbers are invented by a language
model, and nothing leaves your machine except the GitHub API calls for the repo
you are auditing.

[![tests](https://github.com/NWelde/ci-cost/actions/workflows/tests.yml/badge.svg)](https://github.com/NWelde/ci-cost/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
![Dependencies: none](https://img.shields.io/badge/dependencies-stdlib%20only-brightgreen)

---

## Contents

- [Why not just multiply minutes by a rate?](#why-not-just-multiply-minutes-by-a-rate)
- [Example: `facebook/react`](#example-facebookreact)
- [Install](#install)
- [Usage](#usage)
- [Requirements](#requirements)
- [How it works](#how-it-works)
- [Reading the output](#reading-the-output)
- [About the rates](#about-the-rates)
- [What it does not do](#what-it-does-not-do)
- [Roadmap](#roadmap)
- [Repository layout](#repository-layout)
- [Contributing a vendor rate](#contributing-a-vendor-rate)
- [Development](#development)
- [License](#license)

---

## Why not just multiply minutes by a rate?

Because that is where the answer goes wrong, quietly and in the expensive
direction. The arithmetic is trivial; being *right* is not. A careful person
doing this in a spreadsheet has four ways to end up confidently wrong:

| The trap | What `ci-cost` does |
|---|---|
| A vendor's headline per-minute rate omits a **fixed monthly fee** — RunsOn charges a tiered annual license in euros; Depot's plan has a $20/mo base | Fees are part of the total (`base_monthly_cost`), and a fee that can't be stated as one number flags the vendor `has_unmodeled_fees` so it can't be presented as cheapest |
| A vendor **can't run part of your workload** — a Linux-only host priced against an iOS repo drops every macOS minute, so it looks cheapest while being unable to build the app | `is_like_for_like: false` pulls it out of the ranking entirely, and reports what those minutes cost you today |
| **Public repositories are free** on GitHub's standard runners, so a "saving" can be negative | Repo visibility is detected and priced accordingly |
| A **plan allowance** looks like a discount, but it belongs to the whole account | Disclosed, never silently subtracted from one repo |

The other half of the work is the rate catalog itself: eight vendors,
hand-verified against their live pricing pages, with each runner class mapped
to the vendor's own equivalent and a source quote behind every number. Some of
those rates only appear behind a vCPU slider or a client-side tab — they were
read off by hand. That is the part you would otherwise spend an afternoon on,
and again whenever a vendor changes pricing.

**What this deliberately is not:** a billing dashboard. GitHub's own billing
page and usage export already tell you exactly what you were charged, and for
that question they are the source of truth — `ci-cost` samples run history and
extrapolates, which is an estimate of a number you can look up. The part with
no substitute is the cross-vendor replay and the guardrails above.

---

## Example: `facebook/react`

A real audit, run 2026-08-05 against pricing catalog **v0.2.0**.

The sample covered **~6.5 days of runner history** — precisely `sampled_days:
6.43`, drawn from **1,000 workflow runs and 22,824 jobs**, all of it default
Linux x64 (`linux-x64-default`). That is **26,782.5 measured minutes** over the
sampled window, which extrapolates to **124,924.77 minutes per month**.

Priced on GitHub Actions' catalogued Team rate, that usage models to
**$749.55/month**. The same minutes replayed through the rest of the catalog:

| Vendor | Modeled monthly cost | Pricing-model basis | Plan tier assumed | Catalog snapshot |
|---|---:|---|---|---|
| runs-on ⚠ | $124.92 | self-hosted compute estimate | Commercial Starter (annual license; AWS compute at spot rates) | 2026-08-04 |
| ubicloud | $199.88 | per-minute by runner class | Premium Runners (pay-as-you-go) | 2026-08-04 |
| blacksmith | $499.70 | per-minute by runner class | Pay-as-you-go | 2026-08-04 |
| starsling | $499.70 | per-minute by runner class | Usage-based (pay-as-you-go) | 2026-08-03 |
| warpbuild | $499.70 | per-minute by runner class | Cloud Runners (pay-as-you-go) | 2026-08-04 |
| depot | $519.70 | per-minute by runner class | Developer ($20/mo base + overage) | 2026-08-04 |
| **GitHub Actions** *(current)* | **$749.55** | per-minute by runner class | Team (pay-as-you-go) | 2026-08-02 |
| gitlab-ci | $1,249.25 | per-minute by runner class | SaaS hosted runners + compute-minutes add-on | 2026-08-03 |

Every vendor came back `is_like_for_like: true` here — react's sampled CI is
100% default Linux x64, a class the whole catalog prices — so no vendor is
excluded from the comparison for lack of coverage.

⚠ `runs-on` carries `has_unmodeled_fees: true`: the $124.92 is its AWS compute
leg only, and RunsOn separately charges a tiered annual license fee in euros
that no single dollar figure states honestly. Its row is a floor, not a total,
and it is not the answer to "what's cheapest". `depot`'s $519.70 is $499.70 of
minutes plus its $20.00/mo plan base. See
[Reading the output](#reading-the-output).

Two things a real audit prints, and you should carry into any example:

`facebook/react` is a **public repository**, and GitHub does not charge for
standard hosted runners on public repos. `ci-cost` detects this — the audit
reports react's own GitHub Actions spend as **$0.00/month**, and the $749.55
above is what that same usage *would* cost at the catalogued paid rate, which
is what makes the cross-vendor column meaningful. The replay targets are not
zeroed: a third-party runner host bills an open-source project like anyone
else, so those figures stand as written. (Larger, sized runners are billed on
public repos too; react's sampled usage is all standard Linux x64.)

Second, GitHub bills default non-sized Linux x64 at either $0.002/min or
$0.006/min depending on account type. The job data does not say which applies,
and the catalog assumes the higher rate, so treat that row as an upper bound.

---

## Install

```bash
npx skills add NWelde/ci-cost
```

Select your agent (Claude Code, Codex, Cursor, …) and an install scope. The
[`skills`](https://github.com/vercel-labs/skills) CLI is fetched fresh through
`npx`, so you always get its latest version. Reinstall to pick up a newer
pricing catalog.

## Usage

Ask your agent for a CI cost audit in plain language, or invoke the skill
directly:

```
/ci-cost
```

It will ask which repository to audit and how many days of history to sample,
size the run cap to the repo's own activity, then run the pipeline and write
the report — telling you what cap it used and whether the sample actually
reached back as far as the window you asked for.

The scripts are also a normal CLI, usable with no agent in the loop:

```bash
# 1. sample real usage (7-day window, up to 1000 runs)
python3 skills/ci-cost/scripts/pull_github_data.py facebook/react \
    --window-days 7 --max-runs 1000 --output usage-profile.json

# 2. price it against every vendor in the catalog
python3 skills/ci-cost/scripts/build_comparison.py usage-profile.json \
    --current-vendor github-actions --output comparison.json
```

`comparison.json` is the whole result: per-vendor totals, per-runner-class line
items, plan tiers, snapshot dates, and coverage flags.

> **Window vs. sample.** `--window-days` is what you *ask for*; `--max-runs` is
> what you actually *get*. On a busy repo the run cap is hit long before the
> window is — 200 runs of `facebook/react` covers about a day and a half, not
> ten days. The usage profile always reports the true `sampled_days`, and the
> report is required to state it. Raise `--max-runs` to genuinely widen the
> window.

## Requirements

- **Python 3.9+** — no packages to install. Every script is stdlib-only.
- **An authenticated `gh`** (`gh auth login`), or a `GITHUB_TOKEN` /
  `GH_TOKEN` in the environment. The audit reads your repo's real run history;
  without it there are no measured minutes and therefore no cost. An
  environment token wins over `gh` when both are present, so exporting one is
  how you pick a specific identity.

## How it works

```
GitHub REST API  ──►  pull_github_data.py        measured minutes per runner class
                            │                     (usage-profile.json)
                            ▼
pricing-catalog.json ──►  compute_current_vendor_cost.py   what you pay today
                            │
                            ▼
                      replay_cross_vendor_cost.py    same usage, other vendors'
                            │                        pricing mechanics
                            ▼
                      build_comparison.py        comparison.json
                            │
                            ▼
                      SKILL.md (the agent)       prose report
```

The cost path is **deterministic plain Python**. Given a usage profile and a
pinned catalog version, the computed comparison is byte-identical every time,
and every figure traces back to a catalog entry. The agent layer on top only
interprets facts that are already computed — it never produces, adjusts, or
fills in a number.

That split exists because *which* fact matters depends on the repo: a vendor
with no macOS runners is the headline for an iOS project and noise for a
Linux-only one. See [`ARCHITECTURE.md`](ARCHITECTURE.md) for exactly where the
deterministic/LLM boundary sits.

Unrecognized runner labels **fail loudly** ("add it to the catalog") rather than
being silently guessed at a plausible rate. A narrow, human-confirmed alias file
exists for repos with non-standard label naming; it is an escape hatch, not a
relaxation of that rule.

## Reading the output

A report opens with your measured monthly spend and the cheapest alternative
**that can actually run your workload**, then the full comparison table —
vendor, modeled monthly cost, pricing-model basis, plan tier assumed, catalog
snapshot date.

Here is the core of a real run against the React repository:

> **$437.48/month** on GitHub Actions, modeled from 2,574 sampled jobs across
> 200 runs, extrapolating to **72,912.51 minutes/month** — all of it on one
> runner class, `linux-x64-default`.
>
> The cheapest alternative that can run the whole workload:
> **runs-on — $72.91/month**, a difference of **$364.56/month** (about 83%
> lower).

| Vendor | Modeled monthly cost | Pricing model | Plan tier assumed | Snapshot |
|---|---|---|---|---|
| runs-on | $72.91 | self-hosted compute estimate | Commercial Starter (annual license; AWS compute billed by AWS) | 2026-08-04 |
| ubicloud | $116.66 | per-minute by runner class | Premium Runners (pay-as-you-go) | 2026-08-04 |
| blacksmith | $291.65 | per-minute by runner class | Pay-as-you-go | 2026-08-04 |
| depot | $291.65 | per-minute by runner class | Developer ($20/mo base + PAYG overage) | 2026-08-04 |
| starsling | $291.65 | per-minute by runner class | Usage-based (pay-as-you-go) | 2026-08-03 |
| warpbuild | $291.65 | per-minute by runner class | Cloud Runners (pay-as-you-go) | 2026-08-04 |
| **github-actions (current)** | **$437.48** | per-minute by runner class | Team (pay-as-you-go) | 2026-08-02 |
| gitlab-ci | $729.13 | per-minute by runner class | GitLab.com SaaS hosted runners, compute-minutes add-on | 2026-08-03 |

The full report — including the sampling caveat it leads with, why `runs-on`'s
number is not a like-for-like *billing* model, and the provenance block — is in
[`examples/react-audit.md`](examples/react-audit.md).

That "can actually run your workload" qualifier is the point. Vendors differ in
what they *offer*, not just what they charge. A Linux-only vendor priced against
an iOS repo produces a total that excludes every macOS minute — it looks like
the cheapest option while being unable to build the app. `ci-cost` marks such a
vendor `is_like_for_like: false` and never presents it as an alternative:
it reports what the vendor can't run, and what those minutes cost you today, in
its own section outside the ranking.

A second flag guards the same failure from the other direction.
`has_unmodeled_fees: true` means the vendor charges a fixed fee the catalog
can't state as a single number, so its total is a floor rather than a figure.
RunsOn is the live case: its per-minute rates are an AWS pass-through with no
markup, which makes it the cheapest row in most tables, while a tiered annual
license fee in euros sits outside the total. Such a vendor stays in the table —
its usage leg is real — but never as a bare "cheapest".

Totals are reported split, as `usage_monthly_cost` plus `base_monthly_cost`, so
a plan fee is something you see rather than infer.

Table ordering is by modeled cost for stable output. It is a sort, not a
recommendation.

## About the rates

Vendor pricing ships as a **frozen, versioned snapshot**
(`skills/ci-cost/references/pricing-catalog.json`) — never fetched live at run
time. That is deliberate: it is what makes the arithmetic reproducible.

The trade is that rates go stale. **Every report prints its catalog version and
per-vendor snapshot dates, and tells you to verify against the vendor's current
pricing page before acting on any number.** Reinstall to pick up a newer
catalog.

Determinism is a claim about the math, not about the rates — and not about the
prose. The computed table is reproducible; the wording of an agent-written
report is not.

Catalog **v0.2.0** currently prices 8 vendors: `github-actions`, `gitlab-ci`,
`starsling`, `warpbuild`, `ubicloud`, `depot`, `blacksmith`, `runs-on`.

## What it does not do

- **It does not tell you to migrate.** It reports the cost difference. Whether
  a saving justifies changing CI provider depends on things a tool can't see.
- **It does not estimate migration effort.**
- **It does not make your CI faster.** This is a spend audit, not a performance
  or best-practice review.
- **It does not cover enterprise or negotiated pricing** — only public,
  standard pay-as-you-go tiers, the only rates publicly knowable.
- **It does not aggregate across repos.** One repository per audit.
- **It does not price per-seat vendors.** A per-seat cost depends on team size,
  which measured usage cannot observe.
- **It does not subtract a plan's included minutes.** The allowance belongs to
  the account and is shared across every repo under it; a one-repo audit can't
  see how much of it the others consumed. The report says the allowance exists
  and that the total does not net it out.
- **It does not price every fixed fee.** Where a vendor's platform fee is
  tiered, ranged, or non-USD, the catalog records it as unpriceable rather than
  guessing. That vendor's total covers usage only, is flagged
  `has_unmodeled_fees`, and cannot be presented as the cheapest option.

## Roadmap

**v1** measures usage from **GitHub Actions only** — that is the one source
`pull_github_data.py` samples. Every other vendor in the catalog is a
cross-vendor *replay target*: your GitHub Actions usage priced under their
pricing mechanics, not usage measured directly from their platform.

**v2** aims to make that symmetric: sampling usage directly from other CI
providers — GitLab CI, CircleCI — as a *source*, not just a replay target, so
the audit works for repos that don't run on GitHub Actions at all.

**Planned: import billed minutes instead of sampling them.** Sampling is the
weakest link in the pipeline — it walks recent run history, stops at a run cap,
and extrapolates to a month, so the current-spend figure is an estimate of a
number GitHub already knows exactly. Accepting a GitHub usage-export CSV as an
alternative input would replace that estimate with the real billed minutes,
remove the run cap and window questions entirely, and let the cross-vendor
replay — the part with no substitute — run on exact figures. Not implemented
yet; sampling is currently the only input.

## Repository layout

```
skills/ci-cost/          the installable skill — this is what ships
  SKILL.md
  scripts/               stdlib-only, runnable and tested without an LLM
  references/            the versioned pricing catalog

maintainers/ci-cost/     catalog authoring; never copied into an install
  SKILL.md               the add-vendor skill
  scripts/               scraping, draft validation, catalog PRs

tests/                   flat, one test module per feature
examples/                a real report, kept for reference
```

Everything under `maintainers/` is for whoever keeps the pricing catalog
current. It is deliberately excluded from what users install —
`open_vendor_pr.py` opens pull requests against *this* repo, which would make no
sense on yours.

## Contributing a vendor rate

Adding a vendor should be a contained pull request to the catalog, not a code
change.

Rates are hand-verified against the vendor's live pricing page before they land.
The `add-vendor` skill scrapes a page and proposes a runner-class mapping, but
it writes a *draft* under `maintainers/ci-cost/references/vendor-drafts/` and
opens a PR carrying the source quote behind every rate — it never edits the
catalog directly. A number reaches the catalog only after a person has checked
it.

Bug reports and vendor-rate corrections are both welcome as issues; please
include the pricing-page URL and the date you read it.

## Development

```bash
python3 -m pytest tests/ -q
```

Stdlib-only, so there is no build, bundle, or lint step.

CI runs on every push and pull request
([`.github/workflows/tests.yml`](.github/workflows/tests.yml)): the suite on
Python 3.9 and 3.13 — the ends of the advertised support range, so neither can
break unnoticed — plus a separate job that loads `pricing-catalog.json` and
validates every pending vendor draft. That second job exists because catalog
PRs are the one thing this repo merges routinely, and a malformed vendor entry
would otherwise surface as a wrong number in someone's audit rather than an
error.

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for how the pieces fit and
[`CHANGELOG.md`](CHANGELOG.md) for the decision history — including which
earlier design decisions were reversed and why.

## License

[MIT](LICENSE) © Nathan Beyene
