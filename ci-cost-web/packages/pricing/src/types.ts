import type { RunnerClass } from "./runnerClass.js";

export type PricingModel =
  | "per_minute_by_runner_class"
  | "credit_based"
  | "self_hosted_compute_estimate";

export interface NeedsVerificationEntry {
  runner_class: RunnerClass | null;
  issue: string;
}

export interface VendorEntry {
  pricing_model: PricingModel;
  plan_tier: string;
  source_url: string;
  snapshot_date: string;
  // null means a fixed fee exists but cannot be reduced to one number; see
  // base_cost_note, which is required whenever this is null.
  base_monthly_cost: number | null;
  base_cost_note?: string;
  // Exactly one of these two is present, matching pricing_model.
  rates?: Record<RunnerClass, number>;
  credits_per_minute?: Record<RunnerClass, number>;
  usd_per_credit?: number;
  standard_runners_free_for_public_repos?: boolean;
  included_minutes_note?: string;
  // null means the vendor was verified to have no equivalent for that class.
  // A class absent from this map means nobody has checked yet.
  runner_class_equivalents?: Record<RunnerClass, string | null>;
  notes?: Record<RunnerClass, string>;
  needs_verification?: NeedsVerificationEntry[];
}

export interface PricingCatalog {
  catalog_version: string;
  disclaimer: string;
  vendors: Record<string, VendorEntry>;
}

export type RepoVisibility = "public" | "private";

export interface UsageProfile {
  owner: string;
  repo: string;
  window_days: number;
  sampled_days: number;
  measured_minutes: number;
  // Only measured_minutes is observed. Every monthly figure is that
  // measurement times this factor, and the two must never be reported apart.
  extrapolation_factor: number;
  sampled_run_count: number;
  sampled_job_count: number;
  max_runs_used: number;
  max_runs_auto: boolean;
  repo_visibility: RepoVisibility;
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
  free_on_public_repo?: true;
  // credit_based only.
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
  line_items: LineItem[];
  excluded_line_items: ExcludedLineItem[];
  plan_tier: string;
  snapshot_date: string;
  base_monthly_cost: number | null;
  base_cost_note?: string;
  // Derived, but part of the result rather than recomputed by every caller.
  usage_monthly_cost: number;
  // usage_monthly_cost + (base_monthly_cost ?? 0). A floor, not a figure,
  // when has_unmodeled_fees is true.
  total_monthly_cost: number;
  has_unmodeled_fees: boolean;
  excluded_monthly_minutes: number;
  // False whenever excluded_line_items is non-empty: this vendor could not
  // run the entire measured workload.
  is_like_for_like: boolean;
}

export interface CouldNotPriceEntry {
  vendor: string;
  reason: "unmapped_runner_class" | "unsupported_pricing_model";
  missing_runner_classes: RunnerClass[];
  detail: string;
}

export interface VendorRecord {
  vendor: string;
  is_current_vendor: boolean;
  pricing_model: PricingModel;
  plan_tier: string;
  snapshot_date: string;
  usage_monthly_cost: number;
  base_monthly_cost: number | null;
  total_monthly_cost: number;
  has_unmodeled_fees: boolean;
  has_uncertain_rates: boolean;
  is_like_for_like: boolean;
  line_items: LineItem[];
  excluded_line_items: ExcludedLineItem[];
  excluded_monthly_minutes: number;
  base_cost_note?: string;
  notes?: Record<RunnerClass, string>;
  needs_verification?: NeedsVerificationEntry[];
  included_minutes_note?: string;
  // Only present when excluded_line_items is non-empty. null when the
  // current vendor has no rate for the excluded classes either.
  excluded_cost_on_current_vendor?: number | null;
}

export interface VendorAttributedEntry {
  runner_class: RunnerClass;
  monthly_minutes: number;
  attributed_vendor: string;
}

export interface Comparison {
  generated_at: string;
  catalog_version: string;
  catalog_disclaimer: string;
  repo: string;
  current_vendor: string;
  current_vendor_monthly_cost: number;
  usage: {
    per_class_minutes_monthly: Record<RunnerClass, number>;
    low_confidence: boolean;
    no_measured_usage: boolean;
    sampled_days: number | null;
    measured_minutes: number | null;
    extrapolation_factor: number | null;
    short_sample: boolean;
    sampled_run_count: number | null;
    sampled_job_count: number | null;
    repo_visibility: RepoVisibility | null;
  };
  vendors: VendorRecord[];
  vendor_attributed_usage: VendorAttributedEntry[];
  could_not_price: CouldNotPriceEntry[];
  ordering_note: string;
}
