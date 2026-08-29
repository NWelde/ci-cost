import type { UsageProfile } from "../api.js";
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

  return (
    <div className="measured-summary">
      <dl>
        <dt>Measured minutes</dt>
        <dd>{measuredMinutes}</dd>
        <dt>Sampled days</dt>
        <dd>{sampledDays}</dd>
        <dt>Sampled runs</dt>
        <dd>{sampledRunCount}</dd>
        <dt>Sampled jobs</dt>
        <dd>{sampledJobCount}</dd>
        <dt>Visibility</dt>
        <dd>{repoVisibility}</dd>
      </dl>
      {extrapolationFactor !== null && <p>×{extrapolationFactor} to reach a month</p>}
      <ConfidenceBar
        extrapolationFactor={extrapolationFactor ?? 1}
        truncated={windowPossiblyTruncated}
        lowConfidence={lowConfidence}
      />
    </div>
  );
}
