# 03 — `packages/server`: GraphQL API

## Goal

Expose the sampler and the pricing package over GraphQL, with a schema shaped so the caveats
cannot be dropped on the way to the UI.

## Prerequisites

Tasks 01 and 02.

## Files to create

```
packages/server/src/schema.ts
packages/server/src/resolvers.ts
packages/server/src/index.ts
.env.example
```

## `schema.ts`

Export `typeDefs` as a template literal tagged `/* GraphQL */`. Every description string below is
doing real work — it is what makes the schema reviewable on its own. Keep them.

```graphql
"""
A measured window of a repository's Actions usage.
Only 'measuredMinutes' is observed; every monthly figure is that measurement
multiplied by 'extrapolationFactor'.
"""
type UsageProfile {
  owner: String!
  repo: String!
  repoVisibility: RepoVisibility!
  windowDays: Int!
  "Days of history the sample actually covered."
  sampledDays: Float!
  "Minutes actually observed. The only figure here that is a fact."
  measuredMinutes: Float!
  "How far the measured minutes were stretched to reach a month."
  extrapolationFactor: Float
  sampledRunCount: Int!
  sampledJobCount: Int!
  maxRunsUsed: Int!
  maxRunsAuto: Boolean!
  "True when the run cap was hit, so the window may hold unsampled runs."
  windowPossiblyTruncated: Boolean!
  estimatedRunsPerDay: Float
  "True when the observed history is too short to trust."
  lowConfidence: Boolean!
  perClassMinutesSampled: [RunnerClassMinutes!]!
  perClassMinutesMonthly: [RunnerClassMinutes!]!
}

enum RepoVisibility { public private }

type RunnerClassMinutes { runnerClass: String!  minutes: Float! }

enum PricingModel {
  per_minute_by_runner_class
  credit_based
  self_hosted_compute_estimate
}

type LineItem {
  runnerClass: String!
  monthlyMinutes: Float!
  ratePerMinute: Float!
  monthlyCost: Float!
  creditsPerMinute: Float
  monthlyCredits: Float
  "True when this line is zero because the repo is public, not because the rate is zero."
  freeOnPublicRepo: Boolean
}

"Minutes this vendor was verified not to be able to run."
type ExcludedLineItem { runnerClass: String!  monthlyMinutes: Float! }

type VendorEstimate {
  vendor: String!
  pricingModel: PricingModel!
  planTier: String!
  sourceUrl: String!
  snapshotDate: String!
  "Null means a real fixed fee the catalog cannot state."
  baseMonthlyCost: Float
  baseCostNote: String
  lineItems: [LineItem!]!
  excludedLineItems: [ExcludedLineItem!]!
  usageMonthlyCost: Float!
  "Usage plus the fixed fee. A floor, not a figure, when hasUnmodeledFees."
  totalMonthlyCost: Float!
  hasUnmodeledFees: Boolean!
  excludedMonthlyMinutes: Float!
  "False when this vendor cannot run part of the measured workload."
  isLikeForLike: Boolean!
  "True when the catalog entry is unverified against the vendor's own pricing page."
  needsVerification: Boolean!
}

type Estimate {
  catalogVersion: String!
  disclaimer: String!
  usageProfile: UsageProfile!
  "Every vendor, ordered by total cost. Ordering is not a ranking."
  vendors: [VendorEstimate!]!
}

type Vendor {
  id: String!
  pricingModel: PricingModel!
  planTier: String!
  sourceUrl: String!
  snapshotDate: String!
  needsVerification: Boolean!
}

type Query {
  "Sample a repository's run history and price it against every vendor."
  estimate(repo: String!, windowDays: Int = 30): Estimate!
  "The vendors in the bundled catalog snapshot."
  vendors: [Vendor!]!
  catalogVersion: String!
}
```

## `resolvers.ts`

Thin by design: sample, price, rename. Every number comes out of `@ci-cost/pricing`, so the API
cannot produce a figure the CLI would not.

- Validate `windowDays` in `[1, 90]`. Longer windows cost more API calls than they add accuracy,
  since GitHub retains run history for a limited time.
- Convert snake_case to camelCase here and nowhere else.
- Convert `Record<runnerClass, minutes>` to a sorted `[{ runnerClass, minutes }]` list.
- Map `undefined` optional fields to `null` explicitly.

### Error codes

Map domain errors to `GraphQLError` with an `extensions.code`. The UI branches on these, so they
are part of the contract — document them in the README.

| Code | Cause | UI copy |
|---|---|---|
| `INVALID_REPO` | unparseable argument | "Enter a repository as owner/repo." |
| `INVALID_WINDOW` | window out of `[1, 90]` | "Choose a window between 1 and 90 days." |
| `GITHUB_NOT_FOUND` | 404 | "No repository by that name, or this deployment's token can't see it." |
| `GITHUB_RATE_LIMITED` | 403 | "GitHub is rate-limiting this token. Try again in a few minutes." |
| `GITHUB_ERROR` | any other non-2xx | pass the status through |
| `UNRECOGNIZED_RUNNER_LABEL` | classifier miss; include the labels in extensions | "This repo uses a runner label ci-cost doesn't know: `<label>`." |
| `UNMAPPED_RUNNER_CLASS` | catalog gap; include vendor + classes | "`<vendor>` has no entry for `<class>`, so it can't be priced against this repo." |
| `NO_RUNS` | zero runs sampled | "No Actions runs in the last N days. Nothing to price." |
| `INTERNAL` | anything else | generic |

## `index.ts`

- `graphql-yoga` mounted at `/graphql`, `landingPage: false`, `maskedErrors: false` — the error
  messages are the product.
- Serve `packages/web/dist` as static files from the same process, with SPA fallback to
  `index.html`. Normalize the path before joining so `..` cannot climb out of the web root.
- `/healthz` returns `200 {"status":"ok"}`. Both probes use it.
- CORS allowed only from `CORS_ORIGIN` (comma-separated) in development. In production one origin
  serves both, so there is no CORS branch.
- **Exit non-zero at boot if no `GITHUB_TOKEN` / `GH_TOKEN`.** A Pod that starts and then 500s
  every request looks healthy to Kubernetes and is harder to diagnose than one that never becomes
  ready.
- Handle `SIGTERM` and `SIGINT` by closing the listener so in-flight samples finish.

`.env.example` documents `GITHUB_TOKEN`, `PORT` (default 4000), `CORS_ORIGIN`.

## Do not

- Do not add mutations. Nothing here writes.
- Do not add auth or rate limiting per user in this task. Note it as a follow-up in the README.
- Do not enable `maskedErrors`.

## Done when

- [ ] GraphiQL at `/graphql` returns a complete estimate for a real repo
- [ ] `vendors` and `catalogVersion` resolve without a network call
- [ ] Every error code in the table is reachable, verified by hand
- [ ] Booting without a token exits non-zero with a readable message
- [ ] `/healthz` returns 200
