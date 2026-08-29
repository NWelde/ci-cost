<h1 align="center">ci-cost</h1>

<p align="center">
  <strong>Find out what your CI actually costs — and what it would cost somewhere else.</strong>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-blue.svg">
  <img alt="Dependencies: none" src="https://img.shields.io/badge/dependencies-stdlib%20only-brightgreen.svg">
  <img alt="Vendors: 8" src="https://img.shields.io/badge/vendors-8-orange.svg">
</p>

`ci-cost` is an agent skill that samples your repository's **real** GitHub
Actions run history, prices those measured minutes against a versioned rate
catalog, and replays the exact same usage through every other vendor's pricing
mechanics.

No estimates from guesswork. No LLM anywhere in the arithmetic. Nothing leaves
your machine except GitHub API calls for the repo you're auditing.

```bash
npx skills add NWelde/ci-cost
```

---

## Table of contents

- [What a report looks like](#what-a-report-looks-like)
- [Why the "cheapest" column lies](#why-the-cheapest-column-lies)
- [Quickstart](#quickstart)
- [How it works](#how-it-works)
- [Vendors covered](#vendors-covered)
- [About the rates](#about-the-rates)
- [What it deliberately does not do](#what-it-deliberately-does-not-do)
- [Using the scripts without an agent](#using-the-scripts-without-an-agent)
- [Troubleshooting](#troubleshooting)
- [Roadmap](#roadmap)
- [Contributing a vendor rate](#contributing-a-vendor-rate)
- [Repository layout](#repository-layout)
- [Development](#development)

## What a report looks like

Ask your agent for a CI cost audit and you get `ci-cost-report.md`. Here's one
for a repo running ~5,200 Linux minutes and ~300 Windows minutes a month:

> **You are spending $34.20/month on GitHub Actions.**
>
> The cheapest alternative that can run your *entire* workload is **RunsOn at
> $5.80/month** — though that is a self-hosted compute estimate, so it is AWS
> spot pricing plus a licence, not a managed per-minute rate. The cheapest
> managed per-minute options that cover the whole workload are **Blacksmith and
> WarpBuild, both at $23.20/month** — a saving of **$11.00/month
> ($132.00/year)**.
>
> | Vendor | Monthly cost | Pricing model | Plan tier assumed | Snapshot |
> |---|---:|---|---|---|
> | runs-on | $5.80 | self-hosted compute estimate | Commercial Starter | 2026-08-04 |
> | blacksmith | $23.20 | per-minute by runner class | Pay-as-you-go | 2026-08-04 |
> | warpbuild | $23.20 | per-minute by runner class | Cloud Runners | 2026-08-04 |
> | **github-actions** (current) | **$34.20** | per-minute by runner class | Team | 2026-08-02 |
> | gitlab-ci | $55.00 | per-minute by runner class | SaaS compute-minutes add-on | 2026-08-03 |
>
> **Vendors that cannot run your full workload** — listed separately, not ranked:
>
> | Vendor | Partial cost | Cannot run | Costs you today |
> |---|---:|---|---:|
> | ubicloud | $8.32 | 300 windows-x64 min/mo | $3.00/mo |
> | depot | $20.80 | 300 windows-x64 min/mo | $3.00/mo |
> | starsling | $20.80 | 300 windows-x64 min/mo | $3.00/mo |
>
> Rates are catalog `0.1.0`, snapshotted 2026-08-02 to 2026-08-04. Verify
> against each vendor's current pricing page before acting on these numbers.

Every figure above is produced by a Python script reading a rate table. The
agent chooses what to say about them; it never computes or adjusts one.

## Why the "cheapest" column lies

This is the problem `ci-cost` exists to solve.

Vendors differ in what they **offer**, not just what they charge. Price an
iOS repo against a Linux-only vendor and its total silently excludes every
macOS minute — so it comes out smallest, sorts to the top, and reads as the
bargain, while being **unable to build the app at all**.

A real run: for a repo with 5,200 Linux and 640 macOS minutes a month, one
Linux-only vendor scores **$5.20/mo against GitHub Actions' $70.88** — a
93% "saving" that is entirely an artifact of the 640 macOS minutes it cannot
run.

`ci-cost` treats this as a first-class concept rather than a footnote:

- The comparison payload carries `is_like_for_like` per vendor.
- A vendor that fails it **can never be presented as a cheaper alternative** —
  it goes in its own section, outside the ranking.
- The report names exactly what it can't run **and what those minutes cost you
  today**, because "excludes 640 macOS minutes" only becomes legible as
  "$39.68/month".
- A vendor whose runner classes nobody has mapped yet is a **hard error**, not
  a silent zero. Confusing "verified: no equivalent" with "not mapped yet" is
  the one failure nothing downstream could detect.

If nothing is cheaper, the report says so plainly. An audit that finds no saving
is a result, not a failure.

## Quickstart

```bash
npx skills add NWelde/ci-cost
```

Select your agent (Claude Code, Codex, Cursor, …) and an install scope. The
[`skills`](https://github.com/vercel-labs/skills) CLI is fetched fresh via
`npx`, so you always get its latest version.

Then, from inside the repository you want to audit, either ask your agent in
plain language —

> what does CI cost for this repo, and would another vendor be cheaper?

— or invoke the skill directly:

```
/ci-cost
```

The agent asks how much run history to sample (30 days is the suggested
default), samples it, prices it, and writes `ci-cost-report.md` in your repo.

### Requirements

| | |
|---|---|
| **Python 3.9+** | No packages to install, ever. Every script is stdlib-only. |
| **GitHub auth** | An authenticated `gh`, or `GITHUB_TOKEN` / `GH_TOKEN` in the environment. The audit reads your repo's real run history — without it there are no measured minutes and therefore no cost. |

## How it works

```
                    GitHub REST API
                          │
              pull_github_data.py                 ← measures
                          │
                  usage-profile.json                per-runner-class
                          │                         minutes/month
                          │
                 build_comparison.py               ← prices
                          │
                   comparison.json                   every vendor,
                          │                          deterministically
                          │
              skills/ci-cost/SKILL.md              ← explains
                          │
                  ci-cost-report.md                  what matters
                                                     for this repo
```

1. **Sample.** `pull_github_data.py` walks workflow runs and jobs over the
   GitHub REST API, classifies each job's runner labels into a runner class
   (`linux-x64-default`, `macos-4-core`, `windows-arm64`, …), and extrapolates
   the sampled minutes to a monthly figure per class. It flags
   `low_confidence` when the observed history is too short to trust.
2. **Price.** `build_comparison.py` runs that profile through one pure pricing
   function per archetype — per-minute, credit-based, self-hosted compute
   estimate — for every vendor in the catalog, and emits facts as JSON. It
   takes no position on ranking.
3. **Explain.** The skill reads those facts and writes the report: what you
   spend, what's genuinely cheaper, what can't run your workload, what couldn't
   be priced and why, and the provenance of every rate.

**The scripts compute every number; the agent explains what they mean.** That
boundary is the whole design. Cost math is deterministic because nothing in the
computation path is an LLM. What needs judgment is *relevance* — a repo with no
macOS jobs doesn't need to hear that a vendor lacks macOS runners; a repo where
macOS is 40% of spend needs that stated first. A fixed report template gets one
of those two cases wrong every time.

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the full picture, including where
an LLM is and isn't allowed to appear.

## Vendors covered

Catalog `0.1.0`, snapshotted 2026-08-02 → 2026-08-04.

| Vendor | Pricing model | Role |
|---|---|---|
| GitHub Actions | per-minute by runner class | usage **source** + replay target |
| GitLab CI | per-minute by runner class | replay target |
| Blacksmith | per-minute by runner class | replay target |
| WarpBuild | per-minute by runner class | replay target |
| Depot | per-minute by runner class | replay target |
| Ubicloud | per-minute by runner class | replay target |
| Starsling | per-minute by runner class | replay target |
| RunsOn | self-hosted compute estimate | replay target |

Missing one? [Contributing a vendor rate](#contributing-a-vendor-rate) is a
contained pull request to the catalog, not a code change.

## About the rates

Vendor pricing ships as a **frozen, versioned snapshot**
(`skills/ci-cost/references/pricing-catalog.json`) — never fetched live at run
time. That's deliberate: it's what makes the arithmetic reproducible. Given a
pinned catalog version and a usage profile, the computed comparison is
identical every time, and every number traces to a catalog entry and a measured
minute count.

The trade is that rates go stale. **Every report prints its catalog version and
snapshot dates, and tells you to verify against the vendor's current pricing
page before acting on any number.** Reinstall to pick up a newer catalog.

Determinism is a claim about the math, not about the rates — and not about the
prose. The computed table is reproducible; the wording of a report written by
an agent is not.

## What it deliberately does not do

- **It does not tell you to migrate.** It reports the cost difference. Whether
  a saving justifies changing CI provider depends on things a tool can't see.
- **It does not estimate migration effort.**
- **It does not cover enterprise or negotiated pricing** — only public,
  standard pay-as-you-go tiers, which are the only rates publicly knowable.
- **It does not aggregate across repos.** One repository per audit.
- **It does not price per-seat vendors.** A per-seat cost depends on team size,
  which measured usage cannot observe — so the catalog rejects that pricing
  model outright rather than letting an uncomputable entry pass validation.
- **It does not make CI faster.** This is a cost tool, not a performance tool.

## Using the scripts without an agent

The scripts are the product; the skill is the narrator. Everything below runs
standalone, with no LLM present — which is exactly how the math stays
verifiable.

```bash
SKILL=skills/ci-cost

# 1. Measure 30 days of real usage
python3 $SKILL/scripts/pull_github_data.py acme/api \
  --window-days 30 --output usage-profile.json

# 2. Price it against every vendor (JSON facts)
python3 $SKILL/scripts/build_comparison.py usage-profile.json \
  --output comparison.json

# 3. Or just render a single-vendor markdown report
python3 $SKILL/scripts/compute_current_vendor_cost.py usage-profile.json
```

Step 3 prints a complete report on its own:

```markdown
# ci-cost report

Generated: 2026-08-05
Vendor: github-actions
Repo: acme/api
Pricing catalog version: 0.1.0, snapshot: 2026-08-02 — verify against the
vendor's current pricing page before acting on these numbers.

| Runner class | Monthly minutes | Rate ($/min) | Monthly cost |
| --- | --- | --- | --- |
| linux-x64-default | 5200.00 | $0.0060 | $31.2000 |
| windows-x64 | 300.00 | $0.0100 | $3.0000 |

**Total estimated monthly cost: $34.20**
```

## Troubleshooting

<details>
<summary><strong><code>UnrecognizedRunnerLabelError</code> — an unknown runner label</strong></summary>

Your repo uses a custom label (say `ubuntu-latest-16-core-oss`) that isn't a
stock GitHub-hosted runner name. Nothing guesses what it maps to: a wrong guess
would misprice every future audit silently.

The agent asks you which known runner class it actually is, and on your
confirmation writes `{label: runner_class}` into
`skills/ci-cost/references/runner-label-aliases.json` so the same repo never
asks twice. That file is gitignored — it's a fact about *your* CI naming, not
about vendor pricing.

If the label is genuinely self-hosted or corresponds to no GitHub-hosted SKU,
the audit stops rather than inventing a price for something GitHub doesn't sell.
</details>

<details>
<summary><strong><code>low_confidence: true</code> in the output</strong></summary>

The *earliest sampled run* was under a day old — so extrapolating it to a
monthly figure isn't reliable. Note that a wide window on a quiet repo can
still come back `low_confidence`, and that a wide window (say 300 days) is
still capped at 200 runs by default, so a busy repo may not actually get that
much history sampled. Reports surface both caveats.
</details>

<details>
<summary><strong>A vendor shows up under <code>could_not_price</code></strong></summary>

Two causes, both reported by name with a reason rather than dropped silently:

- `unmapped_runner_class` — the vendor has no catalog entry for a runner class
  you actually use. The missing classes are listed; they need adding to the
  catalog.
- `unsupported_pricing_model` — the vendor's pricing mechanics can't be modeled
  yet (per-seat pricing, for instance).

The agent will never fill in a missing rate from memory. That confidently-wrong
number is the exact failure this tool exists to avoid.
</details>

<details>
<summary><strong>No measured minutes at all</strong></summary>

Check that `gh auth status` succeeds, or that `GITHUB_TOKEN` / `GH_TOKEN` is
set with read access to the repo. Then widen the window — a repo with no runs
in the sampled period has no measurable cost.
</details>

## Roadmap

**v1** measures usage from **GitHub Actions only** — that's the one source
`pull_github_data.py` samples. Every other vendor in the catalog is a
cross-vendor *replay target*: your GitHub Actions usage priced under their
pricing mechanics, not usage measured directly from their platform.

**v2** aims to make that symmetric: sampling usage directly from other CI
providers — GitLab CI, CircleCI — as a *source*, not just a replay target, so
the audit works for repos that don't run on GitHub Actions at all.

## Contributing a vendor rate

Rates are hand-verified against the vendor's live pricing page before they land.
The `add-vendor` maintainer skill scrapes a page and proposes a mapping from the
vendor's own machine classes to ci-cost runner classes — but it writes a
**draft** and opens a PR carrying the source quote behind every rate. It never
edits the catalog directly. A number reaches the catalog only after a person has
checked it.

```bash
python3 maintainers/ci-cost/scripts/validate_vendor_draft.py <draft.json>
python3 maintainers/ci-cost/scripts/open_vendor_pr.py <draft.json>
```

`validate_vendor_draft.py` gates the draft with the *real* catalog validator, so
a passing draft cannot fail once merged.

Bug reports and pull requests are welcome. If you're changing behaviour, the
[`CHANGELOG.md`](CHANGELOG.md) records decisions and why they changed — please
add yours.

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
```

Everything under `maintainers/` is for whoever keeps the pricing catalog
current, and is deliberately excluded from what users install —
`open_vendor_pr.py` opens pull requests against *this* repo, which would make
no sense on yours.

## Development

```bash
python3 -m pytest tests/ -q
```

No dependencies to install. If the tests pass, the cost math is correct — that
is the entire point of keeping an LLM out of the computation path.

## License

[MIT](LICENSE) © Nathan Beyene
