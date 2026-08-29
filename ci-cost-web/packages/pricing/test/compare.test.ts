// Tests for src/compare.ts. buildComparison prices every vendor in a catalog
// from the same usage profile and sorts the results by total_monthly_cost,
// tie-broken on vendor id, purely for output stability — see
// replay_usage_for_all_vendors in the Python reference and the "Ordering is
// not ranking" rule in CLAUDE.md.
//
// src/compare.ts does not exist yet, so this file currently fails at
// module-resolution time — that is the expected state until it's built.

import { describe, expect, it } from "vitest";
import { buildComparison } from "../src/compare.js";
import { catalog, usageProfile, vendorEntry } from "./fixtures.js";

describe("buildComparison", () => {
  it("prices every vendor in the catalog from the same usage profile", () => {
    const profile = usageProfile({ per_class_minutes_monthly: { "linux-x64-default": 3600 } });
    const c = catalog([
      ["vendor-a", vendorEntry({ rates: { "linux-x64-default": 0.004 } })],
      ["vendor-b", vendorEntry({ rates: { "linux-x64-default": 0.006 } })],
      ["vendor-c", vendorEntry({ rates: { "linux-x64-default": 0.002 } })],
    ]);

    const comparison = buildComparison(profile, c);

    expect(comparison.vendors).toHaveLength(3);
    const vendorIds = comparison.vendors.map((v) => v.vendor).sort();
    expect(vendorIds).toEqual(["vendor-a", "vendor-b", "vendor-c"]);
    expect(comparison.catalog_version).toBe(c.catalog_version);
    expect(comparison.catalog_disclaimer).toBe(c.disclaimer);

    for (const result of comparison.vendors) {
      expect(result.usage_monthly_cost).toBeCloseTo(3600 * (result.line_items[0]?.rate_per_minute ?? 0));
    }
  });

  it("sorts vendors by total_monthly_cost ascending", () => {
    const profile = usageProfile({ per_class_minutes_monthly: { "linux-x64-default": 1000 } });
    const c = catalog([
      ["expensive-vendor", vendorEntry({ rates: { "linux-x64-default": 0.01 } })],
      ["cheap-vendor", vendorEntry({ rates: { "linux-x64-default": 0.001 } })],
      ["mid-vendor", vendorEntry({ rates: { "linux-x64-default": 0.005 } })],
    ]);

    const comparison = buildComparison(profile, c);

    expect(comparison.vendors.map((v) => v.vendor)).toEqual([
      "cheap-vendor",
      "mid-vendor",
      "expensive-vendor",
    ]);
    const totals = comparison.vendors.map((v) => v.total_monthly_cost);
    expect(totals).toEqual([...totals].sort((a, b) => a - b));
  });

  it("breaks a tie in total_monthly_cost by vendor id, alphabetically", () => {
    const profile = usageProfile({ per_class_minutes_monthly: { "linux-x64-default": 1000 } });
    // Same rate, same base fee: identical totals for every vendor here, so
    // the sort has nothing but vendor id to fall back on.
    const c = catalog([
      ["zebra-vendor", vendorEntry({ rates: { "linux-x64-default": 0.004 } })],
      ["alpha-vendor", vendorEntry({ rates: { "linux-x64-default": 0.004 } })],
      ["mid-vendor", vendorEntry({ rates: { "linux-x64-default": 0.004 } })],
    ]);

    const comparison = buildComparison(profile, c);

    const totals = new Set(comparison.vendors.map((v) => v.total_monthly_cost));
    expect(totals.size).toBe(1); // sanity check: the totals really do tie

    expect(comparison.vendors.map((v) => v.vendor)).toEqual([
      "alpha-vendor",
      "mid-vendor",
      "zebra-vendor",
    ]);
  });
});
