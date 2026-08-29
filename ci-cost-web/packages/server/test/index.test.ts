import { describe, expect, it } from "vitest";
import {
  corsOriginsFromEnv,
  requireGithubToken,
  resolveStaticFilePath,
} from "../src/index.js";

describe("requireGithubToken", () => {
  it("returns GITHUB_TOKEN when set", () => {
    expect(requireGithubToken({ GITHUB_TOKEN: "abc" })).toBe("abc");
  });

  it("falls back to GH_TOKEN", () => {
    expect(requireGithubToken({ GH_TOKEN: "xyz" })).toBe("xyz");
  });

  it("prefers GITHUB_TOKEN over GH_TOKEN when both are set", () => {
    expect(requireGithubToken({ GITHUB_TOKEN: "abc", GH_TOKEN: "xyz" })).toBe("abc");
  });

  it("throws with a readable message when neither is set", () => {
    expect(() => requireGithubToken({})).toThrow(/GITHUB_TOKEN|GH_TOKEN/);
  });
});

describe("corsOriginsFromEnv", () => {
  it("splits a comma-separated CORS_ORIGIN", () => {
    expect(corsOriginsFromEnv("https://a.example,https://b.example")).toEqual([
      "https://a.example",
      "https://b.example",
    ]);
  });

  it("trims whitespace around origins", () => {
    expect(corsOriginsFromEnv("https://a.example, https://b.example ")).toEqual([
      "https://a.example",
      "https://b.example",
    ]);
  });

  it("returns an empty list when unset", () => {
    expect(corsOriginsFromEnv(undefined)).toEqual([]);
  });
});

describe("resolveStaticFilePath", () => {
  const root = "/srv/web";

  it("joins a normal path under the web root", () => {
    expect(resolveStaticFilePath(root, "/assets/app.js")).toBe("/srv/web/assets/app.js");
  });

  it("falls back to index.html for the SPA route", () => {
    expect(resolveStaticFilePath(root, "/")).toBe("/srv/web/index.html");
    expect(resolveStaticFilePath(root, "/dashboard")).toBe("/srv/web/dashboard");
  });

  it("normalizes a path so .. cannot climb out of the web root", () => {
    expect(resolveStaticFilePath(root, "/../../etc/passwd")).toBe("/srv/web/etc/passwd");
    expect(resolveStaticFilePath(root, "/assets/../../secrets")).toBe("/srv/web/secrets");
  });
});
