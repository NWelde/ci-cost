# ci-cost

An independent, vendor-agnostic **cost approximator** for CI. It answers the two
questions a billing page cannot: what would this same workload cost on a
different vendor, and what is a CI speed improvement worth in dollars.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
![Dependencies: none](https://img.shields.io/badge/dependencies-stdlib%20only-brightgreen)

## ci-cost: cross-vendor CI cost comparison

`ci-cost` samples a repository's real GitHub Actions run history over the `gh`
API, totals the measured minutes per runner class, and replays that one usage
profile through **8 vendors' pricing mechanics** — per-minute, credit-based, and
self-hosted compute estimate. Every vendor is priced from the same measured
minutes, so a comparison varies by pricing model and never by workload.

**It is not a billing tool.** GitHub's billing page and usage export already
report exactly what you were charged, and for that question they are the source
of truth. `ci-cost` samples and extrapolates, which is an approximation of a
number you can look up. The part with no substitute is the cross-vendor replay.

**Three flags mark a total you should not read at face value**, because the
cheapest-looking row is usually cheapest for a reason that isn't price:

- **`is_like_for_like: false`** — the vendor cannot run part of the workload, so
  its total silently excludes those minutes. A Linux-only host priced against an
  iOS repo drops every macOS minute and sorts to the top while being unable to
  build the app. Such a vendor is reported outside the ranking, with what those
  minutes cost you today.
- **`has_unmodeled_fees: true`** — a fixed fee exists that cannot be stated as
  one number, so the total is a floor. RunsOn is the live case: its per-minute
  rates are an AWS pass-through with no markup, while a tiered annual license fee
  in euros sits outside the figure. Priceable fees *are* included — Depot's
  $20/mo plan base is in its total, and totals are reported split as usage plus
  base so a fee is visible rather than inferred.
- **`has_uncertain_rates: true`** — whoever authored the entry was not confident
  about a claim and recorded why. This one cuts both ways: a beta rate may rise,
  but an uncertain *unavailable* mapping means the vendor may run **more** than
  its exclusions say, understating it.

Repository visibility is priced too — GitHub does not bill standard runners on
public repos, so a "saving" there can be negative. Unrecognized runner labels
fail loudly rather than being guessed at a plausible rate.

**Vendor-agnostic on purpose.** `ci-cost` is not published by a CI vendor and has
no preferred answer. Every vendor is priced by the same rules and subject to the
same guardrails, including the one whose ecosystem this is built for.

## Using it with `ci-speedup` and `ci-score`

Built to sit alongside StarSling's CI skills in
[`starslingdev/skills`](https://github.com/starslingdev/skills), and deliberately
not overlapping them:
[`ci-score`](https://github.com/starslingdev/skills/tree/main/skills/ci-score)
grades CI *configuration*;
[`ci-speedup`](https://github.com/starslingdev/skills/tree/main/skills/ci-speedup)
finds what makes CI *slow*; `ci-cost` prices it. The routing is mutual — each
skill's frontmatter names the others — and nothing is coupled.

`ci-speedup` already reports findings in **runner-minutes saved**, and `ci-cost`
is the only one of the three that turns minutes into dollars. That makes the
handoff direct in both directions. **Before** an optimization pass, `ci-cost`
ranks the workload by spend rather than duration: macOS bills at $0.062/min
against Linux's $0.006, so the slowest job is frequently not the costliest one.
**After** a pass, it prices the minutes that went away — "we cut runner-minutes
40%" is an engineering result; "that's $180/month" is the version that survives
contact with a budget.

## Install

```bash
npx skills add NWelde/ci-cost
```

Select your agent (Claude Code, Codex, Cursor, …) and an install scope. The
[`skills`](https://github.com/vercel-labs/skills) CLI (built by Vercel) is
fetched fresh via `npx`, so you always get its latest version. Reinstall to pick
up a newer pricing catalog.

Then invoke it with your agent:

```bash
# Claude Code
/ci-cost
```

## First run

**Requirements:**

- An authenticated **GitHub CLI** (`gh auth login`), or a `GITHUB_TOKEN` /
  `GH_TOKEN` in the environment. Read access to the repo's Actions data is
  enough. An environment token wins over `gh` when both are present.
- **`python3` (3.9 or newer)**. Every script is stdlib-only — nothing to install.

**What it does:** it asks which repository to audit and how much history to
sample, sizes the run cap to that repo's own activity, then samples run history,
prices it, and writes a report to `./ci-cost-report.md` in your working
directory. It tells you what cap it used and whether the sample actually reached
as far back as the window you asked for. Nothing leaves your machine except the
GitHub API calls for the repo being audited.

**Every figure carries its basis.** Only the measured minutes are observed;
monthly minutes are those times an extrapolation factor, and every dollar is
those minutes times a catalog rate. A report states the multiplier next to the
figure rather than in a closing caveat, and says so in the lead line when the
sample is under a week.

**A worked example** is committed at
[`examples/react-audit.md`](examples/react-audit.md) — `facebook/react`, catalog
v0.3.0: 4,712.9 minutes measured over 1.31 days, ×22.9 → 108,071 min/month,
modeling to **$0.00** on GitHub Actions because the repo is public, or
**$648.43/mo** had it been private.

## About the rates

Vendor pricing ships as a **frozen, versioned snapshot**
(`skills/ci-cost/references/pricing-catalog.json`), never fetched live. That is
what makes the arithmetic reproducible: a pinned catalog version plus a usage
profile always produce the same figures, and every number traces to a catalog
entry. Determinism is a claim about the math, not about the rates — and not about
the prose, which an agent writes.

The trade is that rates go stale. **Every report prints its catalog version and
per-vendor snapshot dates, and tells you to verify against the vendor's current
pricing page before acting on any number.** Every rate is hand-verified against
the live page before it lands, mapped to that vendor's own equivalent, with a
source quote recorded behind it — some are only visible behind a vCPU slider or a
client-side tab and were read off by hand.

Catalog **v0.3.0** prices `github-actions`, `gitlab-ci`, `starsling`,
`warpbuild`, `ubicloud`, `depot`, `blacksmith` and `runs-on`.

**Out of scope:** enterprise or negotiated pricing; per-seat vendors (a seat cost
is not a function of measured usage); multi-repo aggregation; migration effort;
and subtracting a plan's included minutes, which belong to the whole account
rather than one repo and are disclosed instead. `ci-cost` ranks on modeled cost
alone — speed, reliability, support and coverage breadth sit outside the model,
and any of them can outweigh the dollar figure.

## Learn more

- [`skills/ci-cost/SKILL.md`](skills/ci-cost/SKILL.md): the full skill contract —
  what the agent may and may not do with a computed figure.
- [`ARCHITECTURE.md`](ARCHITECTURE.md): how the pieces fit and exactly where the
  deterministic/LLM boundary sits. The cost path is plain Python; the agent layer
  only interprets facts already computed and never produces or adjusts a number.
- [`skills/ci-cost/references/pricing-catalog.json`](skills/ci-cost/references/pricing-catalog.json):
  the versioned rate catalog itself.
- [`examples/react-audit.md`](examples/react-audit.md): a real report, unedited.
- [`CHANGELOG.md`](CHANGELOG.md): the decision history, including which earlier
  design decisions were reversed and why.

**Roadmap.** v1 measures usage from GitHub Actions only; every other vendor is a
replay target. v2 aims to sample other providers as a *source*. Also planned:
importing a GitHub usage-export CSV instead of sampling, which would replace the
extrapolation with exact billed minutes.

## For maintainers

Catalog authoring lives under [`maintainers/ci-cost/`](maintainers/ci-cost/) and
is never copied into an install — `open_vendor_pr.py` opens pull requests against
*this* repo, which would make no sense on yours. Adding a vendor is a contained
pull request to the catalog, not a code change: the `add-vendor` skill scrapes a
pricing page and proposes a mapping, but writes a *draft* and opens a PR carrying
the source quote behind every rate. A number reaches the catalog only after a
person has checked it.

```bash
python3 -m pytest tests/ -q                                    # 588 tests, no build step
uv run --python 3.9 --with pytest python -m pytest tests/ -q   # the CI floor
```

CI runs the suite on Python 3.9 and 3.13 plus a catalog-validation job, on every
push to `master` and every pull request
([`.github/workflows/tests.yml`](.github/workflows/tests.yml)). Fork pull
requests require maintainer approval before any workflow runs.

## License

[MIT](LICENSE)
