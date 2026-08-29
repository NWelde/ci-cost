import type { UsageProfile } from "../api.js";
import { formatCount, formatDays, formatFactor } from "../format.js";
import { ConfidenceBar } from "./ConfidenceBar.js";

export interface MeasuredSummaryProps {
  usageProfile: UsageProfile;
}

export function MeasuredSummary({ usageProfile }: MeasuredSummaryProps) {
  const {
    measuredMinutes,
    sampledDays,
    sampledRunCount,
    sampledJobCount,
    repoVisibility,
    extrapolationFactor,
    windowPossiblyTruncated,
    lowConfidence,
  } = usageProfile;

  const factor = extrapolationFactor ?? 1;
  const measuredShare = 100 / Math.max(factor, 1);

  return (
    <section className="finding-band measured-summary">
      <div className="content-column">
        <h1 className="finding-headline font-display">
          {usageProfile.owner}/{usageProfile.repo} burned {formatCount(measuredMinutes)} CI minutes over{" "}
          {formatDays(sampledDays)} days
        </h1>
        <p className="finding-method font-data">
          measured over {formatDays(sampledDays)} days · {formatCount(sampledRunCount)} runs ·{" "}
          {formatCount(sampledJobCount)} jobs · {repoVisibility} repo
        </p>

        <ConfidenceBar
          extrapolationFactor={factor}
          truncated={windowPossiblyTruncated}
          lowConfidence={lowConfidence}
          prominent
        />
        <div className="confidence-labels font-data" aria-hidden="true">
          <span className="confidence-label-measured" style={{ width: `${measuredShare}%` }}>
            measured
          </span>
          <span>extrapolated</span>
        </div>

        <div className={`multiplier-line${lowConfidence ? " multiplier-line--low" : ""}`}>
          <strong className="font-display">
            {lowConfidence
              ? `×${formatFactor(factor)} to reach a month · low confidence`
              : `Every total below is that measurement ×${formatFactor(factor)}`}
          </strong>
          {lowConfidence && (
            <span className="multiplier-note font-prose">
              {formatCount(measuredShare)}% of the month was observed. Totals are dimmed for that reason.
            </span>
          )}
          {windowPossiblyTruncated && (
            <span className="flag-pair">
              <span className="flag-chip flag-chip--excluded">SAMPLE TRUNCATED</span>
              <span className="flag-note font-data">
                {formatCount(usageProfile.maxRunsUsed)} runs is the sampler's cap
              </span>
            </span>
          )}
        </div>
        <span className="sr-only">×{formatFactor(factor)} to reach a month</span>
      </div>
    </section>
  );
}
