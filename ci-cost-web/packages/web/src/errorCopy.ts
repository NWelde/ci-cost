import type { EstimateErrorExtensions } from "./api.js";

// Mirrors plan/03-graphql-api.md's error-code table. Copy is derived from
// `code` and the typed `extensions` fields, never from the server's free-text
// `message` — a server message change must never silently change what the UI
// says.
const GENERIC_ERROR_COPY = "Something went wrong.";

export function copyForErrorCode(code: string, extensions: EstimateErrorExtensions = {}): string {
  switch (code) {
    case "INVALID_REPO":
      return "Enter a repository as owner/repo.";
    case "INVALID_WINDOW":
      return "Choose a window between 1 and 90 days.";
    case "GITHUB_NOT_FOUND":
      return "No repository by that name, or this deployment's token can't see it.";
    case "GITHUB_RATE_LIMITED":
      return "GitHub is rate-limiting this token. Try again in a few minutes.";
    case "GITHUB_ERROR":
      return extensions.status
        ? `GitHub returned an error (HTTP ${extensions.status}).`
        : "GitHub returned an error.";
    case "UNRECOGNIZED_RUNNER_LABEL":
      return extensions.labels && extensions.labels.length > 0
        ? `This repo uses a runner label ci-cost doesn't know: ${extensions.labels.join(", ")}.`
        : GENERIC_ERROR_COPY;
    case "UNMAPPED_RUNNER_CLASS":
      return extensions.vendor && extensions.runnerClasses && extensions.runnerClasses.length > 0
        ? `"${extensions.vendor}" has no entry for ${extensions.runnerClasses.join(", ")}, so it can't be priced against this repo.`
        : GENERIC_ERROR_COPY;
    default:
      return GENERIC_ERROR_COPY;
  }
}
