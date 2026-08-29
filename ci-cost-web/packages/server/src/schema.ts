import { buildSchema, type GraphQLFieldResolver, type GraphQLSchema } from "graphql";

export const typeDefs = /* GraphQL */ `
  """
  A measured window of a repository's Actions usage.
  Only 'measuredMinutes' is observed; every monthly figure is that measurement
  multiplied by 'extrapolationFactor'.
  """
  type UsageProfile {
    owner: String!
    repo: String!
    repoVisibility: RepoVisibility!
    windowDays: Int!
    "Days of history the sample actually covered."
    sampledDays: Float!
    "Minutes actually observed. The only figure here that is a fact."
    measuredMinutes: Float!
    "How far the measured minutes were stretched to reach a month."
    extrapolationFactor: Float
    sampledRunCount: Int!
    sampledJobCount: Int!
    maxRunsUsed: Int!
    maxRunsAuto: Boolean!
    "True when the run cap was hit, so the window may hold unsampled runs."
    windowPossiblyTruncated: Boolean!
    estimatedRunsPerDay: Float
    "True when the observed history is too short to trust."
    lowConfidence: Boolean!
    perClassMinutesSampled: [RunnerClassMinutes!]!
    perClassMinutesMonthly: [RunnerClassMinutes!]!
  }

  enum RepoVisibility {
    public
    private
  }

  type RunnerClassMinutes {
    runnerClass: String!
    minutes: Float!
  }

  enum PricingModel {
    per_minute_by_runner_class
    credit_based
    self_hosted_compute_estimate
  }

  type LineItem {
    runnerClass: String!
    monthlyMinutes: Float!
    ratePerMinute: Float!
    monthlyCost: Float!
    creditsPerMinute: Float
    monthlyCredits: Float
    "True when this line is zero because the repo is public, not because the rate is zero."
    freeOnPublicRepo: Boolean
  }

  "Minutes this vendor was verified not to be able to run."
  type ExcludedLineItem {
    runnerClass: String!
    monthlyMinutes: Float!
  }

  type VendorEstimate {
    vendor: String!
    pricingModel: PricingModel!
    planTier: String!
    sourceUrl: String!
    snapshotDate: String!
    "Null means a real fixed fee the catalog cannot state."
    baseMonthlyCost: Float
    baseCostNote: String
    lineItems: [LineItem!]!
    excludedLineItems: [ExcludedLineItem!]!
    usageMonthlyCost: Float!
    "Usage plus the fixed fee. A floor, not a figure, when hasUnmodeledFees."
    totalMonthlyCost: Float!
    hasUnmodeledFees: Boolean!
    excludedMonthlyMinutes: Float!
    "False when this vendor cannot run part of the measured workload."
    isLikeForLike: Boolean!
    "True when the catalog entry is unverified against the vendor's own pricing page."
    needsVerification: Boolean!
  }

  type Estimate {
    catalogVersion: String!
    disclaimer: String!
    usageProfile: UsageProfile!
    "Every vendor, ordered by total cost. Ordering is not a ranking."
    vendors: [VendorEstimate!]!
  }

  type Vendor {
    id: String!
    pricingModel: PricingModel!
    planTier: String!
    sourceUrl: String!
    snapshotDate: String!
    needsVerification: Boolean!
  }

  type Query {
    "Sample a repository's run history and price it against every vendor."
    estimate(repo: String!, windowDays: Int = 30): Estimate!
    "The vendors in the bundled catalog snapshot."
    vendors: [Vendor!]!
    catalogVersion: String!
  }
`;

// Attaches resolvers directly onto the built schema's fields rather than
// pulling in @graphql-tools/schema, which loads its own "graphql" instance
// under vitest and trips "Cannot use GraphQLObjectType from another realm".
export function createExecutableSchema(resolvers: {
  Query: Record<string, GraphQLFieldResolver<unknown, unknown>>;
}): GraphQLSchema {
  const schema = buildSchema(typeDefs);
  const queryType = schema.getQueryType();
  if (!queryType) {
    throw new Error("Schema has no Query type.");
  }
  const fields = queryType.getFields();
  for (const [name, resolve] of Object.entries(resolvers.Query)) {
    const field = fields[name];
    if (field) {
      field.resolve = resolve;
    }
  }
  return schema;
}
