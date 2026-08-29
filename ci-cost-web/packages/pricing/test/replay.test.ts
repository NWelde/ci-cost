import { describe, expect, it } from "vitest";
import { UnmappedRunnerClassError, replayUsageForVendor } from "../src/replay.js";
import { buildComparison } from "../src/compare.js";
import { catalog as buildCatalog, usageProfile, vendorEntry } from "./fixtures.js";

describe("replayUsageForVendor", () => {
  it("applies rates per class; the total equals the hand-computed sum", () => {
    const profile = usageProfile({
      per_class_minutes_monthly: { "linux-x64-default": 1000, "linux-arm64": 500 },
    });
    const entry = vendorEntry({
      rates: { "linux-x64-default": 0.006, "linux-arm64": 0.005 },
    });
    const result = replayUsageForVendor(profile, entry, "v");
    expect(result.usage_monthly_cost).toBeCloseTo(1000 * 0.006 + 500 * 0.005);
    expect(result.total_monthly_cost).toBeCloseTo(result.usage_monthly_cost);
  });

  it("adds a fixed fee on top of usage", () => {
    const profile = usageProfile({ per_class_minutes_monthly: { "linux-x64-default": 1000 } });
    const entry = vendorEntry({ base_monthly_cost: 20 });
    const result = replayUsageForVendor(profile, entry, "v");
    expect(result.total_monthly_cost).toBeCloseTo(result.usage_monthly_cost + 20);
    expect(result.has_unmodeled_fees).toBe(false);
  });

  it("a null fee sets has_unmodeled_fees and does not contribute to the total", () => {
    const profile = usageProfile({ per_class_minutes_monthly: { "linux-x64-default": 1000 } });
    const entry = vendorEntry({ base_monthly_cost: null });
    const result = replayUsageForVendor(profile, entry, "v");
    expect(result.has_unmodeled_fees).toBe(true);
    expect(result.total_monthly_cost).toBeCloseTo(result.usage_monthly_cost);
  });

  it("excludes a verified-unavailable class, discloses it, and clears is_like_for_like", () => {
    const profile = usageProfile({
      per_class_minutes_monthly: { "linux-x64-default": 1000, "windows-arm64": 200 },
    });
    const entry = vendorEntry({
      rates: { "linux-x64-default": 0.006 },
      runner_class_equivalents: { "windows-arm64": null },
    });
    const result = replayUsageForVendor(profile, entry, "v");
    expect(result.excluded_line_items).toEqual([
      { runner_class: "windows-arm64", monthly_minutes: 200 },
    ]);
    expect(result.excluded_monthly_minutes).toBe(200);
    expect(result.is_like_for_like).toBe(false);
  });

  it("throws on an unmapped class rather than silently dropping minutes", () => {
    const profile = usageProfile({
      per_class_minutes_monthly: { "macos-16-core": 100 },
    });
    const entry = vendorEntry({ rates: {} });
    expect(() => replayUsageForVendor(profile, entry, "v")).toThrow(UnmappedRunnerClassError);
  });

  it("zeroes standard runners for a public repo and marks free_on_public_repo", () => {
    const profile = usageProfile({
      repo_visibility: "public",
      per_class_minutes_monthly: { "linux-x64-default": 1000 },
    });
    const entry = vendorEntry({ standard_runners_free_for_public_repos: true });
    const result = replayUsageForVendor(profile, entry, "v");
    expect(result.line_items[0]?.monthly_cost).toBe(0);
    expect(result.line_items[0]?.free_on_public_repo).toBe(true);
  });

  it("still bills sized runners at full rate on a public repo", () => {
    const profile = usageProfile({
      repo_visibility: "public",
      per_class_minutes_monthly: { "linux-x64-8-core": 100 },
    });
    const entry = vendorEntry({
      standard_runners_free_for_public_repos: true,
      rates: { "linux-x64-8-core": 0.02 },
    });
    const result = replayUsageForVendor(profile, entry, "v");
    expect(result.line_items[0]?.monthly_cost).toBeCloseTo(2);
    expect(result.line_items[0]?.free_on_public_repo).toBeFalsy();
  });

  it("leaves a vendor without a declared free tier unaffected by public visibility", () => {
    const profile = usageProfile({
      repo_visibility: "public",
      per_class_minutes_monthly: { "linux-x64-default": 1000 },
    });
    const entry = vendorEntry();
    const result = replayUsageForVendor(profile, entry, "v");
    expect(result.line_items[0]?.monthly_cost).toBeCloseTo(6);
  });

  it("keeps monthly_credits alongside the dollar figure for credit_based vendors", () => {
    const profile = usageProfile({ per_class_minutes_monthly: { "linux-x64-default": 1000 } });
    const entry = vendorEntry({
      pricing_model: "credit_based",
      usd_per_credit: 0.008,
      rates: { "linux-x64-default": 0.5 },
    });
    const result = replayUsageForVendor(profile, entry, "v");
    expect(result.line_items[0]?.credits_per_minute).toBe(0.5);
    expect(result.line_items[0]?.monthly_credits).toBe(500);
    expect(result.usage_monthly_cost).toBeCloseTo(500 * 0.008);
  });
});

describe("buildComparison", () => {
  it("prices every vendor from one profile and orders by total cost, tie-breaking on id", () => {
    const profile = usageProfile({ per_class_minutes_monthly: { "linux-x64-default": 1000 } });
    const c = buildCatalog({
      cheap: vendorEntry({ rates: { "linux-x64-default": 0.001 } }),
      pricey: vendorEntry({ rates: { "linux-x64-default": 0.01 } }),
    });
    const comparison = buildComparison(profile, c);
    expect(comparison.vendors.map((v) => v.vendor)).toEqual(["cheap", "pricey"]);
  });
});
