import { getVendorEntry, rateTableForRepoVisibility } from "./catalog.js";
import type { ExcludedLineItem, LineItem, PricingCatalog, RunnerClass, UsageProfile, VendorCostResult, VendorEntry } from "./types.js";

export class UnmappedRunnerClassError extends Error {
  missing_classes: ReadonlySet<RunnerClass>;
  vendor: string;

  constructor(missingClasses: ReadonlySet<RunnerClass>, vendor: string) {
    super(
      `Vendor ${JSON.stringify(vendor)} has no pricing entry for runner class(es) ` +
        `${JSON.stringify([...missingClasses].sort())}. Add them to the pricing catalog, ` +
        `or map them to null there if ${JSON.stringify(vendor)} has no equivalent.`,
    );
    this.name = "UnmappedRunnerClassError";
    this.missing_classes = missingClasses;
    this.vendor = vendor;
  }
}

export class UnsupportedPricingModelError extends Error {
  pricing_model: string;
  vendor: string;

  constructor(pricingModel: string, vendor: string) {
    super(
      `Vendor ${JSON.stringify(vendor)} has pricing_model ${JSON.stringify(pricingModel)}, ` +
        "which the replay layer cannot model.",
    );
    this.name = "UnsupportedPricingModelError";
    this.pricing_model = pricingModel;
    this.vendor = vendor;
  }
}

function buildVendorCostResult(
  vendor: string,
  vendorEntry: VendorEntry,
  lineItems: readonly LineItem[],
  excludedLineItems: readonly ExcludedLineItem[],
): VendorCostResult {
  const usageMonthlyCost = lineItems.reduce((sum, item) => sum + item.monthly_cost, 0);
  const baseMonthlyCost = vendorEntry.base_monthly_cost;
  return {
    vendor,
    pricing_model: vendorEntry.pricing_model,
    line_items: lineItems,
    excluded_line_items: excludedLineItems,
    plan_tier: vendorEntry.plan_tier,
    snapshot_date: vendorEntry.snapshot_date,
    base_monthly_cost: baseMonthlyCost,
    base_cost_note: vendorEntry.base_cost_note,
    usage_monthly_cost: usageMonthlyCost,
    total_monthly_cost: usageMonthlyCost + (baseMonthlyCost ?? 0),
    has_unmodeled_fees: baseMonthlyCost === null,
    excluded_monthly_minutes: excludedLineItems.reduce((sum, item) => sum + item.monthly_minutes, 0),
    is_like_for_like: excludedLineItems.length === 0,
  };
}

// Partitions the measured usage into what this vendor can and cannot run.
// Three outcomes, and the difference between the last two is the whole
// point: priced (charge it), verified-unavailable (exclude and disclose),
// and unmapped (throw — nobody has checked this one yet). Split against the
// vendor's own rate table, before any public-repo visibility zeroing is
// applied — doing it in the other order would make a free class look
// unavailable.
function splitUsageByVendorAvailability(
  usageProfile: UsageProfile,
  vendorEntry: VendorEntry,
  rateTable: Record<string, number>,
  vendor: string,
): { priced: Record<RunnerClass, number>; excludedLineItems: ExcludedLineItem[] } {
  const perClassMinutes = usageProfile.per_class_minutes_monthly;
  const equivalents = vendorEntry.runner_class_equivalents ?? {};
  const unavailableClasses = new Set(
    Object.entries(equivalents)
      .filter(([, native]) => native === null)
      .map(([runnerClass]) => runnerClass),
  );

  const priced: Record<RunnerClass, number> = {};
  const excluded: Record<RunnerClass, number> = {};
  const unmapped = new Set<RunnerClass>();

  for (const [runnerClass, minutes] of Object.entries(perClassMinutes)) {
    if (runnerClass in rateTable) {
      priced[runnerClass] = minutes;
    } else if (unavailableClasses.has(runnerClass)) {
      excluded[runnerClass] = minutes;
    } else {
      unmapped.add(runnerClass);
    }
  }

  if (unmapped.size > 0) {
    throw new UnmappedRunnerClassError(unmapped, vendor);
  }

  const excludedLineItems = Object.entries(excluded)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([runnerClass, minutes]) => ({ runner_class: runnerClass, monthly_minutes: minutes }));

  return { priced, excludedLineItems };
}

function replayPerMinuteByRunnerClass(
  usageProfile: UsageProfile,
  vendorEntry: VendorEntry,
  vendor: string,
): { lineItems: LineItem[]; excludedLineItems: ExcludedLineItem[] } {
  const baseRateTable = vendorEntry.rates ?? {};
  const { priced, excludedLineItems } = splitUsageByVendorAvailability(usageProfile, vendorEntry, baseRateTable, vendor);
  const { effective: rateTable, freeClasses } = rateTableForRepoVisibility(
    vendorEntry,
    baseRateTable,
    usageProfile.repo_visibility,
  );

  const lineItems: LineItem[] = Object.entries(priced)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([runnerClass, minutes]) => {
      const rate = rateTable[runnerClass] as number;
      const item: LineItem = {
        runner_class: runnerClass,
        monthly_minutes: minutes,
        rate_per_minute: rate,
        monthly_cost: minutes * rate,
      };
      if (freeClasses.has(runnerClass)) {
        item.free_on_public_repo = true;
      }
      return item;
    });

  return { lineItems, excludedLineItems };
}

function replayCreditBased(
  usageProfile: UsageProfile,
  vendorEntry: VendorEntry,
  vendor: string,
): { lineItems: LineItem[]; excludedLineItems: ExcludedLineItem[] } {
  const creditsPerMinute = vendorEntry.credits_per_minute ?? {};
  const usdPerCredit = vendorEntry.usd_per_credit as number;
  const { priced, excludedLineItems } = splitUsageByVendorAvailability(
    usageProfile,
    vendorEntry,
    creditsPerMinute,
    vendor,
  );

  // The credit subtotal is kept alongside the dollar figure so a report can
  // show the basis rather than an unexplained dollar figure — credits are
  // how that vendor's own invoice reads.
  const lineItems: LineItem[] = Object.entries(priced)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([runnerClass, minutes]) => {
      const rate = creditsPerMinute[runnerClass] as number;
      const credits = minutes * rate;
      return {
        runner_class: runnerClass,
        monthly_minutes: minutes,
        credits_per_minute: rate,
        monthly_credits: credits,
        rate_per_minute: rate * usdPerCredit,
        monthly_cost: credits * usdPerCredit,
      };
    });

  return { lineItems, excludedLineItems };
}

export function replayUsageForVendor(
  usageProfile: UsageProfile,
  catalog: PricingCatalog,
  vendor: string,
): VendorCostResult {
  const vendorEntry = getVendorEntry(catalog, vendor);
  const pricingModel = vendorEntry.pricing_model;

  let outcome: { lineItems: LineItem[]; excludedLineItems: ExcludedLineItem[] };
  if (pricingModel === "per_minute_by_runner_class" || pricingModel === "self_hosted_compute_estimate") {
    outcome = replayPerMinuteByRunnerClass(usageProfile, vendorEntry, vendor);
  } else if (pricingModel === "credit_based") {
    outcome = replayCreditBased(usageProfile, vendorEntry, vendor);
  } else {
    throw new UnsupportedPricingModelError(pricingModel, vendor);
  }

  return buildVendorCostResult(vendor, vendorEntry, outcome.lineItems, outcome.excludedLineItems);
}
