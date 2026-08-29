import { loadPricingCatalog } from "./catalog.js";
import { replayUsageForVendor } from "./replay.js";
import type { Comparison, PricingCatalog, UsageProfile } from "./types.js";

export function buildComparison(
  usageProfile: UsageProfile,
  catalog: PricingCatalog = loadPricingCatalog(),
): Comparison {
  const vendors = Object.keys(catalog.vendors)
    .map((id) => replayUsageForVendor(usageProfile, catalog.vendors[id]!, id))
    // Sorted for output stability only. A vendor can be cheapest because it
    // cannot run half the workload — this ordering is not a ranking.
    .sort((a, b) => a.total_monthly_cost - b.total_monthly_cost || a.vendor.localeCompare(b.vendor));

  return {
    catalog_version: catalog.catalog_version,
    disclaimer: catalog.disclaimer,
    usage_profile: usageProfile,
    vendors,
  };
}
