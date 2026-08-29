import { rateTableForRepoVisibility } from "./catalog.js";
import type { ExcludedLineItem, LineItem, UsageProfile, VendorCostResult, VendorEntry } from "./types.js";

export class UnmappedRunnerClassError extends Error {
  vendor: string;
  runnerClasses: readonly string[];

  constructor(vendor: string, runnerClasses: readonly string[]) {
    super(
      `Vendor "${vendor}" has no entry for ${JSON.stringify(runnerClasses)}. ` +
        "Add a rate, or a verified-unavailable mapping, before pricing this vendor.",
    );
    this.name = "UnmappedRunnerClassError";
    this.vendor = vendor;
    this.runnerClasses = runnerClasses;
  }
}

export class UnsupportedPricingModelError extends Error {
  constructor(pricingModel: string) {
    super(`No replay implementation for pricing_model "${pricingModel}".`);
    this.name = "UnsupportedPricingModelError";
  }
}

interface SplitResult {
  priced: Record<string, number>;
  excluded: ExcludedLineItem[];
}

// Split against the catalog's own rate table first, then apply visibility
// zeroing separately — doing it in the other order makes a free class look
// unavailable.
export function splitUsageByVendorAvailability(
  usageProfile: UsageProfile,
  vendorEntry: VendorEntry,
  vendor: string,
): SplitResult {
  const priced: Record<string, number> = {};
  const excluded: ExcludedLineItem[] = [];
  const unmapped: string[] = [];

  for (const [runnerClass, minutes] of Object.entries(usageProfile.per_class_minutes_monthly)) {
    if (runnerClass in vendorEntry.rates) {
      priced[runnerClass] = minutes;
    } else if (vendorEntry.runner_class_equivalents?.[runnerClass] === null) {
      excluded.push({ runner_class: runnerClass, monthly_minutes: minutes });
    } else {
      unmapped.push(runnerClass);
    }
  }

  if (unmapped.length > 0) {
    throw new UnmappedRunnerClassError(vendor, unmapped);
  }

  excluded.sort((a, b) => a.runner_class.localeCompare(b.runner_class));
  return { priced, excluded };
}

export function replayUsageForVendor(
  usageProfile: UsageProfile,
  vendorEntry: VendorEntry,
  vendor: string,
): VendorCostResult {
  if (
    vendorEntry.pricing_model !== "per_minute_by_runner_class" &&
    vendorEntry.pricing_model !== "self_hosted_compute_estimate" &&
    vendorEntry.pricing_model !== "credit_based"
  ) {
    throw new UnsupportedPricingModelError(vendorEntry.pricing_model);
  }

  const { priced, excluded } = splitUsageByVendorAvailability(usageProfile, vendorEntry, vendor);
  const { effective, freeClasses } = rateTableForRepoVisibility(
    vendorEntry,
    vendorEntry.rates,
    usageProfile.repo_visibility,
  );

  const lineItems: LineItem[] = Object.entries(priced)
    .map(([runnerClass, minutes]) => buildLineItem(vendorEntry, runnerClass, minutes, effective, freeClasses))
    .sort((a, b) => a.runner_class.localeCompare(b.runner_class));

  const usageMonthlyCost = lineItems.reduce((sum, item) => sum + item.monthly_cost, 0);
  const excludedMonthlyMinutes = excluded.reduce((sum, item) => sum + item.monthly_minutes, 0);

  return {
    vendor,
    pricing_model: vendorEntry.pricing_model,
    plan_tier: vendorEntry.plan_tier,
    source_url: vendorEntry.source_url,
    snapshot_date: vendorEntry.snapshot_date,
    base_monthly_cost: vendorEntry.base_monthly_cost,
    base_cost_note: vendorEntry.base_cost_note,
    line_items: lineItems,
    excluded_line_items: excluded,
    usage_monthly_cost: usageMonthlyCost,
    total_monthly_cost: usageMonthlyCost + (vendorEntry.base_monthly_cost ?? 0),
    has_unmodeled_fees: vendorEntry.base_monthly_cost === null,
    excluded_monthly_minutes: excludedMonthlyMinutes,
    is_like_for_like: excluded.length === 0,
    needs_verification: (vendorEntry.needs_verification?.length ?? 0) > 0,
  };
}

function buildLineItem(
  vendorEntry: VendorEntry,
  runnerClass: string,
  minutes: number,
  effectiveRates: Record<string, number>,
  freeClasses: string[],
): LineItem {
  const ratePerMinute = effectiveRates[runnerClass] ?? vendorEntry.rates[runnerClass] ?? 0;
  const isFree = freeClasses.includes(runnerClass);

  if (vendorEntry.pricing_model === "credit_based") {
    const creditsPerMinute = vendorEntry.rates[runnerClass] ?? 0;
    const monthlyCredits = creditsPerMinute * minutes;
    const usdPerCredit = vendorEntry.usd_per_credit ?? 0;
    return {
      runner_class: runnerClass,
      monthly_minutes: minutes,
      rate_per_minute: creditsPerMinute * usdPerCredit,
      monthly_cost: monthlyCredits * usdPerCredit,
      credits_per_minute: creditsPerMinute,
      monthly_credits: monthlyCredits,
      ...(isFree ? { free_on_public_repo: true } : {}),
    };
  }

  return {
    runner_class: runnerClass,
    monthly_minutes: minutes,
    rate_per_minute: ratePerMinute,
    monthly_cost: ratePerMinute * minutes,
    ...(isFree ? { free_on_public_repo: true } : {}),
  };
}
