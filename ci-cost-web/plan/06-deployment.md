# 06 — Deployment: Docker and GKE

## Goal

One container serving both the API and the client, running on GKE behind a managed certificate.

Budget two days, not one. This estimate assumes the ingress and the managed cert come up clean;
if you have not done a GKE ingress before, they will not.

## Prerequisites

Tasks 03 and 05. `npm run build` produces `packages/server/dist` and `packages/web/dist`.

## Files to create

```
Dockerfile
.dockerignore
deploy/deployment.yaml
deploy/service.yaml
deploy/ingress.yaml
deploy/managed-cert.yaml
deploy/secret.example.yaml
deploy/hpa.yaml
```

## Dockerfile

Multi-stage:

1. **Builder** — `node:22-alpine`. `npm ci`, then build in workspace order: `pricing` → `server`
   → `web`. Order matters; `server` imports `pricing`'s types.
2. **Runtime** — `node:22-alpine`. Copy `packages/*/dist`, `packages/pricing/data`, and a pruned
   `node_modules` (`npm ci --omit=dev`). Run as a non-root user. `EXPOSE 4000`.
   `CMD ["node", "packages/server/dist/index.js"]`.

`.dockerignore`: `node_modules`, `dist`, `.git`, `.env`, `*.md`.

Verify the image locally before pushing: `docker run -e GITHUB_TOKEN=... -p 4000:4000` must serve
both `/graphql` and the client at `/`.

## Manifests

| File | Contents |
|---|---|
| `deployment.yaml` | 2 replicas. `readinessProbe` and `livenessProbe` on `/healthz`. Requests `100m` / `128Mi`, limits `500m` / `512Mi`. `GITHUB_TOKEN` from a Secret via `secretKeyRef`. `terminationGracePeriodSeconds: 30`. Non-root `securityContext`. |
| `service.yaml` | `ClusterIP`, port 80 → 4000 |
| `ingress.yaml` | GKE ingress with the `networking.gke.io/managed-certificates` annotation |
| `managed-cert.yaml` | `ManagedCertificate` for the domain |
| `secret.example.yaml` | Template only. The real token never enters git. |
| `hpa.yaml` | 2–5 replicas at 70% CPU |

## GKE steps

```bash
gcloud container clusters create-auto ci-cost --region us-central1
kubectl create secret generic ci-cost-github --from-literal=token=<token>
docker build -t gcr.io/PROJECT/ci-cost-web:v1 .
docker push gcr.io/PROJECT/ci-cost-web:v1
kubectl apply -f deploy/
kubectl get managedcertificate   # wait for Active before testing HTTPS
```

Autopilot rather than Standard: no node pool management, and the resource requests above are
exactly what Autopilot bills on.

## Known honest limitation

Replicas do not share the profile cache, so the cache miss rate scales with replica count. That
is an accepted trade for a stateless deployment. **Say so in the README.** Stating a limitation
is better than pretending it is free, and it is the kind of thing a reviewer notices either way.

## Fallback

If day 7 arrives and the ingress is still not resolving, deploy the same image to Cloud Run:

```bash
gcloud run deploy ci-cost-web --image gcr.io/PROJECT/ci-cost-web:v1 \
  --set-secrets GITHUB_TOKEN=ci-cost-github:latest --allow-unauthenticated
```

Keep the manifests in the repo either way — they are readable evidence of the K8s work even if
the live deployment is on Cloud Run.

## Done when

- [ ] `docker run` locally serves `/` and `/graphql` and returns a real estimate
- [ ] The image runs as a non-root user
- [ ] `kubectl get pods` shows both replicas Ready
- [ ] The managed certificate reaches `Active` and the public URL serves HTTPS
- [ ] Deleting a pod does not drop an in-flight request
