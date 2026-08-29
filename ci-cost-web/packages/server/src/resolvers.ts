import { GraphQLError } from "graphql";
import {
  UnmappedRunnerClassError,
  UnrecognizedRunnerLabelError,
  buildComparison as buildComparisonDefault,
  loadPricingCatalog as loadCatalogDefault,
  type Comparison,
  type PricingCatalog,
  type UsageProfile,
  type VendorCostResult,
  type VendorEntry,
} from "@ci-cost/pricing";
import {
  GitHubApiError,
  InvalidRepoArgumentError,
  sampleCiUsageFromGitHub as sampleUsageDefault,
  splitOwnerAndRepo,
} from "./sampler.js";
import { TtlLruCache } from "./cache.js";

export function validateWindowDays(windowDays: number): number {
  if (!Number.isFinite(windowDays) || windowDays < 1 || windowDays > 90) {
    throw new GraphQLError("Choose a window between 1 and 90 days.", {
      extensions: { code: "INVALID_WINDOW" },
    });
  }
  return windowDays;
}

export function toRunnerClassMinutesList(
  minutes: Record<string, number>,
): { runnerClass: string; minutes: number }[] {
  return Object.entries(minutes)
    .map(([runnerClass, value]) => ({ runnerClass, minutes: value }))
    .sort((a, b) => a.runnerClass.localeCompare(b.runnerClass));
}

export function toCamelUsageProfile(profile: UsageProfile) {
  return {
    owner: profile.owner,
    repo: profile.repo,
    repoVisibility: profile.repo_visibility,
    windowDays: profile.window_days,
    sampledDays: profile.sampled_days,
    measuredMinutes: profile.measured_minutes,
    extrapolationFactor: profile.extrapolation_factor ?? null,
    sampledRunCount: profile.sampled_run_count,
    sampledJobCount: profile.sampled_job_count,
    maxRunsUsed: profile.max_runs_used,
    maxRunsAuto: profile.max_runs_auto,
    windowPossiblyTruncated: profile.window_possibly_truncated,
    estimatedRunsPerDay: profile.estimated_runs_per_day ?? null,
    lowConfidence: profile.low_confidence,
    perClassMinutesSampled: toRunnerClassMinutesList(profile.per_class_minutes_sampled),
    perClassMinutesMonthly: toRunnerClassMinutesList(profile.per_class_minutes_monthly),
  };
}

// source_url and needs_verification live on the catalog's VendorEntry, not on
// VendorCostResult (@ci-cost/pricing scopes VendorCostResult to what replay
// actually computes) — vendorEntry is required, since every result.vendor
// here was priced from this same catalog and so is always present in it.
export function toCamelVendorEstimate(result: VendorCostResult, vendorEntry: VendorEntry) {
  return {
    vendor: result.vendor,
    pricingModel: result.pricing_model,
    planTier: result.plan_tier,
    sourceUrl: vendorEntry.source_url,
    snapshotDate: result.snapshot_date,
    baseMonthlyCost: result.base_monthly_cost ?? null,
    baseCostNote: result.base_cost_note ?? null,
    lineItems: result.line_items.map((item) => ({
      runnerClass: item.runner_class,
      monthlyMinutes: item.monthly_minutes,
      ratePerMinute: item.rate_per_minute,
      monthlyCost: item.monthly_cost,
      creditsPerMinute: item.credits_per_minute ?? null,
      monthlyCredits: item.monthly_credits ?? null,
      freeOnPublicRepo: item.free_on_public_repo ?? null,
    })),
    excludedLineItems: result.excluded_line_items.map((item) => ({
      runnerClass: item.runner_class,
      monthlyMinutes: item.monthly_minutes,
    })),
    usageMonthlyCost: result.usage_monthly_cost,
    totalMonthlyCost: result.total_monthly_cost,
    hasUnmodeledFees: result.has_unmodeled_fees,
    excludedMonthlyMinutes: result.excluded_monthly_minutes,
    isLikeForLike: result.is_like_for_like,
    needsVerification: (vendorEntry.needs_verification?.length ?? 0) > 0,
  };
}

// usageProfile and catalog are passed in rather than read off Comparison:
// @ci-cost/pricing's Comparison carries only what compare.ts actually builds
// (catalog metadata + priced vendors), not a copy of the profile it was
// built from — the caller already has both in scope.
function toCamelEstimate(comparison: Comparison, usageProfile: UsageProfile, catalog: PricingCatalog) {
  return {
    catalogVersion: comparison.catalog_version,
    disclaimer: comparison.catalog_disclaimer,
    usageProfile: toCamelUsageProfile(usageProfile),
    vendors: comparison.vendors.map((result) => {
      const vendorEntry = catalog.vendors[result.vendor];
      if (!vendorEntry) {
        throw new Error(`Comparison priced vendor ${JSON.stringify(result.vendor)}, which is not in the catalog it was built from.`);
      }
      return toCamelVendorEstimate(result, vendorEntry);
    }),
  };
}

export function mapErrorToGraphQLError(err: unknown): GraphQLError {
  if (err instanceof GraphQLError) return err;

  if (err instanceof InvalidRepoArgumentError) {
    return new GraphQLError("Enter a repository as owner/repo.", {
      extensions: { code: "INVALID_REPO" },
    });
  }

  if (err instanceof GitHubApiError) {
    if (err.status === 404) {
      return new GraphQLError(
        "No repository by that name, or this deployment's token can't see it.",
        { extensions: { code: "GITHUB_NOT_FOUND", status: err.status } },
      );
    }
    if (err.status === 403) {
      return new GraphQLError("GitHub is rate-limiting this token. Try again in a few minutes.", {
        extensions: { code: "GITHUB_RATE_LIMITED", status: err.status },
      });
    }
    return new GraphQLError(err.message, {
      extensions: { code: "GITHUB_ERROR", status: err.status },
    });
  }

  if (err instanceof UnrecognizedRunnerLabelError) {
    return new GraphQLError(
      `This repo uses a runner label ci-cost doesn't know: ${err.labels.join(", ")}.`,
      { extensions: { code: "UNRECOGNIZED_RUNNER_LABEL", labels: err.labels } },
    );
  }

  if (err instanceof UnmappedRunnerClassError) {
    const runnerClasses = Array.from(err.missing_classes).sort();
    return new GraphQLError(
      `"${err.vendor}" has no entry for ${runnerClasses.join(", ")}, so it can't be priced against this repo.`,
      {
        extensions: {
          code: "UNMAPPED_RUNNER_CLASS",
          vendor: err.vendor,
          runnerClasses,
        },
      },
    );
  }

  return new GraphQLError(err instanceof Error ? err.message : "Internal error.", {
    extensions: { code: "INTERNAL" },
  });
}

// 15-minute TTL, 200 entries: sized per plan/02-github-sampler.md. Caches
// only the sampled profile, not the priced comparison — pricing a cached
// profile against a catalog is microseconds, so a catalog change takes
// effect immediately instead of waiting out a TTL.
const PROFILE_CACHE_TTL_MS = 15 * 60 * 1000;
const PROFILE_CACHE_MAX_ENTRIES = 200;

export interface ResolverDependencies {
  token: string;
  loadCatalog?: () => PricingCatalog;
  sampleUsage?: typeof sampleUsageDefault;
  buildComparisonFn?: typeof buildComparisonDefault;
  profileCache?: TtlLruCache<UsageProfile>;
}

export function createResolvers({
  token,
  loadCatalog = loadCatalogDefault,
  sampleUsage = sampleUsageDefault,
  buildComparisonFn = buildComparisonDefault,
  // A fresh cache per createResolvers call: in production this is called
  // once at boot, so it behaves as one process-lifetime cache; in tests each
  // call gets its own instance, so one test's cached profile can never leak
  // into another test that happens to reuse the same owner/repo key.
  profileCache = new TtlLruCache<UsageProfile>({
    ttlMs: PROFILE_CACHE_TTL_MS,
    maxEntries: PROFILE_CACHE_MAX_ENTRIES,
  }),
}: ResolverDependencies) {
  return {
    Query: {
      vendors: () => {
        const catalog = loadCatalog();
        return Object.entries(catalog.vendors).map(([id, entry]) => ({
          id,
          pricingModel: entry.pricing_model,
          planTier: entry.plan_tier,
          sourceUrl: entry.source_url,
          snapshotDate: entry.snapshot_date,
          needsVerification: (entry.needs_verification?.length ?? 0) > 0,
        }));
      },
      catalogVersion: () => loadCatalog().catalog_version,
      estimate: async (_parent: unknown, args: { repo: string; windowDays?: number | null }) => {
        try {
          const windowDays = validateWindowDays(args.windowDays ?? 30);
          const { owner, repo } = splitOwnerAndRepo(args.repo);
          const profile = await profileCache.wrap(`${owner}/${repo}@${windowDays}`, () =>
            sampleUsage(owner, repo, token, { windowDays }),
          );
          if (profile.sampled_run_count === 0) {
            throw new GraphQLError(`No Actions runs in the last ${windowDays} days. Nothing to price.`, {
              extensions: { code: "NO_RUNS" },
            });
          }
          const catalog = loadCatalog();
          const comparison = buildComparisonFn(profile, catalog);
          return toCamelEstimate(comparison, profile, catalog);
        } catch (err) {
          throw mapErrorToGraphQLError(err);
        }
      },
    },
  };
}
