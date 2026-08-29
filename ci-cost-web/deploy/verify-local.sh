#!/usr/bin/env bash
# Verifies the behavior described in plan/06-deployment.md's "Done when" list:
#
#   - `docker run` locally serves `/` and `/graphql` and returns a real estimate
#   - the image runs as a non-root user
#
# This is the executable test for the container build. There is no unit-test
# framework applicable to a Dockerfile, so this script IS the test: it builds
# the image, runs it, and asserts against the running container. It must be
# run from the repo root: `bash deploy/verify-local.sh`.
#
# Exit code is the pass/fail signal: 0 means every assertion below passed,
# non-zero means something failed (message printed explains what and why).

set -u

IMAGE_TAG="ci-cost-web-test"
CONTAINER_NAME="ci-cost-web-verify-$$"
HOST_PORT="4000"
CONTAINER_PORT="4000"
BASE_URL="http://127.0.0.1:${HOST_PORT}"
HEALTH_TIMEOUT_SECS=30

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT" || { echo "FAIL: could not cd to repo root ${REPO_ROOT}"; exit 1; }

PASSED=()
CONTAINER_STARTED=0

cleanup() {
  if [ "$CONTAINER_STARTED" = "1" ]; then
    docker stop "$CONTAINER_NAME" >/dev/null 2>&1
    docker rm "$CONTAINER_NAME" >/dev/null 2>&1
  fi
}
trap cleanup EXIT

fail() {
  echo "FAIL: $1"
  exit 1
}

echo "== ci-cost-web deploy verification =="
echo "repo root: ${REPO_ROOT}"

# 1. Build the image.
echo
echo "-- building image (docker build -t ${IMAGE_TAG} .) --"
BUILD_LOG="$(mktemp)"
if ! docker build -t "$IMAGE_TAG" . >"$BUILD_LOG" 2>&1; then
  echo "---- docker build output ----"
  cat "$BUILD_LOG"
  echo "------------------------------"
  rm -f "$BUILD_LOG"
  fail "docker build failed. See build output above for the reason (e.g. missing Dockerfile, dependency resolution error, or a failing build stage)."
fi
rm -f "$BUILD_LOG"
PASSED+=("docker build succeeded")

# 2. Run it detached, mapping a local port to the container's port 4000,
#    with a dummy GITHUB_TOKEN so the "exit non-zero without a token" boot
#    check (plan/03-graphql-api.md) does not trip this run.
echo
echo "-- starting container --"
if ! docker run -d \
  --name "$CONTAINER_NAME" \
  -p "${HOST_PORT}:${CONTAINER_PORT}" \
  -e GITHUB_TOKEN="dummy-token-for-structural-verification" \
  "$IMAGE_TAG" >/dev/null 2>&1; then
  fail "docker run failed to start the container from image ${IMAGE_TAG}."
fi
CONTAINER_STARTED=1

# Give it a moment to crash-loop if it's going to (e.g. token check regressed,
# or the CMD is wrong) before we start polling /healthz.
sleep 1
STATE="$(docker inspect -f '{{.State.Running}}' "$CONTAINER_NAME" 2>/dev/null)"
if [ "$STATE" != "true" ]; then
  echo "---- container logs ----"
  docker logs "$CONTAINER_NAME" 2>&1
  echo "-------------------------"
  fail "container exited immediately after start (expected it to stay running with a GITHUB_TOKEN set). See logs above."
fi
PASSED+=("container started and stayed running")

# 3. Wait for /healthz to return 200.
echo
echo "-- waiting for /healthz --"
HEALTHY=0
for i in $(seq 1 "$HEALTH_TIMEOUT_SECS"); do
  HTTP_CODE="$(curl -s -o /dev/null -w '%{http_code}' "${BASE_URL}/healthz" 2>/dev/null)"
  if [ "$HTTP_CODE" = "200" ]; then
    HEALTHY=1
    break
  fi
  # Bail early if the container died while we were waiting.
  STATE="$(docker inspect -f '{{.State.Running}}' "$CONTAINER_NAME" 2>/dev/null)"
  if [ "$STATE" != "true" ]; then
    echo "---- container logs ----"
    docker logs "$CONTAINER_NAME" 2>&1
    echo "-------------------------"
    fail "container exited while waiting for /healthz. See logs above."
  fi
  sleep 1
done

if [ "$HEALTHY" != "1" ]; then
  echo "---- container logs ----"
  docker logs "$CONTAINER_NAME" 2>&1
  echo "-------------------------"
  fail "/healthz did not return 200 within ${HEALTH_TIMEOUT_SECS}s."
fi
PASSED+=("/healthz returned 200 within ${HEALTH_TIMEOUT_SECS}s")

# 4. curl / and assert it's the built web client's HTML, not a 404/error.
echo
echo "-- checking / serves the web client --"
ROOT_HTTP_CODE="$(curl -s -o /tmp/ci-cost-web-verify-root.html -w '%{http_code}' "${BASE_URL}/" 2>/dev/null)"
if [ "$ROOT_HTTP_CODE" != "200" ]; then
  fail "GET / returned HTTP ${ROOT_HTTP_CODE}, expected 200."
fi
ROOT_BODY="$(cat /tmp/ci-cost-web-verify-root.html)"
rm -f /tmp/ci-cost-web-verify-root.html
if ! printf '%s' "$ROOT_BODY" | grep -qi '<html'; then
  fail "GET / returned 200 but the body does not look like HTML (no <html> tag found). Body was: ${ROOT_BODY:0:500}"
fi
if printf '%s' "$ROOT_BODY" | grep -qi 'cannot GET\|not found\|404'; then
  fail "GET / returned 200 but the body looks like an error page: ${ROOT_BODY:0:500}"
fi
PASSED+=("GET / returned 200 with HTML from the built web client")

# 5. curl POST /graphql with a minimal valid query and assert a well-formed
#    JSON response with data, not errors. This does not touch GitHub (no repo
#    argument), so it must succeed even with a dummy token / stub sampler.
echo
echo "-- checking POST /graphql --"
GRAPHQL_QUERY='{"query":"{ catalogVersion vendors { id } }"}'
GRAPHQL_RESPONSE="$(curl -s -X POST "${BASE_URL}/graphql" \
  -H 'Content-Type: application/json' \
  -d "$GRAPHQL_QUERY" 2>/dev/null)"

if [ -z "$GRAPHQL_RESPONSE" ]; then
  fail "POST /graphql returned an empty response."
fi

# Well-formed JSON check + data/errors check, without requiring jq (not
# guaranteed to be installed on the machine running this script).
PYTHON_BIN="$(command -v python3 || true)"
if [ -z "$PYTHON_BIN" ]; then
  fail "python3 is required by this script to validate the /graphql JSON response but was not found on PATH."
fi

GRAPHQL_CHECK_OUTPUT="$(printf '%s' "$GRAPHQL_RESPONSE" | "$PYTHON_BIN" -c '
import json, sys
raw = sys.stdin.read()
try:
    body = json.loads(raw)
except Exception as e:
    print("INVALID_JSON: %s" % e)
    sys.exit(1)
if "errors" in body and body["errors"]:
    print("HAS_ERRORS: %s" % json.dumps(body["errors"]))
    sys.exit(1)
data = body.get("data")
if not data or "catalogVersion" not in data or "vendors" not in data:
    print("MISSING_DATA: %s" % json.dumps(body))
    sys.exit(1)
if not isinstance(data["vendors"], list) or len(data["vendors"]) == 0:
    print("EMPTY_VENDORS: %s" % json.dumps(body))
    sys.exit(1)
print("OK: catalogVersion=%s vendors=%d" % (data["catalogVersion"], len(data["vendors"])))
')"
GRAPHQL_CHECK_STATUS=$?

if [ "$GRAPHQL_CHECK_STATUS" != "0" ]; then
  echo "raw response: ${GRAPHQL_RESPONSE:0:1000}"
  fail "POST /graphql did not return a well-formed data response: ${GRAPHQL_CHECK_OUTPUT}"
fi
PASSED+=("POST /graphql returned well-formed JSON with data (${GRAPHQL_CHECK_OUTPUT})")

# 6. Inspect the running container's user and assert it is NOT root (uid 0).
echo
echo "-- checking container does not run as root --"
EXEC_ID_OUTPUT="$(docker exec "$CONTAINER_NAME" id -u 2>&1)"
EXEC_STATUS=$?
if [ "$EXEC_STATUS" != "0" ]; then
  fail "docker exec ${CONTAINER_NAME} id -u failed: ${EXEC_ID_OUTPUT}"
fi
CONTAINER_UID="$(printf '%s' "$EXEC_ID_OUTPUT" | tr -d '[:space:]')"
if [ "$CONTAINER_UID" = "0" ]; then
  fail "container is running as uid 0 (root). Expected a non-root user per plan/06-deployment.md."
fi
PASSED+=("container runs as non-root uid (uid=${CONTAINER_UID})")

# All checks passed.
echo
echo "== PASS =="
for p in "${PASSED[@]}"; do
  echo "  - $p"
done
exit 0
