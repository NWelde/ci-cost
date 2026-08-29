# ci-cost-web

A TypeScript GraphQL API and web client over the pricing logic in
[`nwelde/ci-cost`](https://github.com/nwelde/ci-cost) (Python). Enter a repository, see what its
measured GitHub Actions usage would cost across every vendor in the pricing catalog.

This is **not a rewrite of ci-cost.** It is a second interface over the same pricing mechanics —
same catalog snapshot, same runner-class vocabulary, same math — with the Python CLI as the
reference implementation. Where the two disagree about a number, the Python is right and the TS
has a bug. `scripts/crossvalidate.ts` (see "How it is verified" below) is what makes that claim
checkable rather than asserted.

Enter `owner/repo` and a window (7 / 30, or 90 days), and get back the repo's measured Actions
minutes, per runner class, priced against every vendor in the catalog — plus what each vendor's
own rate table would have charged for that same usage. A result with a short sample looks like
this:

![A result with a low-confidence bar](docs/screenshot-low-confidence.png)

That confidence bar — solid for the days actually observed, hatched for the days assumed to
extrapolate to a month — is the thing this project is actually about. See below.

## Why the caveats are in the UI

**No model is ever in the cost-computation path.** Every dollar figure here comes from a pure
function over a versioned rate table (`packages/pricing`, a straight port of the Python
reference). An LLM never touches a number in this codebase; if you're looking for where "AI"
enters, it doesn't.

**The measured/extrapolated split is rendered, not footnoted.** Only `measuredMinutes` is
observed — everything month-shaped is that number times `extrapolationFactor` (`30 /
sampledDays`). A tool that quietly multiplies a few hours of Tuesday-afternoon CI by 30 days and
presents the result as a monthly bill is making a claim it can't back up. So the factor travels
with every dollar figure it produced: the confidence bar under each total is solid for the
`1 / extrapolationFactor` share that's fact and hatched for the rest, and a sample under a week
drops the bar to 3px and mutes the total, because a number resting on two days of history reading
exactly as confident as one resting on thirty is the actual lie a plain total would tell.

**`isLikeForLike` matters more than the total.** A vendor can rank cheap on `totalMonthlyCost`
for two very different reasons: it's actually cheaper, or it can't run part of the workload (no
macOS runners, say) and so isn't being priced on the same thing. Every vendor row that excludes
minutes says so — `min/mo it can't run`, not a silently thinner total.

**`hasUnmodeledFees` matters more than the total, too.** Some vendors charge a fixed fee this
catalog can't state honestly (an annual license, a fee in a non-USD currency) — `baseMonthlyCost:
null`, never coerced to `0`. A vendor with `hasUnmodeledFees: true` is showing you a floor, not a
number, and the UI labels it `has a fixed fee not priced here` rather than let the floor read as
the total.

**Ordering is not ranking.** Vendors sort by `totalMonthlyCost` for stable output only — the two
flags above are exactly the two ways a total can be smaller than the vendor really is. Nothing in
this UI — no badge, no highlight, no "cheapest" label — asserts a recommendation `totalMonthlyCost`
alone can't support. Reading the sorted list as a ranking is the one interpretation the data
doesn't licence.

This is what separates the project from a pricing calculator: a calculator's job is to make a
number look confident. This one's job is to make you notice exactly how confident it's entitled to
be.

## How it is verified

Same catalog snapshot as the Python reference (`packages/pricing/data/pricing-catalog.json`,
byte-identical to `skills/ci-cost/references/pricing-catalog.json`), same runner-class vocabulary
(`packages/pricing/src/runnerClass.ts` is a straight port of the Python classifier), and the same
"an unmapped runner class throws" rule — the TS never guesses a vendor's rate for a class nobody's
confirmed it can run.

**Unit tests.** `npm test` runs 217 tests across `packages/pricing`, `packages/server`, and
`packages/web` (vitest). `npm run typecheck` runs `tsc --noEmit` across every workspace plus
`e2e/` and `scripts/` (which `tsx`/Playwright don't type-check at runtime, so they get their own
pass via `tsconfig.e2e.json`).

**Cross-validation against the Python CLI** (`npm run crossvalidate`, `scripts/crossvalidate.ts`)
is the check that makes "second interface, same mechanics" a checkable claim rather than an
assertion. For each target repo it runs the real `pull_github_data.py` → `build_comparison.py`
pipeline, feeds the same `usage-profile.json` into `@ci-cost/pricing`'s `buildComparison`, and
diffs every vendor's `total_monthly_cost`, `usage_monthly_cost`, `is_like_for_like`,
`has_unmodeled_fees`, and every line item's `monthly_cost` — plus a separate check that
`sampleCiUsageFromGitHub`'s `per_class_minutes_sampled` agrees with the Python sampler's, run
against the same repo and window within seconds of each other. It defaults to three repos chosen
to cover the cases that matter: `nwelde/ci-cost` (public, single runner class), `actions/checkout`
(public, a Linux + macOS + Windows matrix), and `Signal-K/tickets-please` (private). **Zero
mismatches across all three**, as of this writing.

(`vitejs/vite`, the repo the original plan named for multi-class coverage, turned out to use an
`ubuntu-slim` runner label the classifier doesn't recognize — which fails loudly by design rather
than silently mispricing it, so it can't stand as a crossvalidation target. `actions/checkout`
gives the same Linux/macOS/Windows spread without that gap.)

**Playwright, two tiers.** `npm run test:e2e` runs the deterministic suite: `ui.spec.ts` (idle
state, the happy path, the confidence bar's width math — the bar's solid/hatched ratio is asserted
against `1 / extrapolationFactor` to within 1%, and that assertion was verified to actually fail by
inverting the split on purpose and reverting it — arithmetic consistency between line-item costs
and the displayed total, and every render rule in between), `errors.spec.ts` (every
`extensions.code` from the GraphQL API's error table, plus a regression test that a nonsense
server message can't leak into the UI because the client renders copy from the typed `code` and
`extensions`, never from `message`), and `a11y.spec.ts` (`@axe-core/playwright` at `wcag2a`/
`wcag2aa`, a keyboard-only pass, reduced-motion, and a 360px viewport check). All of it runs
against the *built* client served by the *built* server on one origin — the same path a deployed
container serves — never the Vite dev server. 70 tests, zero flakes across three consecutive runs
on both a 1280×800 and a 360×740 viewport project.

`npm run test:e2e:live` (tagged `@live`, skipped automatically without a `GITHUB_TOKEN`) hits the
real server and real GitHub: health and schema checks that don't touch GitHub, a live estimate
against `nwelde/ci-cost` with invariant assertions (never a specific dollar figure — the sampled
window moves hour to hour), multi-class coverage against `actions/checkout`, the `NO_RUNS` path
against a repo with zero Actions runs, and — the browser-level version of the crossvalidation
above — a direct comparison of every number the UI displays against the same query issued straight
at `/graphql`, to catch the client quietly growing arithmetic of its own.

Two accessibility/design gaps surfaced by writing this suite, and fixed rather than worked around:
the window `<select>` had no accessible name (axe caught it), and the low-confidence marker
`ConfidenceBar` sets (`data-low-confidence="true"`) had nothing downstream reading it, so the
"total renders muted under low confidence" rule from the design plan was never actually wired to
CSS. Both are one-line fixes; see the git history for this task.

## Deployment

`Dockerfile` is a two-stage build (`node:22-alpine` builder → `node:22-alpine` runtime), building
the workspaces in dependency order (`pricing` → `server` → `web`), running as the image's
non-root `node` user, serving both `/graphql` and the built client from one process on `:4000`.
`deploy/verify-local.sh` builds the image, runs it with a dummy token, and asserts `/healthz`,
`/`, and `POST /graphql` all behave, plus that the container isn't running as root — the
executable version of task 06's "done when" list, since there's no unit-test framework for a
Dockerfile.

`deploy/*.yaml` are Kubernetes manifests for a GKE Autopilot deployment: 2 replicas behind a
`ClusterIP` service, `readinessProbe`/`livenessProbe` on `/healthz`, a `ManagedCertificate` +
Ingress for HTTPS, an `HorizontalPodAutoscaler` at 2–5 replicas / 70% CPU, and a
`secret.example.yaml` template — the real token never enters git.

**Honest state as of this task:** this session had no `docker` group membership (`docker build`
returns "permission denied while trying to connect to the docker API") and no `gcloud`/`kubectl`
on `PATH`, so neither the local container verification nor an actual GKE deployment could be run
from here. The Dockerfile and manifests are written and reviewed against task 06's spec, but
**there is no live public HTTPS URL from this session** — that's the one item on the verification
task's acceptance checklist that isn't met. Running `bash deploy/verify-local.sh` locally (with
Docker access) and then the `gcloud`/`kubectl` sequence in `plan/06-deployment.md` is what's left.

**Known limitation, stated rather than hidden:** replicas don't share the profile cache
(`packages/server/src/cache.ts` is in-process, per-pod), so the cache miss rate scales with
replica count. That's an accepted trade for a stateless deployment, not an oversight — see
"Follow-ups" below for the shared-cache-tier alternative.

## Follow-ups not built here

Listed so the gap is a decision, not a surprise:

- per-user rate limiting on `/graphql`
- a shared cache tier so replicas don't each sample the same repo independently
- streaming progress during a long sample (there's no honest percentage to show for one GraphQL
  request — see `App.tsx`'s "Sampling run history…" copy — but a longer-running sample could still
  report *something* incremental)
- a `runner-label-aliases` input for repos with custom runner labels (the Python CLI has one;
  this port doesn't yet)
