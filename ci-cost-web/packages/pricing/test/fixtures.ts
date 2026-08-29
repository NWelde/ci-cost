import type { PricingCatalog, UsageProfile, VendorEntry } from "../src/types.js";

export function usageProfile(overrides: Partial<UsageProfile> = {}): UsageProfile {
  return {
    owner: "acme",
    repo: "widgets",
    repo_visibility: "private",
    window_days: 30,
    sampled_days: 30,
    measured_minutes: 1000,
    extrapolation_factor: 1,
    sampled_run_count: 50,
    sampled_job_count: 100,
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

export function vendorEntry(overrides: Partial<VendorEntry> = {}): VendorEntry {
  return {
    pricing_model: "per_minute_by_runner_class",
    plan_tier: "Team",
    source_url: "https://example.com/pricing",
    snapshot_date: "2026-01-01",
    base_monthly_cost: 0,
    rates: { "linux-x64-default": 0.006 },
    ...overrides,
  };
}

export function catalog(vendors: Record<string, VendorEntry>): PricingCatalog {
  return {
    catalog_version: "test",
    disclaimer: "test disclaimer",
    vendors,
  };
}
