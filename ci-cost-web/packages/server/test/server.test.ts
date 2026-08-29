import { createYoga } from "graphql-yoga";
import { describe, expect, it } from "vitest";
import { createExecutableSchema } from "../src/schema.js";
import { createResolvers } from "../src/resolvers.js";

function testYoga() {
  const schema = createExecutableSchema(createResolvers({ token: "fake-token" }));
  return createYoga({ schema, landingPage: false, maskedErrors: false });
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
    const yoga = testYoga();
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
