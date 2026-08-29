# 00 — Overview, decisions, task order

## Scope

One week of work. Deployed and public at the end of it.

**In scope:** live sampling of a repo's Actions run history, pricing that usage against every
vendor in the bundled catalog snapshot, a single-page web client, containerized deployment to
GKE.

**Out of scope, state these in the README so they read as chosen rather than unfinished:** no
database, no accounts, no historical tracking, no vendor recommendation or ranking, no per-seat
pricing (deliberately unsupported — a per-seat cost is not a function of measured usage).

## Locked decisions

| Decision | Choice | Why |
|---|---|---|
| Data source | Live GitHub REST API, token required, public **and** private repos | Matches `pull_github_data.py`, which reads `GITHUB_TOKEN`/`GH_TOKEN` or falls back to `gh auth token`, and calls `/repos/{owner}/{repo}` for visibility. Unauthenticated public-only would diverge from the CLI and hit a 60/hr limit. |
| GraphQL client | Plain GraphQL over `fetch`. No Relay, no Apollo, no codegen runtime. | Relay's value only appears with fragments and pagination. This app has one query. |
| Deployment | Docker → GKE Autopilot | Target stack is Kubernetes on GCP. |
| Persistence | None. In-memory TTL cache only. | A database adds days and demonstrates nothing the reviewer is looking for. |

## Task order

| # | File | Depends on |
|---|---|---|
| 01 | `01-pricing-core.md` — the port and its tests | — |
| 02 | `02-github-sampler.md` — sampler and cache | 01 |
| 03 | `03-graphql-api.md` — schema, resolvers, server | 01, 02 |
| 04 | `04-design-system.md` — tokens, type, motion, a11y | — |
| 05 | `05-web-client.md` — components and states | 03, 04 |
| 06 | `06-deployment.md` — Docker, manifests, GKE | 03, 05 |
| 07 | `07-verification.md` — cross-validation and README | all |

## Day plan

| Day | Task |
|---|---|
| 1 | 01 through `runnerClass.ts` + tests |
| 2 | 01 complete — **checkpoint: cross-validate against the Python CLI** |
| 3 | 02 |
| 4 | 03 |
| 5 | 04 + 05 |
| 6 | 05 polish, responsive, a11y |
| 7 | 06 + 07 |

Day 2 is the checkpoint that matters. If cross-validation slips past day 3, cut GKE and deploy
to Cloud Run instead — the manifests are the least load-bearing part of the project.

## Cross-cutting traps

- **Floating-point money.** Keep full precision through the replay; round only at render.
  Rounding per line item and summing produces a total that disagrees with the CLI.
- **`noUncheckedIndexedAccess` + regex groups.** Every `match[n]` is `string | undefined`.
  Destructure and assert once, don't sprinkle `!`.
- **`Promise.all` over runs** opens one socket per run. Use a bounded worker pool.
- **A GitHub 404 on a private repo** means "this token cannot see it." Say both possibilities.
- **`exactOptionalPropertyTypes`** must stay off.
