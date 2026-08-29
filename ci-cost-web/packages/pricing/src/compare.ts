import { loadPricingCatalog } from "./catalog.js";
import { replayUsageForVendor } from "./replay.js";
import type { Comparison, PricingCatalog, UsageProfile } from "./types.js";

export function buildComparison(
  usageProfile: UsageProfile,
  catalog: PricingCatalog = loadPricingCatalog(),
): Comparison {
  const vendors = Object.keys(catalog.vendors).map((vendor) => replayUsageForVendor(usageProfile, catalog, vendor));

  // Sorted by total_monthly_cost, tie-broken on vendor id, for output
  // stability only. This is NOT a ranking: a vendor can sort cheap because
  // it cannot run part of the workload (is_like_for_like) or because it
  // carries a fixed fee this catalog cannot state (has_unmodeled_fees).
  vendors.sort((a, b) => a.total_monthly_cost - b.total_monthly_cost || (a.vendor < b.vendor ? -1 : a.vendor > b.vendor ? 1 : 0));

  return {
    catalog_version: catalog.catalog_version,
    catalog_disclaimer: catalog.disclaimer,
    vendors,
  };
}
