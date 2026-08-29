// The signature element from plan/04-design-system.md — one bar, rendered
// under the measured summary and under every vendor's dollar figure, so the
// eye learns it once and reads every total through it.

export interface ConfidenceBarProps {
  extrapolationFactor: number;
  truncated: boolean;
  lowConfidence: boolean;
  prominent?: boolean;
}

export function ConfidenceBar({
  extrapolationFactor,
  truncated,
  lowConfidence,
  prominent = false,
}: ConfidenceBarProps) {
  const safeFactor = Math.max(extrapolationFactor, 1);
  const solidPercent = 100 / safeFactor;
  const hatchedPercent = 100 - solidPercent;
  const height = prominent ? (lowConfidence ? "4px" : "18px") : lowConfidence ? "3px" : "6px";

  return (
    <div
      data-testid="confidence-bar"
      className={`confidence-bar${prominent ? " confidence-bar--prominent" : ""}${lowConfidence ? " confidence-bar--low" : ""}`}
      data-low-confidence={lowConfidence ? "true" : "false"}
      data-truncated={truncated ? "true" : "false"}
      style={{
        position: "relative",
        display: "flex",
        width: "100%",
        height,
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
          title="Sample hit the run cap; the window may hold runs that weren't measured."
        />
      )}
    </div>
  );
}
