export type RepoVisibility = "public" | "private";

export type PricingModel =
  | "per_minute_by_runner_class"
  | "credit_based"
  | "self_hosted_compute_estimate";

export interface RunnerClassMinutes {
  runnerClass: string;
  minutes: number;
}

export interface UsageProfile {
  owner: string;
  repo: string;
  repoVisibility: RepoVisibility;
  windowDays: number;
  sampledDays: number;
  measuredMinutes: number;
  extrapolationFactor: number | null;
  sampledRunCount: number;
  sampledJobCount: number;
  maxRunsUsed: number;
  maxRunsAuto: boolean;
  windowPossiblyTruncated: boolean;
  estimatedRunsPerDay: number | null;
  lowConfidence: boolean;
  perClassMinutesSampled: RunnerClassMinutes[];
  perClassMinutesMonthly: RunnerClassMinutes[];
}

export interface LineItem {
  runnerClass: string;
  monthlyMinutes: number;
  ratePerMinute: number;
  monthlyCost: number;
  creditsPerMinute: number | null;
  monthlyCredits: number | null;
  freeOnPublicRepo: boolean | null;
}

export interface ExcludedLineItem {
  runnerClass: string;
  monthlyMinutes: number;
}

export interface VendorEstimate {
  vendor: string;
  pricingModel: PricingModel;
  planTier: string;
  sourceUrl: string;
  snapshotDate: string;
  baseMonthlyCost: number | null;
  baseCostNote: string | null;
  lineItems: LineItem[];
  excludedLineItems: ExcludedLineItem[];
  usageMonthlyCost: number;
  totalMonthlyCost: number;
  hasUnmodeledFees: boolean;
  excludedMonthlyMinutes: number;
  isLikeForLike: boolean;
  needsVerification: boolean;
}

export interface Estimate {
  catalogVersion: string;
  disclaimer: string;
  usageProfile: UsageProfile;
  vendors: VendorEstimate[];
}

const ESTIMATE_QUERY = /* GraphQL */ `
  query Estimate($repo: String!, $windowDays: Int!) {
    estimate(repo: $repo, windowDays: $windowDays) {
      catalogVersion
      disclaimer
      usageProfile {
        owner
        repo
        repoVisibility
        windowDays
        sampledDays
        measuredMinutes
        extrapolationFactor
        sampledRunCount
        sampledJobCount
        maxRunsUsed
        maxRunsAuto
        windowPossiblyTruncated
        estimatedRunsPerDay
        lowConfidence
        perClassMinutesSampled {
          runnerClass
          minutes
        }
        perClassMinutesMonthly {
          runnerClass
          minutes
        }
      }
      vendors {
        vendor
        pricingModel
        planTier
        sourceUrl
        snapshotDate
        baseMonthlyCost
        baseCostNote
        lineItems {
          runnerClass
          monthlyMinutes
          ratePerMinute
          monthlyCost
          creditsPerMinute
          monthlyCredits
          freeOnPublicRepo
        }
        excludedLineItems {
          runnerClass
          monthlyMinutes
        }
        usageMonthlyCost
        totalMonthlyCost
        hasUnmodeledFees
        excludedMonthlyMinutes
        isLikeForLike
        needsVerification
      }
    }
  }
`;

export interface EstimateErrorExtensions {
  status?: number;
  labels?: string[];
  vendor?: string;
  runnerClasses?: string[];
}

export class EstimateError extends Error {
  code: string;
  extensions: EstimateErrorExtensions;

  constructor(code: string, message: string, extensions: EstimateErrorExtensions = {}) {
    super(message);
    this.name = "EstimateError";
    this.code = code;
    this.extensions = extensions;
  }
}

interface GraphQlErrorPayload {
  message: string;
  extensions?: { code?: string } & EstimateErrorExtensions;
}

interface GraphQlResponseBody {
  data?: { estimate?: Estimate };
  errors?: GraphQlErrorPayload[];
}

export async function fetchEstimate(repo: string, windowDays: number): Promise<Estimate> {
  const response = await fetch("/graphql", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      query: ESTIMATE_QUERY,
      variables: { repo, windowDays },
    }),
  });

  let body: GraphQlResponseBody;
  try {
    body = (await response.json()) as GraphQlResponseBody;
  } catch {
    throw new EstimateError("INTERNAL", `Server returned an unreadable response (HTTP ${response.status}).`);
  }

  if (body.errors && body.errors.length > 0) {
    const [first] = body.errors;
    const { code, ...extensions } = first!.extensions ?? {};
    throw new EstimateError(code ?? "INTERNAL", first!.message, extensions);
  }

  if (!response.ok || !body.data?.estimate) {
    throw new EstimateError("INTERNAL", `Server request failed (HTTP ${response.status}).`);
  }

  return body.data.estimate;
}
