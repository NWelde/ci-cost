// Shared test fixtures for the web client's GraphQL response shape.
//
// These types mirror packages/server/src/schema.ts field-for-field (camelCase,
// per the "convert snake_case to camelCase here and nowhere else" rule in
// plan/03-graphql-api.md — the server does the renaming, so everything the web
// client sees is already camelCase). This file has no implementation-file
// imports; it exists purely so every test file shares one definition of what
// an `Estimate` looks like instead of redefining it seven times.

export type RepoVisibility = "public" | "private";

export type PricingModel =
  | "per_minute_by_runner_class"
  | "credit_based"
  | "self_hosted_compute_estimate";

export interface RunnerClassMinutes {
  runnerClass: string;
  minutes: number;
}

export interface UsageProfile {
  owner: string;
  repo: string;
  repoVisibility: RepoVisibility;
  windowDays: number;
  sampledDays: number;
  measuredMinutes: number;
  extrapolationFactor: number | null;
  sampledRunCount: number;
  sampledJobCount: number;
  maxRunsUsed: number;
  maxRunsAuto: boolean;
  windowPossiblyTruncated: boolean;
  estimatedRunsPerDay: number | null;
  lowConfidence: boolean;
  perClassMinutesSampled: RunnerClassMinutes[];
  perClassMinutesMonthly: RunnerClassMinutes[];
}

export interface LineItem {
  runnerClass: string;
  monthlyMinutes: number;
  ratePerMinute: number;
  monthlyCost: number;
  creditsPerMinute: number | null;
  monthlyCredits: number | null;
  freeOnPublicRepo: boolean | null;
}

export interface ExcludedLineItem {
  runnerClass: string;
  monthlyMinutes: number;
}

export interface VendorEstimate {
  vendor: string;
  pricingModel: PricingModel;
  planTier: string;
  sourceUrl: string;
  snapshotDate: string;
  baseMonthlyCost: number | null;
  baseCostNote: string | null;
  lineItems: LineItem[];
  excludedLineItems: ExcludedLineItem[];
  usageMonthlyCost: number;
  totalMonthlyCost: number;
  hasUnmodeledFees: boolean;
  excludedMonthlyMinutes: number;
  isLikeForLike: boolean;
  needsVerification: boolean;
}

export interface Estimate {
  catalogVersion: string;
  disclaimer: string;
  usageProfile: UsageProfile;
  vendors: VendorEstimate[];
}

export function makeUsageProfile(overrides: Partial<UsageProfile> = {}): UsageProfile {
  return {
    owner: "nwelde",
    repo: "ci-cost",
    repoVisibility: "public",
    windowDays: 30,
    sampledDays: 12.4,
    measuredMinutes: 842,
    extrapolationFactor: 9.7,
    sampledRunCount: 58,
    sampledJobCount: 121,
    maxRunsUsed: 200,
    maxRunsAuto: true,
    windowPossiblyTruncated: false,
    estimatedRunsPerDay: 4.7,
    lowConfidence: false,
    perClassMinutesSampled: [{ runnerClass: "ubuntu-latest", minutes: 842 }],
    perClassMinutesMonthly: [{ runnerClass: "ubuntu-latest", minutes: 8167.4 }],
    ...overrides,
  };
}

export function makeLineItem(overrides: Partial<LineItem> = {}): LineItem {
  return {
    runnerClass: "ubuntu-latest",
    monthlyMinutes: 8167.4,
    ratePerMinute: 0.008,
    monthlyCost: 65.34,
    creditsPerMinute: null,
    monthlyCredits: null,
    freeOnPublicRepo: null,
    ...overrides,
  };
}

export function makeExcludedLineItem(
  overrides: Partial<ExcludedLineItem> = {},
): ExcludedLineItem {
  return {
    runnerClass: "macos-latest-xlarge",
    monthlyMinutes: 240,
    ...overrides,
  };
}

export function makeVendorEstimate(overrides: Partial<VendorEstimate> = {}): VendorEstimate {
  return {
    vendor: "github-actions",
    pricingModel: "per_minute_by_runner_class",
    planTier: "team",
    sourceUrl: "https://github.com/pricing",
    snapshotDate: "2026-07-01",
    baseMonthlyCost: 0,
    baseCostNote: null,
    lineItems: [makeLineItem()],
    excludedLineItems: [],
    usageMonthlyCost: 65.34,
    totalMonthlyCost: 65.34,
    hasUnmodeledFees: false,
    excludedMonthlyMinutes: 0,
    isLikeForLike: true,
    needsVerification: false,
    ...overrides,
  };
}

/** A vendor whose line items carry credits-per-minute alongside dollars. */
export function makeCreditBasedVendorEstimate(
  overrides: Partial<VendorEstimate> = {},
): VendorEstimate {
  return makeVendorEstimate({
    vendor: "starsling",
    pricingModel: "credit_based",
    planTier: "pro",
    sourceUrl: "https://starsling.dev/pricing",
    snapshotDate: "2026-07-15",
    lineItems: [
      makeLineItem({
        creditsPerMinute: 1.5,
        monthlyCredits: 12251.1,
      }),
    ],
    ...overrides,
  });
}

/** A vendor that cannot run part of the workload, has an unmodeled fee, and is unverified. */
export function makeCaveatVendorEstimate(
  overrides: Partial<VendorEstimate> = {},
): VendorEstimate {
  return makeVendorEstimate({
    vendor: "warpbuild",
    baseMonthlyCost: null,
    baseCostNote: "Warpbuild charges a per-seat platform fee this catalog cannot state.",
    excludedLineItems: [makeExcludedLineItem()],
    excludedMonthlyMinutes: 240,
    hasUnmodeledFees: true,
    isLikeForLike: false,
    needsVerification: true,
    ...overrides,
  });
}

export function makeEstimate(overrides: Partial<Estimate> = {}): Estimate {
  return {
    catalogVersion: "2026.07.1",
    disclaimer:
      "Rates are a versioned snapshot, not a live quote. Verify current pricing before acting.",
    usageProfile: makeUsageProfile(),
    vendors: [makeVendorEstimate()],
    ...overrides,
  };
}

export const sampleEstimate: Estimate = makeEstimate();

export const sampleLowConfidenceEstimate: Estimate = makeEstimate({
  usageProfile: makeUsageProfile({
    sampledDays: 1.3,
    extrapolationFactor: 23,
    lowConfidence: true,
  }),
});
