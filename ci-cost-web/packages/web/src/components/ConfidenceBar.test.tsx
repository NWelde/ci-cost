// Tests for the signature <ConfidenceBar> element — see
// ci-cost-web/plan/04-design-system.md, "Signature element — the confidence bar",
// and its "Motion" section's no-count-up-animation line.
//
// ConfidenceBar does not exist yet (packages/web/src/components/ConfidenceBar.tsx).
// This file fixes its public DOM contract so the eventual implementation has an
// unambiguous target. Running this file today must fail with a "Cannot find
// module './ConfidenceBar'" style error, not a bug in the test itself.
//
// ------------------------------------------------------------------------
// Chosen public contract (implementation MUST match this exactly):
// ------------------------------------------------------------------------
// Named export `ConfidenceBar` from "./ConfidenceBar", props:
//   { extrapolationFactor: number; truncated: boolean; lowConfidence: boolean }
//
// Rendered DOM shape:
//
//   <div
//     data-testid="confidence-bar"
//     class="confidence-bar"                                  (+ "confidence-bar--low" when lowConfidence)
//     data-low-confidence={lowConfidence ? "true" : "false"}   (marker a caller keys off for --ink-muted text)
//     data-truncated={truncated ? "true" : "false"}
//     style={{ height: lowConfidence ? "3px" : "6px" }}
//   >
//     <div
//       data-testid="confidence-bar-solid"
//       style={{ width: "<100/extrapolationFactor>%", background: "var(--measured)" }}
//     />
//     <div
//       data-testid="confidence-bar-hatched"
//       style={{ width: "<remainder>%", backgroundImage: "var(--hatch-extrapolated)" }}
//     />
//     {truncated && (
//       <div
//         data-testid="confidence-bar-tick"
//         style={{ background: "var(--excluded)" }}
//       />
//     )}
//   </div>
//
// - Split: solid width = 100 / extrapolationFactor (%); hatched width = the remainder
//   (100 - solid), so solid + hatched === 100 always.
// - Height: 6px normally, 3px when lowConfidence. Also exposed as data-low-confidence
//   so a caller can key a companion dollar figure's color off it without parsing style.
// - Tick: rendered only when truncated, styled with var(--excluded), and positioned at
//   the right edge of the bar (right: 0 in its inline style, with the bar itself
//   position: relative so an absolutely-positioned tick anchors to it).
// - Colors always reference the design tokens via var(...), never a literal hex.
// - No inline transition/animation property on the solid-fill element (the split must
//   render at its final width immediately, per the Motion section).

import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { ConfidenceBar } from "./ConfidenceBar.js";

function getParts() {
  const bar = screen.getByTestId("confidence-bar");
  const solid = screen.getByTestId("confidence-bar-solid");
  const hatched = screen.getByTestId("confidence-bar-hatched");
  return { bar, solid, hatched };
}

function widthPercent(el: HTMLElement): number {
  const raw = el.style.width;
  const match = raw.match(/^(-?\d+(?:\.\d+)?)%$/);
  expect(match, `expected a bare percentage width, got "${raw}"`).toBeTruthy();
  return Number(match![1]);
}

describe("ConfidenceBar — split reflects 1/extrapolationFactor", () => {
  const cases: Array<[factor: number, solidPercent: number]> = [
    [1.2, 100 / 1.2],
    [9.7, 100 / 9.7],
    [23, 100 / 23],
  ];

  for (const [factor, expectedSolid] of cases) {
    it(`factor ${factor}: solid = ${expectedSolid.toFixed(2)}%, hatched = remainder`, () => {
      render(
        <ConfidenceBar extrapolationFactor={factor} truncated={false} lowConfidence={false} />,
      );
      const { solid, hatched } = getParts();

      const solidPct = widthPercent(solid);
      const hatchedPct = widthPercent(hatched);

      expect(solidPct).toBeCloseTo(expectedSolid, 1);
      expect(hatchedPct).toBeCloseTo(100 - expectedSolid, 1);
      // The two shares must always sum to a full bar.
      expect(solidPct + hatchedPct).toBeCloseTo(100, 1);
    });
  }
});

describe("ConfidenceBar — height and low-confidence marker", () => {
  it("lowConfidence=false renders a 6px-tall bar with no low-confidence marker", () => {
    render(<ConfidenceBar extrapolationFactor={9.7} truncated={false} lowConfidence={false} />);
    const { bar } = getParts();

    expect(bar.style.height).toBe("6px");
    expect(bar.getAttribute("data-low-confidence")).toBe("false");
    expect(bar.className.split(/\s+/)).not.toContain("confidence-bar--low");
  });

  it("lowConfidence=true renders a 3px-tall bar with a low-confidence marker", () => {
    render(<ConfidenceBar extrapolationFactor={9.7} truncated={false} lowConfidence={true} />);
    const { bar } = getParts();

    expect(bar.style.height).toBe("3px");
    expect(bar.getAttribute("data-low-confidence")).toBe("true");
    expect(bar.className.split(/\s+/)).toContain("confidence-bar--low");
  });
});

describe("ConfidenceBar — truncated tick", () => {
  it("truncated=true renders a right-edge tick styled with --excluded", () => {
    render(<ConfidenceBar extrapolationFactor={9.7} truncated={true} lowConfidence={false} />);

    const tick = screen.getByTestId("confidence-bar-tick");
    expect(tick).toBeInTheDocument();
    expect(tick.style.background).toMatch(/var\(\s*--excluded\s*\)/);
    // Positioned at the bar's right edge.
    expect(tick.style.right).toBe("0px");

    const { bar } = getParts();
    expect(bar.getAttribute("data-truncated")).toBe("true");
  });

  it("truncated=false renders no tick element", () => {
    render(<ConfidenceBar extrapolationFactor={9.7} truncated={false} lowConfidence={false} />);

    expect(screen.queryByTestId("confidence-bar-tick")).not.toBeInTheDocument();

    const { bar } = getParts();
    expect(bar.getAttribute("data-truncated")).toBe("false");
  });
});

describe("ConfidenceBar — colors come from design tokens, not literal hex", () => {
  it("solid fill references var(--measured), not a hardcoded hex", () => {
    render(<ConfidenceBar extrapolationFactor={9.7} truncated={false} lowConfidence={false} />);
    const { solid } = getParts();

    expect(solid.style.background).toMatch(/var\(\s*--measured\s*\)/);
    expect(solid.style.background).not.toMatch(/#[0-9a-fA-F]{3,8}/);
  });

  it("hatched fill references var(--hatch-extrapolated) (built from --measured), not a hardcoded hex", () => {
    render(<ConfidenceBar extrapolationFactor={9.7} truncated={false} lowConfidence={false} />);
    const { hatched } = getParts();

    const bg = hatched.style.backgroundImage || hatched.style.background;
    expect(bg).toMatch(/var\(\s*--hatch-extrapolated\s*\)/);
    expect(bg).not.toMatch(/#[0-9a-fA-F]{3,8}/);
  });
});

describe("ConfidenceBar — no count-up animation on the split", () => {
  it("the solid-fill element carries no inline transition or animation property", () => {
    render(<ConfidenceBar extrapolationFactor={9.7} truncated={false} lowConfidence={false} />);
    const { solid } = getParts();

    expect(solid.style.transition).toBeFalsy();
    expect(solid.style.animation).toBeFalsy();
    expect(solid.style.transitionProperty).toBeFalsy();
  });

  it("the hatched-fill element carries no inline transition or animation property either", () => {
    render(<ConfidenceBar extrapolationFactor={9.7} truncated={false} lowConfidence={false} />);
    const { hatched } = getParts();

    expect(hatched.style.transition).toBeFalsy();
    expect(hatched.style.animation).toBeFalsy();
  });
});
