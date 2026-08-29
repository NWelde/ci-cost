import { useState } from "react";
import { EstimateError, fetchEstimate, type Estimate } from "./api.js";
import { copyForErrorCode } from "./errorCopy.js";
import { RepoInput } from "./components/RepoInput.js";
import { MeasuredSummary } from "./components/MeasuredSummary.js";
import { VendorRow } from "./components/VendorRow.js";
import { ErrorNotice } from "./components/ErrorNotice.js";
import { SamplingLoader } from "./components/SamplingLoader.js";

type State =
  | { status: "idle" }
  | { status: "sampling" }
  | { status: "no_runs" }
  | { status: "error"; code: string; message: string }
  | { status: "success"; estimate: Estimate; repo: string };

export function App() {
  const [state, setState] = useState<State>({ status: "idle" });
  const [lastSubmission, setLastSubmission] = useState<{ repo: string; windowDays: number } | null>(
    null,
  );

  async function runEstimate(repo: string, windowDays: number) {
    setLastSubmission({ repo, windowDays });
    setState({ status: "sampling" });
    try {
      const estimate = await fetchEstimate(repo, windowDays);
      setState({ status: "success", estimate, repo });
    } catch (error) {
      if (error instanceof EstimateError && error.code === "NO_RUNS") {
        setState({ status: "no_runs" });
        return;
      }
      const code = error instanceof EstimateError ? error.code : "INTERNAL";
      const extensions = error instanceof EstimateError ? error.extensions : {};
      setState({ status: "error", code, message: copyForErrorCode(code, extensions) });
    }
  }

  function retry() {
    if (lastSubmission) {
      void runEstimate(lastSubmission.repo, lastSubmission.windowDays);
    }
  }

  return (
    <div className="app">
      <RepoInput loading={state.status === "sampling"} onSubmit={runEstimate} />

      {state.status === "idle" && (
        <p className="font-prose">
          Reads the last 30 days of Actions runs and prices the measured minutes against every
          vendor in the catalog.
        </p>
      )}

      {state.status === "sampling" && (
        <div aria-live="polite">
          <p className="font-prose">Sampling run history…</p>
          <SamplingLoader />
        </div>
      )}

      {state.status === "no_runs" && (
        <p className="font-prose">
          No Actions runs in the last 30 days. Try a longer window, or a repo that runs CI.
        </p>
      )}

      {state.status === "error" && (
        <ErrorNotice code={state.code} message={state.message} onRetry={retry} />
      )}

      {state.status === "success" && (
        <div className="results">
          <h1 className="font-display">Estimate for {state.repo}</h1>
          {state.estimate.usageProfile.lowConfidence && (
            <p className="font-prose">
              Sampled {state.estimate.usageProfile.sampledDays} days of history. Monthly figures
              are that sample multiplied by {state.estimate.usageProfile.extrapolationFactor}.
            </p>
          )}
          <MeasuredSummary usageProfile={state.estimate.usageProfile} />
          {state.estimate.vendors.map((vendor) => (
            <VendorRow key={vendor.vendor} vendor={vendor} usageProfile={state.estimate.usageProfile} />
          ))}
          <footer className="font-data">
            <p>{state.estimate.disclaimer}</p>
            <p>catalog v{state.estimate.catalogVersion}</p>
          </footer>
        </div>
      )}
    </div>
  );
}
