// Field names mirror the Python JSON exactly (see plan/01-pricing-core.md) so a
// usage-profile.json emitted by the CLI loads here with no translation layer.
// PricingCatalog / VendorEntry mirror skills/ci-cost/references/pricing-catalog.json verbatim.

export type RunnerClass = string;

export type PricingModel =
  | "per_minute_by_runner_class"
  | "credit_based"
  | "self_hosted_compute_estimate";

export type RepoVisibility = "public" | "private";

export interface RunnerClassMinutes {
  runner_class: RunnerClass;
  minutes: number;
}

export interface UsageProfile {
  owner: string;
  repo: string;
  repo_visibility: RepoVisibility;
  window_days: number;
  sampled_days: number;
  measured_minutes: number;
  // 30 / sampled_days. Never folded into measured_minutes.
  extrapolation_factor: number | null;
  sampled_run_count: number;
  sampled_job_count: number;
  max_runs_used: number;
  max_runs_auto: boolean;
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
  credits_per_minute?: number;
  monthly_credits?: number;
  // true when this line is zero because the repo is public, not because the rate is zero.
  free_on_public_repo?: boolean;
}

export interface ExcludedLineItem {
  runner_class: RunnerClass;
  monthly_minutes: number;
}

export interface NeedsVerificationIssue {
  runner_class: RunnerClass;
  issue: string;
}

export interface VendorEntry {
  pricing_model: PricingModel;
  plan_tier: string;
  source_url: string;
  snapshot_date: string;
  // null is a real fixed fee the catalog cannot state, distinct from 0.
  base_monthly_cost: number | null;
  base_cost_note?: string;
  usd_per_credit?: number;
  standard_runners_free_for_public_repos?: boolean;
  rates: Record<RunnerClass, number>;
  // key absent = nobody checked; value null = verified not offered; value
  // string = the vendor's own name for that class.
  runner_class_equivalents?: Record<RunnerClass, string | null>;
  needs_verification?: NeedsVerificationIssue[];
}

export interface PricingCatalog {
  catalog_version: string;
  disclaimer: string;
  vendors: Record<string, VendorEntry>;
}

export interface VendorCostResult {
  vendor: string;
  pricing_model: PricingModel;
  plan_tier: string;
  source_url: string;
  snapshot_date: string;
  base_monthly_cost: number | null;
  base_cost_note?: string;
  line_items: LineItem[];
  excluded_line_items: ExcludedLineItem[];
  usage_monthly_cost: number;
  total_monthly_cost: number;
  has_unmodeled_fees: boolean;
  excluded_monthly_minutes: number;
  is_like_for_like: boolean;
  needs_verification: boolean;
}

export interface Comparison {
  catalog_version: string;
  disclaimer: string;
  usage_profile: UsageProfile;
  vendors: VendorCostResult[];
}
