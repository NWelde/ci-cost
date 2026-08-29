// The signature element from plan/04-design-system.md — one bar, rendered
// under the measured summary and under every vendor's dollar figure, so the
// eye learns it once and reads every total through it.

export interface ConfidenceBarProps {
  extrapolationFactor: number;
  truncated: boolean;
  lowConfidence: boolean;
}

export function ConfidenceBar({
  extrapolationFactor,
  truncated,
  lowConfidence,
}: ConfidenceBarProps) {
  const solidPercent = 100 / extrapolationFactor;
  const hatchedPercent = 100 - solidPercent;

  return (
    <div
      data-testid="confidence-bar"
      className={lowConfidence ? "confidence-bar confidence-bar--low" : "confidence-bar"}
      data-low-confidence={lowConfidence ? "true" : "false"}
      data-truncated={truncated ? "true" : "false"}
      style={{
        position: "relative",
        display: "flex",
        width: "100%",
        height: lowConfidence ? "3px" : "6px",
      }}
    >
      <div
        data-testid="confidence-bar-solid"
        style={{
          width: `${solidPercent}%`,
          background: "var(--measured)",
        }}
      />
      <div
        data-testid="confidence-bar-hatched"
        style={{
          width: `${hatchedPercent}%`,
          backgroundImage: "var(--hatch-extrapolated)",
        }}
      />
      {truncated && (
        <div
          data-testid="confidence-bar-tick"
          style={{
            position: "absolute",
            top: 0,
            right: 0,
            width: "2px",
            height: "100%",
            background: "var(--excluded)",
          }}
        />
      )}
    </div>
  );
}
