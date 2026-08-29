import { createYoga } from "graphql-yoga";
import { describe, expect, it } from "vitest";
import type { UsageProfile } from "@ci-cost/pricing";
import { createExecutableSchema } from "../src/schema.js";
import { createResolvers, type ResolverDependencies } from "../src/resolvers.js";

function testYoga(overrides: Partial<ResolverDependencies> = {}) {
  const schema = createExecutableSchema(createResolvers({ token: "fake-token", ...overrides }));
  return createYoga({ schema, landingPage: false, maskedErrors: false });
}

function emptyProfile(overrides: Partial<UsageProfile> = {}): UsageProfile {
  return {
    owner: "acme",
    repo: "widgets",
    window_days: 30,
    sampled_days: 30,
    measured_minutes: 0,
    extrapolation_factor: 1,
    sampled_run_count: 0,
    sampled_job_count: 0,
    max_runs_used: 200,
    max_runs_auto: true,
    repo_visibility: "public",
    window_possibly_truncated: false,
    estimated_runs_per_day: null,
    low_confidence: true,
    per_class_minutes_sampled: {},
    per_class_minutes_monthly: {},
    ...overrides,
  };
}

describe("GraphQL wiring end to end", () => {
  it("resolves catalogVersion and vendors with no repo argument, over a real HTTP round trip", async () => {
    const yoga = testYoga();
    const response = await yoga.fetch("http://localhost/graphql", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ query: "{ catalogVersion vendors { id needsVerification } }" }),
    });
    const body = await response.json();
    expect(response.status).toBe(200);
    expect(body.errors).toBeUndefined();
    expect(body.data.catalogVersion).toBeTruthy();
    expect(body.data.vendors.length).toBeGreaterThan(0);
  });

  it("surfaces INVALID_WINDOW as a GraphQL error extension over HTTP", async () => {
    const yoga = testYoga();
    const response = await yoga.fetch("http://localhost/graphql", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        query: "query($repo: String!, $w: Int) { estimate(repo: $repo, windowDays: $w) { catalogVersion } }",
        variables: { repo: "acme/widgets", w: 999 },
      }),
    });
    const body = await response.json();
    expect(body.errors?.[0]?.extensions?.code).toBe("INVALID_WINDOW");
  });

  it("surfaces NO_RUNS when the sampler returns an empty profile", async () => {
    const yoga = testYoga({ sampleUsage: async () => emptyProfile() });
    const response = await yoga.fetch("http://localhost/graphql", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        query: "query($repo: String!) { estimate(repo: $repo) { catalogVersion } }",
        variables: { repo: "acme/widgets" },
      }),
    });
    const body = await response.json();
    expect(body.errors?.[0]?.extensions?.code).toBe("NO_RUNS");
  });
});
