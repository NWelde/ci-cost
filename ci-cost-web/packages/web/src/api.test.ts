// Tests for packages/web/src/api.ts — the sole network boundary of the web
// client. Per plan/05-web-client.md ("api.ts"): a plain fetch POST to
// /graphql with { query, variables }, no client library, no cache, no codegen.
//
// api.ts does not exist yet. This file fixes its public contract so the
// eventual implementation has an unambiguous target. Running this file today
// must fail with a "Cannot find module './api.js'" style error, not a bug in
// the test itself.
//
// ------------------------------------------------------------------------
// Chosen public contract (implementation MUST match this exactly):
// ------------------------------------------------------------------------
// `fetchEstimate(repo: string, windowDays: number): Promise<Estimate>`
//
// - Issues exactly one `fetch("/graphql", { method: "POST", ... })` call.
// - Request headers include "content-type: application/json".
// - Request body is `JSON.stringify({ query, variables })` where
//   `variables` is `{ repo, windowDays }` (property names exactly as given —
//   these are the GraphQL variable names bound to `estimate(repo, windowDays)`
//   in packages/server/src/schema.ts).
// - On success (HTTP 2xx, GraphQL response `{ data: { estimate: Estimate } }`,
//   no `errors` key or an empty one): resolves with the `estimate` value,
//   unwrapped from the `data` envelope.
// - On a GraphQL error response (`{ errors: [...] }`, whether or not `data` is
//   also present): throws `EstimateError`, a named error class/subclass of
//   `Error`, with:
//     - `.code` === `errors[0].extensions.code`
//     - `.message` === `errors[0].message`
// - On an HTTP-level failure (`response.ok === false`, e.g. a 500 with a body
//   that isn't a well-formed GraphQL error payload): also throws
//   `EstimateError`, with `.code === "INTERNAL"` and a message describing the
//   HTTP failure (contract point: it must not throw a raw/untyped error or
//   let a JSON-parse exception escape uncaught).
// - Never lets a network exception mutate the request shape: the request is
//   sent once, with the exact repo/windowDays given, regardless of response.

import { afterEach, describe, expect, it, vi } from "vitest";
import { sampleEstimate } from "./test/fixtures.js";
import { EstimateError, fetchEstimate } from "./api.js";

function jsonResponse(body: unknown, init: { ok?: boolean; status?: number } = {}) {
  const ok = init.ok ?? true;
  const status = init.status ?? (ok ? 200 : 500);
  return {
    ok,
    status,
    json: () => Promise.resolve(body),
  } as Response;
}

describe("fetchEstimate — request shape", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("POSTs to /graphql with a JSON body containing repo and windowDays variables", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ data: { estimate: sampleEstimate } }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await fetchEstimate("nwelde/ci-cost", 30);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/graphql");
    expect(init.method).toBe("POST");

    const headers = new Headers(init.headers);
    expect(headers.get("content-type")).toMatch(/application\/json/);

    const body = JSON.parse(init.body as string);
    expect(body.variables).toEqual({ repo: "nwelde/ci-cost", windowDays: 30 });
    expect(typeof body.query).toBe("string");
    expect(body.query).toMatch(/estimate/);
  });

  it("resolves with the unwrapped estimate on success", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse({ data: { estimate: sampleEstimate } })),
    );

    const result = await fetchEstimate("nwelde/ci-cost", 30);
    expect(result).toEqual(sampleEstimate);
  });
});

describe("fetchEstimate — GraphQL error responses become typed errors", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("throws EstimateError with the code from errors[0].extensions.code", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({
          errors: [
            {
              message: "No Actions runs in the last 30 days. Nothing to price.",
              extensions: { code: "NO_RUNS" },
            },
          ],
        }),
      ),
    );

    await expect(fetchEstimate("nwelde/empty-repo", 30)).rejects.toMatchObject({
      code: "NO_RUNS",
      message: "No Actions runs in the last 30 days. Nothing to price.",
    });
    await expect(fetchEstimate("nwelde/empty-repo", 30)).rejects.toBeInstanceOf(EstimateError);
  });

  it("throws EstimateError with code GITHUB_NOT_FOUND for a 404-mapped GraphQL error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({
          errors: [
            {
              message: "No repository by that name, or this deployment's token can't see it.",
              extensions: { code: "GITHUB_NOT_FOUND" },
            },
          ],
        }),
      ),
    );

    await expect(fetchEstimate("nwelde/does-not-exist", 30)).rejects.toMatchObject({
      code: "GITHUB_NOT_FOUND",
    });
  });

  it("throws EstimateError with code INTERNAL on an HTTP-level failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({ message: "internal server error" }, { ok: false, status: 500 }),
      ),
    );

    await expect(fetchEstimate("nwelde/ci-cost", 30)).rejects.toBeInstanceOf(EstimateError);
    await expect(fetchEstimate("nwelde/ci-cost", 30)).rejects.toMatchObject({ code: "INTERNAL" });
  });
});
