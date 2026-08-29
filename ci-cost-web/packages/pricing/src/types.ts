// Field names mirror the Python reference's JSON exactly (snake_case) so a
// usage-profile.json or pricing-catalog.json produced by the CLI loads here
// with no translation layer. Do not rename to camelCase in this package —
// that happens only at the GraphQL boundary.

// The set of runner classes is open (sized classes are generated from
// whatever core count a label carries — see runnerClass.ts), so this stays
// a string alias rather than a union.
export type RunnerClass = string;

export type PricingModel =
  | "per_minute_by_runner_class"
  | "credit_based"
  | "self_hosted_compute_estimate";

export interface VendorEntry {
  pricing_model: PricingModel;
  plan_tier: string;
  source_url: string;
  snapshot_date: string;
  // null is a real fixed fee the catalog cannot state honestly (e.g. an
  // annual license, or a fee denominated in a currency other than USD).
  // Never coerce this to 0 — that would silently claim the vendor is free.
  base_monthly_cost: number | null;
  base_cost_note?: string;
  // Present for per_minute_by_runner_class and self_hosted_compute_estimate.
  rates?: Record<RunnerClass, number>;
  // Present for credit_based.
  credits_per_minute?: Record<RunnerClass, number>;
  usd_per_credit?: number;
  // A key mapped to null means the vendor was *verified* not to offer that
  // class. A key that's simply absent means nobody has checked. These are
  // different claims and must not be flattened into one another.
  runner_class_equivalents?: Record<RunnerClass, string | null>;
  standard_runners_free_for_public_repos?: boolean;
  included_minutes_note?: string;
  notes?: Record<RunnerClass, string>;
  needs_verification?: ReadonlyArray<{ runner_class: RunnerClass; issue: string }>;
}

export interface PricingCatalog {
  catalog_version: string;
  disclaimer: string;
  vendors: Record<string, VendorEntry>;
}

export interface UsageProfile {
  owner: string;
  repo: string;
  window_days: number;
  sampled_days: number;
  // The only figure here that is a fact: minutes actually observed. Every
  // other monthly figure is this, scaled by extrapolation_factor.
  measured_minutes: number;
  // How far measured_minutes was stretched to reach a month (30 / sampled_days).
  // Travels with the dollars — never fold it into the minutes, and never
  // render a monthly total without it. null only when sampled_days is falsy.
  extrapolation_factor: number | null;
  sampled_run_count: number;
  sampled_job_count: number;
  max_runs_used: number;
  max_runs_auto: boolean;
  repo_visibility: string;
  window_possibly_truncated: boolean;
  estimated_runs_per_day: number | null;
  low_confidence: boolean;
  per_class_minutes_sampled: Record<RunnerClass, number>;
  per_class_minutes_monthly: Record<RunnerClass, number>;
}

export interface LineItem {
  runner_class: RunnerClass;
  monthly_minutes: number;
  rate_per_minute: number;
  monthly_cost: number;
  // Present only when this class was zeroed by a vendor's public-repo free
  // tier (rateTableForRepoVisibility).
  free_on_public_repo?: true;
  // Present only for the credit_based archetype, alongside the dollar
  // figure, since credits are how that vendor's invoice actually reads.
  credits_per_minute?: number;
  monthly_credits?: number;
}

export interface ExcludedLineItem {
  runner_class: RunnerClass;
  monthly_minutes: number;
}

export interface VendorCostResult {
  vendor: string;
  pricing_model: PricingModel;
  line_items: readonly LineItem[];
  excluded_line_items: readonly ExcludedLineItem[];
  plan_tier: string;
  snapshot_date: string;
  base_monthly_cost: number | null;
  base_cost_note?: string;
  // Derived fields — see replay.ts for how each is computed.
  usage_monthly_cost: number;
  total_monthly_cost: number;
  has_unmodeled_fees: boolean;
  excluded_monthly_minutes: number;
  is_like_for_like: boolean;
}

export interface Comparison {
  catalog_version: string;
  catalog_disclaimer: string;
  // Sorted by total_monthly_cost, tie-broken on vendor id, for output
  // stability only. This ordering is not a ranking — see compare.ts.
  vendors: readonly VendorCostResult[];
}
