// Fixture builders for pricing-package tests. Not assertions themselves — just
// producers of well-typed defaults that a test can override piecemeal, so a test
// stating "sampled_days: 5" doesn't also have to restate every other field.
//
// Field names are snake_case throughout, matching the Python reference's JSON
// exactly (see UsageProfile.to_dict() in skills/ci-cost/scripts/pull_github_data.py
// and the pricing-catalog.json vendor shape documented in
// skills/ci-cost/scripts/load_pricing_catalog.py). Do not rename to camelCase here.

import type { PricingCatalog, UsageProfile, VendorEntry } from "../src/types.js";

/**
 * Builds a UsageProfile with sensible, internally-consistent defaults. Pass
 * `overrides` to replace individual fields; everything else keeps its default.
 *
 * Defaults deliberately mirror a plausible one-day sample of a small private
 * repo: one runner class (linux-x64-default), a 30-day extrapolation factor
 * (sampled_days = 1 -> 30/1 = 30), and no truncation/low-confidence flags set.
 */
export function usageProfile(overrides: Partial<UsageProfile> = {}): UsageProfile {
  const defaults: UsageProfile = {
    owner: "nwelde",
    repo: "example-repo",
    window_days: 30,
    sampled_days: 1,
    measured_minutes: 120,
    extrapolation_factor: 30,
    sampled_run_count: 10,
    sampled_job_count: 10,
    max_runs_used: 100,
    max_runs_auto: true,
    repo_visibility: "private",
    window_possibly_truncated: false,
    estimated_runs_per_day: 10,
    low_confidence: false,
    per_class_minutes_sampled: {
      "linux-x64-default": 120,
    },
    per_class_minutes_monthly: {
      "linux-x64-default": 3600,
    },
  };

  return { ...defaults, ...overrides };
}

/**
 * Builds a minimal, valid VendorEntry (per_minute_by_runner_class archetype).
 * Overrides replace individual fields — pass `runner_class_equivalents` or
 * `base_monthly_cost` explicitly to exercise the null-vs-absent distinctions.
 */
export function vendorEntry(overrides: Partial<VendorEntry> = {}): VendorEntry {
  const defaults: VendorEntry = {
    pricing_model: "per_minute_by_runner_class",
    plan_tier: "Usage-based (pay-as-you-go, non-negotiated)",
    source_url: "https://example.invalid/pricing",
    snapshot_date: "2026-08-01",
    base_monthly_cost: 0,
    rates: {
      "linux-x64-default": 0.004,
    },
  };

  return { ...defaults, ...overrides } as VendorEntry;
}

/**
 * Builds a PricingCatalog. With no argument, contains one vendor
 * ("example-vendor") built from vendorEntry()'s defaults. Pass an array of
 * `[vendorId, VendorEntry]` pairs to control exactly which vendors are present.
 */
export function catalog(
  vendors?: ReadonlyArray<readonly [string, VendorEntry]>,
): PricingCatalog {
  const vendorMap = vendors
    ? Object.fromEntries(vendors)
    : { "example-vendor": vendorEntry() };

  return {
    catalog_version: "0.1.0-test",
    disclaimer: "Test fixture catalog. Verify before acting.",
    vendors: vendorMap,
  };
}
