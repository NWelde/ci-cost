import { buildSchema } from "graphql";
import { describe, expect, it } from "vitest";
import { typeDefs } from "../src/schema.js";

describe("typeDefs", () => {
  it("parses as valid GraphQL SDL", () => {
    expect(() => buildSchema(typeDefs)).not.toThrow();
  });

  it("declares Query.estimate with a default windowDays of 30", () => {
    const schema = buildSchema(typeDefs);
    const queryType = schema.getQueryType();
    const field = queryType?.getFields().estimate;
    expect(field).toBeDefined();
    const windowDaysArg = field?.args.find((a) => a.name === "windowDays");
    expect(windowDaysArg?.defaultValue).toBe(30);
  });

  it("declares no mutations", () => {
    const schema = buildSchema(typeDefs);
    expect(schema.getMutationType()).toBeUndefined();
  });

  it("marks baseMonthlyCost nullable on VendorEstimate", () => {
    const schema = buildSchema(typeDefs);
    const vendorEstimate = schema.getType("VendorEstimate");
    // @ts-expect-error getFields exists on object types at runtime
    const field = vendorEstimate?.getFields().baseMonthlyCost;
    expect(String(field?.type)).toBe("Float");
  });
});
