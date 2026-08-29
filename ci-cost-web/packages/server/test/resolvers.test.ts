import { GraphQLError } from "graphql";
import { describe, expect, it, vi } from "vitest";
import {
  UnmappedRunnerClassError,
  UnrecognizedRunnerLabelError,
} from "@ci-cost/pricing";
import {
  GitHubApiError,
  InvalidRepoArgumentError,
} from "../src/sampler.js";
import {
  createResolvers,
  mapErrorToGraphQLError,
  toCamelUsageProfile,
  toCamelVendorEstimate,
  toRunnerClassMinutesList,
  validateWindowDays,
} from "../src/resolvers.js";

function usageProfile(overrides: Partial<Parameters<typeof toCamelUsageProfile>[0]> = {}) {
  return {
    owner: "acme",
    repo: "widgets",
    repo_visibility: "private" as const,
    window_days: 30,
    sampled_days: 30,
    measured_minutes: 1000,
    extrapolation_factor: 1,
    sampled_run_count: 5,
    sampled_job_count: 10,
    max_runs_used: 200,
    max_runs_auto: true,
    window_possibly_truncated: false,
    estimated_runs_per_day: 5,
    low_confidence: false,
    per_class_minutes_sampled: { "linux-x64-default": 1000 },
    per_class_minutes_monthly: { "linux-x64-default": 1000 },
    ...overrides,
  };
}

function vendorResult(overrides: Partial<Parameters<typeof toCamelVendorEstimate>[0]> = {}) {
  return {
    vendor: "github-actions",
    pricing_model: "per_minute_by_runner_class" as const,
    plan_tier: "Team",
    snapshot_date: "2026-01-01",
    base_monthly_cost: 0,
    line_items: [],
    excluded_line_items: [],
    usage_monthly_cost: 6,
    total_monthly_cost: 6,
    has_unmodeled_fees: false,
    excluded_monthly_minutes: 0,
    is_like_for_like: true,
    ...overrides,
  };
}

function vendorEntry(overrides: Partial<Parameters<typeof toCamelVendorEstimate>[1]> = {}) {
  return {
    pricing_model: "per_minute_by_runner_class" as const,
    plan_tier: "Team",
    source_url: "https://example.com",
    snapshot_date: "2026-01-01",
    base_monthly_cost: 0,
    rates: {},
    ...overrides,
  };
}

describe("validateWindowDays", () => {
  it("accepts values in [1, 90]", () => {
    expect(validateWindowDays(1)).toBe(1);
    expect(validateWindowDays(90)).toBe(90);
    expect(validateWindowDays(30)).toBe(30);
  });

  it("rejects 0, negative, and values above 90", () => {
    for (const bad of [0, -1, 91, 365]) {
      expect(() => validateWindowDays(bad)).toThrow(GraphQLError);
    }
  });

  it("tags the error with INVALID_WINDOW", () => {
    try {
      validateWindowDays(91);
      throw new Error("should have thrown");
    } catch (err) {
      expect(err).toBeInstanceOf(GraphQLError);
      expect((err as GraphQLError).extensions.code).toBe("INVALID_WINDOW");
    }
  });
});

describe("toRunnerClassMinutesList", () => {
  it("converts a minutes record to a sorted list", () => {
    const list = toRunnerClassMinutesList({ "windows-x64": 10, "linux-x64-default": 5 });
    expect(list).toEqual([
      { runnerClass: "linux-x64-default", minutes: 5 },
      { runnerClass: "windows-x64", minutes: 10 },
    ]);
  });

  it("returns an empty list for an empty record", () => {
    expect(toRunnerClassMinutesList({})).toEqual([]);
  });
});

describe("toCamelUsageProfile", () => {
  it("renames every field to camelCase and maps minute records to lists", () => {
    const camel = toCamelUsageProfile(usageProfile());
    expect(camel.repoVisibility).toBe("private");
    expect(camel.windowDays).toBe(30);
    expect(camel.measuredMinutes).toBe(1000);
    expect(camel.perClassMinutesMonthly).toEqual([
      { runnerClass: "linux-x64-default", minutes: 1000 },
    ]);
  });

  it("maps an undefined extrapolationFactor to null explicitly", () => {
    const camel = toCamelUsageProfile(usageProfile({ extrapolation_factor: null }));
    expect(camel.extrapolationFactor).toBeNull();
  });
});

describe("toCamelVendorEstimate", () => {
  it("renames fields and defaults optional fields to null", () => {
    const camel = toCamelVendorEstimate(vendorResult(), vendorEntry());
    expect(camel.planTier).toBe("Team");
    expect(camel.baseCostNote).toBeNull();
    expect(camel.totalMonthlyCost).toBe(6);
    expect(camel.sourceUrl).toBe("https://example.com");
    expect(camel.needsVerification).toBe(false);
  });

  it("preserves a null baseMonthlyCost rather than coercing it to 0", () => {
    const camel = toCamelVendorEstimate(vendorResult({ base_monthly_cost: null }), vendorEntry());
    expect(camel.baseMonthlyCost).toBeNull();
  });

  it("derives needsVerification from the catalog vendor entry's issue list", () => {
    const camel = toCamelVendorEstimate(
      vendorResult(),
      vendorEntry({ needs_verification: [{ runner_class: "macos", issue: "beta" }] }),
    );
    expect(camel.needsVerification).toBe(true);
  });
});

describe("mapErrorToGraphQLError", () => {
  it("maps InvalidRepoArgumentError to INVALID_REPO", () => {
    const mapped = mapErrorToGraphQLError(new InvalidRepoArgumentError("bad"));
    expect(mapped.extensions.code).toBe("INVALID_REPO");
  });

  it("maps a 404 GitHubApiError to GITHUB_NOT_FOUND", () => {
    const mapped = mapErrorToGraphQLError(new GitHubApiError(404, "not found"));
    expect(mapped.extensions.code).toBe("GITHUB_NOT_FOUND");
  });

  it("maps a 403 GitHubApiError to GITHUB_RATE_LIMITED", () => {
    const mapped = mapErrorToGraphQLError(new GitHubApiError(403, "forbidden"));
    expect(mapped.extensions.code).toBe("GITHUB_RATE_LIMITED");
  });

  it("maps any other GitHubApiError status to GITHUB_ERROR and passes the status through", () => {
    const mapped = mapErrorToGraphQLError(new GitHubApiError(500, "boom"));
    expect(mapped.extensions.code).toBe("GITHUB_ERROR");
    expect(mapped.extensions.status).toBe(500);
  });

  it("maps UnrecognizedRunnerLabelError to UNRECOGNIZED_RUNNER_LABEL with the labels", () => {
    const mapped = mapErrorToGraphQLError(new UnrecognizedRunnerLabelError(["weird-label"]));
    expect(mapped.extensions.code).toBe("UNRECOGNIZED_RUNNER_LABEL");
    expect(mapped.extensions.labels).toEqual(["weird-label"]);
  });

  it("maps UnmappedRunnerClassError to UNMAPPED_RUNNER_CLASS with vendor and classes", () => {
    const mapped = mapErrorToGraphQLError(
      new UnmappedRunnerClassError(new Set(["macos-16-core"]), "starsling"),
    );
    expect(mapped.extensions.code).toBe("UNMAPPED_RUNNER_CLASS");
    expect(mapped.extensions.vendor).toBe("starsling");
    expect(mapped.extensions.runnerClasses).toEqual(["macos-16-core"]);
  });

  it("maps an unrecognized error to INTERNAL", () => {
    const mapped = mapErrorToGraphQLError(new Error("mystery"));
    expect(mapped.extensions.code).toBe("INTERNAL");
  });

  it("passes an existing GraphQLError through unchanged", () => {
    const original = new GraphQLError("already mapped", { extensions: { code: "INVALID_WINDOW" } });
    expect(mapErrorToGraphQLError(original)).toBe(original);
  });
});

describe("createResolvers", () => {
  it("Query.vendors lists every catalog vendor with needsVerification derived from the issue list", () => {
    const resolvers = createResolvers({
      token: "t",
      loadCatalog: () => ({
        catalog_version: "1",
        disclaimer: "d",
        vendors: {
          a: {
            pricing_model: "per_minute_by_runner_class",
            plan_tier: "Team",
            source_url: "https://a.example",
            snapshot_date: "2026-01-01",
            base_monthly_cost: 0,
            rates: {},
            needs_verification: [{ runner_class: "macos", issue: "beta" }],
          },
        },
      }),
      sampleUsage: vi.fn(),
      buildComparisonFn: vi.fn(),
    });
    const vendors = resolvers.Query.vendors();
    expect(vendors).toEqual([
      {
        id: "a",
        pricingModel: "per_minute_by_runner_class",
        planTier: "Team",
        sourceUrl: "https://a.example",
        snapshotDate: "2026-01-01",
        needsVerification: true,
      },
    ]);
  });

  it("Query.catalogVersion resolves from the catalog without a network call", () => {
    const loadCatalog = vi.fn(() => ({ catalog_version: "1.2.3", disclaimer: "d", vendors: {} }));
    const resolvers = createResolvers({
      token: "t",
      loadCatalog,
      sampleUsage: vi.fn(),
      buildComparisonFn: vi.fn(),
    });
    expect(resolvers.Query.catalogVersion()).toBe("1.2.3");
  });

  it("Query.estimate rejects a window outside [1, 90] before sampling", async () => {
    const sampleUsage = vi.fn();
    const resolvers = createResolvers({
      token: "t",
      loadCatalog: vi.fn(),
      sampleUsage,
      buildComparisonFn: vi.fn(),
    });
    await expect(
      resolvers.Query.estimate(null, { repo: "acme/widgets", windowDays: 91 }),
    ).rejects.toMatchObject({ extensions: { code: "INVALID_WINDOW" } });
    expect(sampleUsage).not.toHaveBeenCalled();
  });

  it("Query.estimate throws NO_RUNS when the sample has zero runs", async () => {
    const resolvers = createResolvers({
      token: "t",
      loadCatalog: vi.fn(),
      sampleUsage: vi.fn().mockResolvedValue(usageProfile({ sampled_run_count: 0 })),
      buildComparisonFn: vi.fn(),
    });
    await expect(
      resolvers.Query.estimate(null, { repo: "acme/widgets", windowDays: 30 }),
    ).rejects.toMatchObject({ extensions: { code: "NO_RUNS" } });
  });

  it("Query.estimate samples, prices, and renames the result to camelCase", async () => {
    const profile = usageProfile();
    const comparison = {
      catalog_version: "1",
      catalog_disclaimer: "d",
      vendors: [vendorResult()],
    };
    const resolvers = createResolvers({
      token: "t",
      loadCatalog: vi.fn(() => ({
        catalog_version: "1",
        disclaimer: "d",
        vendors: { "github-actions": vendorEntry() },
      })),
      sampleUsage: vi.fn().mockResolvedValue(profile),
      buildComparisonFn: vi.fn().mockReturnValue(comparison),
    });
    const estimate = await resolvers.Query.estimate(null, { repo: "acme/widgets", windowDays: 30 });
    expect(estimate.catalogVersion).toBe("1");
    expect(estimate.usageProfile.measuredMinutes).toBe(1000);
    expect(estimate.vendors[0]?.vendor).toBe("github-actions");
  });

  it("Query.estimate maps a thrown error through mapErrorToGraphQLError", async () => {
    const resolvers = createResolvers({
      token: "t",
      loadCatalog: vi.fn(),
      sampleUsage: vi.fn().mockRejectedValue(new GitHubApiError(404, "nope")),
      buildComparisonFn: vi.fn(),
    });
    await expect(
      resolvers.Query.estimate(null, { repo: "acme/widgets", windowDays: 30 }),
    ).rejects.toMatchObject({ extensions: { code: "GITHUB_NOT_FOUND" } });
  });

  it("Query.estimate caches the sampled profile, so two concurrent requests for the same repo/window produce one sample", async () => {
    const profile = usageProfile();
    let resolveSample!: (value: typeof profile) => void;
    const sampleUsage = vi.fn(() => new Promise<typeof profile>((resolve) => (resolveSample = resolve)));
    const resolvers = createResolvers({
      token: "t",
      loadCatalog: vi.fn(() => ({
        catalog_version: "1",
        disclaimer: "d",
        vendors: { "github-actions": vendorEntry() },
      })),
      sampleUsage,
      buildComparisonFn: vi.fn().mockReturnValue({ catalog_version: "1", catalog_disclaimer: "d", vendors: [vendorResult()] }),
    });

    const callA = resolvers.Query.estimate(null, { repo: "acme/widgets", windowDays: 30 });
    const callB = resolvers.Query.estimate(null, { repo: "acme/widgets", windowDays: 30 });
    resolveSample(profile);
    await Promise.all([callA, callB]);

    expect(sampleUsage).toHaveBeenCalledTimes(1);
  });

  it("Query.estimate samples again for a different windowDays on the same repo (cache key includes the window)", async () => {
    const profile = usageProfile();
    const sampleUsage = vi.fn().mockResolvedValue(profile);
    const resolvers = createResolvers({
      token: "t",
      loadCatalog: vi.fn(() => ({
        catalog_version: "1",
        disclaimer: "d",
        vendors: { "github-actions": vendorEntry() },
      })),
      sampleUsage,
      buildComparisonFn: vi.fn().mockReturnValue({ catalog_version: "1", catalog_disclaimer: "d", vendors: [vendorResult()] }),
    });

    await resolvers.Query.estimate(null, { repo: "acme/widgets", windowDays: 30 });
    await resolvers.Query.estimate(null, { repo: "acme/widgets", windowDays: 7 });

    expect(sampleUsage).toHaveBeenCalledTimes(2);
  });
});
