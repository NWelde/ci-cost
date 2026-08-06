# ci-cost

Measures what a repository's CI **actually costs**, and what the same workload
would cost on other vendors.

It samples your real GitHub Actions run history over the `gh` API, prices those
measured minutes against a versioned rate catalog, and replays the same usage
through each other vendor's pricing mechanics. Nothing is estimated from
guesswork and nothing leaves your machine except the GitHub API calls for the
repo you're auditing.

## Install

```bash
npx skills add NWelde/ci-cost
```

Select your agent (Claude Code, Codex, Cursor, …) and an install scope. The
[`skills`](https://github.com/vercel-labs/skills) CLI is fetched fresh via
`npx`, so you always get its latest version.

Then ask your agent for a CI cost audit, or invoke it directly:

```
/ci-cost
```

## Requirements

- **Python 3.9+** — no packages to install. Every script is stdlib-only.
- **An authenticated `gh`**, or a `GITHUB_TOKEN` / `GH_TOKEN` in the
  environment. The audit reads your repo's real run history; without it there
  are no measured minutes and therefore no cost.

## What you get

A report that opens with your measured monthly spend and the cheapest
alternative **that can actually run your workload**, followed by the full
comparison — vendor, modeled monthly cost, pricing-model basis, plan tier
assumed, catalog snapshot date.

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
the cheapest option while being unable to build the app. `ci-cost` never
presents such a vendor as an alternative: it reports what the vendor can't run
and what those minutes cost you today, in its own section, outside the ranking.

## What it does not do

- **It does not tell you to migrate.** It reports the cost difference. Whether
  a saving justifies changing CI provider depends on things a tool can't see.
- **It does not estimate migration effort.**
- **It does not cover enterprise or negotiated pricing** — only public,
  standard pay-as-you-go tiers, which are the only rates publicly knowable.
- **It does not aggregate across repos.** One repository per audit.
- **It does not price per-seat vendors.** A per-seat cost depends on team size,
  which measured usage cannot observe.

## About the rates

Vendor pricing ships as a **frozen, versioned snapshot**
(`skills/ci-cost/references/pricing-catalog.json`) — never fetched live at run
time. That's deliberate: it's what makes the arithmetic reproducible. Given a
pinned catalog version and a usage profile, the computed comparison is
identical every time and every number traces to a catalog entry.

The trade is that rates go stale. **Every report prints its catalog version and
snapshot dates, and tells you to verify against the vendor's current pricing
page before acting on any number.** Reinstall to pick up a newer catalog.

Determinism is a claim about the math, not about the rates — and not about the
prose. The computed table is reproducible; the wording of a report written by
an agent is not.

## Roadmap

**v1** measures usage from **GitHub Actions only** — that's the one source
`pull_github_data.py` samples. Every other vendor in the catalog is a
cross-vendor *replay target*: your GitHub Actions usage priced under their
pricing mechanics, not usage measured directly from their platform.

**v2** aims to make that symmetric: sampling usage directly from other CI
providers — GitLab CI, CircleCI — as a *source*, not just a replay target,
so the audit works for repos that don't run on GitHub Actions at all.

## Layout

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
current. It is deliberately excluded from what users install — `open_vendor_pr.py`
opens pull requests against *this* repo, which would make no sense on yours.

Adding a vendor should be a contained pull request to the catalog, not a code
change. See [`ARCHITECTURE.md`](ARCHITECTURE.md) for how the pieces fit and
where an LLM is and isn't allowed, and [`CHANGELOG.md`](CHANGELOG.md) for the
decision history.

## Contributing a vendor rate

Rates are hand-verified against the vendor's live pricing page before they land.
The `add-vendor` skill scrapes a page and proposes a mapping, but it writes a
*draft* and opens a PR carrying the source quote behind every rate — it never
edits the catalog directly. A number reaches the catalog only after a person
has checked it.

## Development

```bash
python3 -m pytest tests/ -q
```
