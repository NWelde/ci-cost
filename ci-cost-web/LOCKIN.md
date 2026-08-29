# lockin — 06: deployment, Docker and GKE

**Behavior:** when the ci-cost-web app is containerized per `plan/06-deployment.md`, running
`docker build` then `docker run` locally serves both the GraphQL API at `/graphql` and the built
web client at `/` from one non-root container on port 4000 — without needing a live GKE cluster to
prove it.

Built on branch `integrate/ci-cost-web`, in the worktree at
`.claude/worktrees/packages-pricing/ci-cost-web` (same location as task 05 — see task 05's note in
git history on why this worktree, not the `master` checkout, is where the real `packages/` tree
lives).

## Files changed

- `deploy/verify-local.sh` — new, written first, before any implementation. There is no unit-test
  framework applicable to a Dockerfile or K8s manifests, so this script is the test for this task:
  it builds the image, runs it with a dummy `GITHUB_TOKEN`, and asserts `/healthz` returns 200
  within 30s, `GET /` returns the built web client's HTML, `POST /graphql` with
  `{ catalogVersion vendors { id } }` returns well-formed JSON with data and no errors, and the
  container's user is not uid 0. Committed red (no `Dockerfile` existed yet) before the Dockerfile
  was written, confirmed green after.
- `Dockerfile` — new. Two stages. **Builder** (`node:22-alpine`): copies the three workspace
  `package.json` files plus the lockfile first so `npm ci` layer-caches independently of source
  changes, then copies `packages/` and runs the build in the plan's stated order — pricing, then
  server, then web. **Runtime** (`node:22-alpine`): copies only the three `package.json` files and
  runs `npm ci --omit=dev` (a second, separate install — dev dependencies never enter this layer),
  then copies `dist/` for all three packages plus `packages/pricing/data` from the builder stage.
  Runs as the built-in non-root `node` user (uid 1000) after `chown -R node:node /app`. `EXPOSE
  4000`, `CMD ["node", "packages/server/dist/index.js"]`.
- `.dockerignore` — new. `node_modules`, `dist`, `.git`, `.env`(`.*`), `*.md`, plus `.github`,
  `plan`, `deploy`, `.claude`, and `coverage` — none of the build stages need any of those, and
  keeping them out of the build context keeps `docker build` fast.
- `deploy/deployment.yaml` — new. 2 replicas, `readinessProbe`/`livenessProbe` on `/healthz`,
  requests `100m`/`128Mi`, limits `500m`/`512Mi`, `GITHUB_TOKEN` from `secretKeyRef`,
  `terminationGracePeriodSeconds: 30`, pod-level `securityContext.runAsNonRoot: true` plus a
  container-level `securityContext` dropping all capabilities.
- `deploy/service.yaml` — new. `ClusterIP`, port 80 → 4000.
- `deploy/ingress.yaml` — new. GKE ingress with `networking.gke.io/managed-certificates` pointed
  at the cert below.
- `deploy/managed-cert.yaml` — new. `ManagedCertificate` with a placeholder domain — the plan calls
  for a real public domain, which doesn't exist yet for this project; the placeholder is marked
  with a comment so it can't be applied by accident without editing it first.
- `deploy/hpa.yaml` — new. 2–5 replicas at 70% CPU.
- `deploy/secret.example.yaml` — new. Template only, with a comment steering toward the imperative
  `kubectl create secret generic ... --from-literal` command from the plan instead of applying this
  file directly (which would put `REPLACE_ME` in the cluster).

## How the pieces connect

`docker build` runs the builder stage's `npm ci` + three-package build, then the runtime stage's
own `npm ci --omit=dev` against the same lockfile (so runtime `node_modules` never includes
dev-only packages like `vitest` or `typescript`), then copies only compiled output across the
stage boundary. The server's own code (`packages/server/src/index.ts`) defaults `WEB_ROOT` to a
path relative to `process.cwd()` that assumes running from `packages/server/`; since the container
runs `node packages/server/dist/index.js` from `/app`, that default would resolve outside the
image entirely, so the Dockerfile sets `WEB_ROOT=/app/packages/web/dist` explicitly as an `ENV`.
One process serves `/healthz`, `/graphql`, and static files for everything else, matching the
manifests' single-container, single-port model — `service.yaml` forwards port 80 to the container's
4000, and `ingress.yaml`/`managed-cert.yaml` sit in front of that for HTTPS.

## What was deliberately left out

- **No live GKE cluster exists to apply these manifests against.** The Done-when items that
  require one — `kubectl get pods` showing both replicas Ready, the managed certificate reaching
  `Active`, deleting a pod not dropping an in-flight request — are unverified this session, the
  same honest gap task 05 documented for its browser-level checks. The manifests are written to
  the plan's spec and are structurally valid YAML, but nobody has run `gcloud container clusters
  create-auto` against them.
- **The fallback (Cloud Run) from the plan is not scripted or attempted.** It's a one-line
  `gcloud run deploy` per the plan text; not worth building tooling around until the GKE path is
  actually tried and found wanting.
- **The cache-sharing limitation the plan calls out is real and inherited as-is**: replicas don't
  share the profile cache, so cache miss rate scales with replica count. This is a plan-level
  accepted trade, not something task 06 was asked to fix.
- No CI workflow was added to build/push the image automatically — the plan's "Files to create"
  list doesn't ask for one, and it's a natural follow-up rather than part of this slice.

## Tests

`deploy/verify-local.sh` written first by a Sonnet subagent, confirmed red (`docker build failed:
... no such file or directory` for the missing `Dockerfile` — the correct reason, not an unrelated
script bug) before any implementation existed, committed in that red state.

After writing the Dockerfile and `.dockerignore`, my own shell and a subagent both hit `permission
denied while trying to connect to the docker API at unix:///var/run/docker.sock` — this machine's
`nathan` user isn't in the `docker` group and passwordless `sudo` isn't configured, so nothing in
this session could reach the daemon. Nathan ran the script himself with `sudo bash
deploy/verify-local.sh` in his own terminal.

**Result — `== PASS ==`:**
- docker build succeeded
- container started and stayed running
- `/healthz` returned 200 within 30s
- `GET /` returned 200 with HTML from the built web client
- `POST /graphql` returned well-formed JSON with data (`catalogVersion=0.3.0 vendors=8`)
- container runs as non-root uid (`uid=1000`)

No repo-wide `npm test`/`npm run typecheck` re-run for this task — no application code changed,
only deployment config, and task 05's numbers (173 tests, clean typecheck) still stand untouched.
