import { Fragment, useState } from "react";
import { EstimateError, fetchEstimate, type Estimate } from "./api.js";
import { copyForErrorCode } from "./errorCopy.js";
import { formatCurrency } from "./format.js";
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
  const [queryRepo, setQueryRepo] = useState("");
  const [openVendor, setOpenVendor] = useState<string | null>(null);
  const [lastSubmission, setLastSubmission] = useState<{ repo: string; windowDays: number } | null>(
    null,
  );

  async function runEstimate(repo: string, windowDays: number) {
    setLastSubmission({ repo, windowDays });
    setState({ status: "sampling" });
    try {
      const estimate = await fetchEstimate(repo, windowDays);
      setOpenVendor(estimate.vendors.some((vendor) => vendor.vendor === "starsling") ? "starsling" : null);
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

  const catalogVersion = state.status === "success" ? state.estimate.catalogVersion : null;

  function tieDetails(estimate: Estimate) {
    const formattedTotals = estimate.vendors.map((vendor) => formatCurrency(vendor.totalMonthlyCost));
    const counts = new Map<string, number>();
    const firstIndexes = new Map<string, number>();
    formattedTotals.forEach((total, index) => {
      counts.set(total, (counts.get(total) ?? 0) + 1);
      if (!firstIndexes.has(total)) firstIndexes.set(total, index);
    });
    return formattedTotals.map((total, index) => ({
      count: counts.get(total) ?? 1,
      first: firstIndexes.get(total) === index,
    }));
  }

  return (
    <div className={`app app--${state.status}`}>
      <header className="site-header">
        <div className="content-column site-header-content">
          <span className="wordmark font-display">ci-cost</span>
          <span className="catalog-label font-data">
            {catalogVersion ? `catalog v${catalogVersion}` : "versioned rate catalog"}
          </span>
        </div>
      </header>

      <div className="query-band">
        <div className="content-column">
          <RepoInput
            loading={state.status === "sampling"}
            onSubmit={runEstimate}
            repo={queryRepo}
            onRepoChange={setQueryRepo}
            autoFocus={state.status === "idle"}
          />
        </div>
      </div>

      {state.status === "idle" && (
        <main className="idle-state content-column">
          <h1 className="font-display">What does this repo's CI cost?</h1>
          <p className="font-prose idle-intro">
            ci-cost measures the Actions minutes this repository actually used, then prices that same
            workload against every vendor in a versioned catalog.
          </p>
          <p className="font-prose idle-detail">
            Reads the last 30 days of Actions runs and prices the measured minutes against every vendor in the catalog.
          </p>
          <div className="idle-confidence-bar" data-testid="idle-confidence-bar" aria-hidden="true" />
          <div className="idle-confidence-labels font-data" aria-hidden="true">
            <span>measured</span>
            <span>extrapolated</span>
          </div>
          <div className="example-repos" aria-label="Example repositories">
            {[
              "actions/checkout",
              "nwelde/ci-cost",
              "facebook/react",
            ].map((repo) => (
              <button
                key={repo}
                type="button"
                className="example-repo font-data"
                aria-label={`Use example ${repo}`}
                onClick={() => setQueryRepo(repo)}
              >
                {repo}
              </button>
            ))}
          </div>
        </main>
      )}

      {state.status === "sampling" && (
        <main className="sampling-state content-column" aria-live="polite">
          <p className="font-display">Sampling run history…</p>
          <span className="font-prose">Fetching completed jobs and measuring runner time.</span>
          <SamplingLoader />
        </main>
      )}

      {state.status === "no_runs" && (
        <main className="empty-state content-column">
          <div className="error-code font-data">NO_RUNS</div>
          <h1 className="font-display">No sample was taken, so there is nothing to price</h1>
          <p className="font-prose">
            No Actions runs in the last 30 days. Try a longer window, or a repo that runs CI.
          </p>
          <div className="empty-confidence-bar" aria-hidden="true" />
          <div className="empty-confidence-label font-data">no measurement</div>
        </main>
      )}

      {state.status === "error" && (
        <ErrorNotice code={state.code} message={state.message} onRetry={retry} />
      )}

      {state.status === "success" && (
        <main className="results">
          {state.estimate.usageProfile.lowConfidence && (
            <div className="low-confidence-band">
              <p className="low-confidence-banner content-column font-prose">
                Sampled {state.estimate.usageProfile.sampledDays} days of history. Monthly figures are that sample
                multiplied by {Math.round(state.estimate.usageProfile.extrapolationFactor ?? 1)}.
              </p>
            </div>
          )}
          <MeasuredSummary usageProfile={state.estimate.usageProfile} />
          <section className="ledger-band">
            <div className="content-column ledger">
              <div className="ledger-header">
                <span className="font-data">vendor</span>
                <span className="font-prose">Order is for output stability, not a ranking.</span>
                <span className="font-data">monthly</span>
              </div>
              {state.estimate.vendors.map((vendor, index) => {
                const tie = tieDetails(state.estimate)[index];
                return (
                  <Fragment key={vendor.vendor}>
                    {tie && tie.count > 1 && tie.first && (
                      <div className="tie-caption font-data">
                        {tie.count} vendors price this workload identically — order within the tie is arbitrary
                      </div>
                    )}
                    <VendorRow
                      vendor={vendor}
                      usageProfile={state.estimate.usageProfile}
                      expanded={openVendor === vendor.vendor}
                      onToggle={() => setOpenVendor((current) => (current === vendor.vendor ? null : vendor.vendor))}
                      tied={(tie?.count ?? 1) > 1}
                      rowIndex={index}
                    />
                  </Fragment>
                );
              })}
            </div>
          </section>
          <footer className="site-footer content-column">
            <p className="font-prose">{state.estimate.disclaimer}</p>
            <p className="font-data">catalog v{state.estimate.catalogVersion}</p>
          </footer>
          <span className="sr-only">Estimate for {state.repo}</span>
        </main>
      )}
    </div>
  );
}
