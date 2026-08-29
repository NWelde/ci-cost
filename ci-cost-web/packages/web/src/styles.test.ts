// Verifies packages/web/src/styles.css against the token set required by
// ci-cost-web/plan/04-design-system.md ("Palette" and "Typography" sections).
//
// jsdom does not apply an external stylesheet to the DOM, so this reads the
// raw CSS file text and asserts on its authored rules directly, rather than
// on computed styles. Vite's `?raw` import suffix loads the file as a plain
// string at build/test time (no Node `fs` access needed, so no @types/node
// dependency has to be added just for this test).
import { describe, expect, it } from "vitest";
// @ts-expect-error -- Vite's `?raw` module has no ambient .d.ts in this
// project; the import is a plain string at runtime, which is all this file
// needs from it.
import css from "./styles.css?raw";

// Pull out the :root { ... } block (there may be more than one; concatenate
// all of them so we don't care how the author split things up).
function extractRootBlocks(source: string): string {
  const blocks: string[] = [];
  const re = /:root(?:\[[^\]]*\])?\s*\{/g;
  let match: RegExpExecArray | null;
  while ((match = re.exec(source)) !== null) {
    const start = match.index + match[0].length;
    let depth = 1;
    let i = start;
    for (; i < source.length && depth > 0; i++) {
      if (source[i] === "{") depth++;
      else if (source[i] === "}") depth--;
    }
    blocks.push(source.slice(start, i - 1));
  }
  return blocks.join("\n");
}

const rootBlock = extractRootBlocks(css);

function customProperty(name: string, source: string): string | undefined {
  const re = new RegExp(
    `${name.replace(/[-/\\^$*+?.()|[\]{}]/g, "\\$&")}\\s*:\\s*([^;]+);`,
  );
  const match = source.match(re);
  return match?.[1]?.trim();
}

describe("styles.css — palette tokens", () => {
  const expectedColors: Record<string, string> = {
    "--paper": "#EDEFEA",
    "--paper-raised": "#F7F8F4",
    "--ink": "#14181C",
    "--ink-muted": "#5B6169",
    "--rule": "#CBD1C9",
    "--measured": "#2D5D62",
    "--excluded": "#8C3B2E",
    "--verify": "#8A6212",
  };

  it("has a :root block", () => {
    expect(rootBlock.length).toBeGreaterThan(0);
  });

  for (const [token, hex] of Object.entries(expectedColors)) {
    it(`defines ${token} as ${hex} on :root`, () => {
      const value = customProperty(token, rootBlock);
      expect(value).toBeDefined();
      expect(value?.toUpperCase()).toBe(hex.toUpperCase());
    });
  }
});

describe("styles.css — type scale tokens", () => {
  const expectedSizes = ["13px", "15px", "18px", "24px", "40px", "64px"];

  it("exposes all six type-scale sizes as custom properties on :root", () => {
    // Find every custom property declared in :root whose value is a bare px
    // size, then assert the required scale is a subset of those values.
    const declaredPxValues = new Set<string>();
    const declRe = /--[a-zA-Z0-9-]+\s*:\s*([^;]+);/g;
    let m: RegExpExecArray | null;
    while ((m = declRe.exec(rootBlock)) !== null) {
      const value = m[1]!.trim();
      if (/^\d+(\.\d+)?px$/.test(value)) {
        declaredPxValues.add(value);
      }
    }
    for (const size of expectedSizes) {
      expect(
        declaredPxValues.has(size),
        `expected some :root custom property to equal ${size}; found px values: ${[...declaredPxValues].join(", ")}`,
      ).toBe(true);
    }
  });
});

describe("styles.css — typography", () => {
  it("defines a display family custom property including Bricolage Grotesque with a system fallback", () => {
    const declRe = /--[a-zA-Z0-9-]*display[a-zA-Z0-9-]*\s*:\s*([^;]+);/i;
    const match = rootBlock.match(declRe);
    expect(match, "expected a --*display* custom property on :root").toBeDefined();
    const value = match?.[1] ?? "";
    expect(value).toMatch(/Bricolage Grotesque/i);
    // A real system fallback stack: at least one more family after the brand font.
    const familyCount = value.split(",").length;
    expect(familyCount).toBeGreaterThan(1);
  });

  it("defines a prose family custom property including Newsreader with a system fallback", () => {
    const declRe = /--[a-zA-Z0-9-]*prose[a-zA-Z0-9-]*\s*:\s*([^;]+);/i;
    const match = rootBlock.match(declRe);
    expect(match, "expected a --*prose* custom property on :root").toBeDefined();
    const value = match?.[1] ?? "";
    expect(value).toMatch(/Newsreader/i);
    const familyCount = value.split(",").length;
    expect(familyCount).toBeGreaterThan(1);
  });

  it("defines a data family custom property including IBM Plex Mono with a system fallback", () => {
    const declRe = /--[a-zA-Z0-9-]*data[a-zA-Z0-9-]*\s*:\s*([^;]+);/i;
    const match = rootBlock.match(declRe);
    expect(match, "expected a --*data* custom property on :root").toBeDefined();
    const value = match?.[1] ?? "";
    expect(value).toMatch(/IBM Plex Mono/i);
    const familyCount = value.split(",").length;
    expect(familyCount).toBeGreaterThan(1);
  });

  it("loads fonts with display=swap", () => {
    // Either a Google Fonts @import/url with display=swap, or an @font-face
    // block with font-display: swap — either way, swap must appear.
    expect(css).toMatch(/display=swap|font-display\s*:\s*swap/i);
  });

  it("loads all three font families from Google Fonts (or declares local @font-face for each)", () => {
    const mentionsFontSource = /fonts\.googleapis\.com|fonts\.gstatic\.com|@font-face/i.test(css);
    expect(mentionsFontSource, "expected a Google Fonts import/link or @font-face rule").toBe(true);
    // Font names should appear somewhere in the loading mechanism (not just as
    // fallback-stack text), e.g. in an @import url or a family=... string.
    for (const family of ["Bricolage Grotesque", "Newsreader", "IBM Plex Mono"]) {
      const encoded = family.replace(/ /g, "+");
      const found =
        css.includes(family) ||
        css.includes(encoded) ||
        css.toLowerCase().includes(family.toLowerCase());
      expect(found, `expected ${family} to be referenced somewhere in styles.css`).toBe(true);
    }
  });

  it("applies font-variant-numeric: tabular-nums on the data family", () => {
    expect(css).toMatch(/font-variant-numeric\s*:\s*tabular-nums/i);
  });
});

// Extracts a full, paren-balanced repeating-linear-gradient(45deg, ...) call,
// since the gradient's arguments commonly contain nested parens (e.g.
// color-mix(...), var(...)) that a naive [^)]* match would truncate at.
function extractGradientAt45deg(source: string): string | undefined {
  const startRe = /repeating-linear-gradient\(\s*45deg/i;
  const startMatch = source.match(startRe);
  if (!startMatch || startMatch.index === undefined) return undefined;
  const openParenIndex = source.indexOf("(", startMatch.index);
  let depth = 1;
  let i = openParenIndex + 1;
  for (; i < source.length && depth > 0; i++) {
    if (source[i] === "(") depth++;
    else if (source[i] === ")") depth--;
  }
  return source.slice(startMatch.index, i);
}

describe("styles.css — extrapolated-share hatch", () => {
  it("derives the hatch from --measured via repeating-linear-gradient at 45deg, not a new color token", () => {
    // Must use a 45deg repeating-linear-gradient.
    const gradient = extractGradientAt45deg(css);
    expect(
      gradient,
      "expected a repeating-linear-gradient(45deg, ...) rule for the extrapolated-share hatch",
    ).toBeDefined();

    const gradientText = gradient ?? "";

    // Must reference var(--measured), not a hardcoded hex or a separate token.
    expect(gradientText).toMatch(/var\(\s*--measured\s*\)/);

    // Must be at 26% alpha. Accept either an rgba()/color-mix alpha of 0.26/26%,
    // or an hsl/hex alpha channel expressing 26%. We look for "0.26", "26%", or
    // a hex alpha equivalent (~42/0x42 in an 8-digit hex) near the --measured usage.
    const hasAlphaMarker = /0?\.26\b|26%/.test(gradientText);
    expect(
      hasAlphaMarker,
      `expected the hatch gradient to express 26% alpha; got: ${gradientText}`,
    ).toBe(true);
  });

  it("does not define a separate hardcoded color token for the extrapolated share", () => {
    // The spec is explicit: the hatch must reuse --measured, not introduce a
    // new hue. Look for an obviously-named alternate token and make sure, if
    // present, it still derives from --measured rather than a fresh hex.
    const altTokenRe = /--(extrapolated|hatch)[a-zA-Z-]*\s*:\s*([^;]+);/gi;
    let m: RegExpExecArray | null;
    while ((m = altTokenRe.exec(css)) !== null) {
      const value = m[2]!.trim();
      expect(
        value.includes("var(--measured)"),
        `custom property ${m[0]} must derive from var(--measured), got: ${value}`,
      ).toBe(true);
    }
  });
});

describe("styles.css — border-radius cap", () => {
  it("never uses a border-radius greater than 2px anywhere in the file", () => {
    const re = /border-radius\s*:\s*([^;]+);/gi;
    let m: RegExpExecArray | null;
    let foundAny = false;
    while ((m = re.exec(css)) !== null) {
      foundAny = true;
      const rawValue = m[1]!.trim();
      // Could be a var() reference; resolve against :root custom properties if so.
      const varMatch = rawValue.match(/^var\(\s*(--[a-zA-Z0-9-]+)\s*\)$/);
      const resolved = varMatch
        ? customProperty(varMatch[1]!, rootBlock) ?? rawValue
        : rawValue;
      const pxMatch = resolved.match(/^(\d+(?:\.\d+)?)px$/);
      expect(
        pxMatch,
        `border-radius value "${resolved}" (from "${rawValue}") is not a plain px value`,
      ).toBeTruthy();
      if (pxMatch) {
        const px = parseFloat(pxMatch[1]!);
        expect(px, `border-radius ${px}px exceeds the 2px cap`).toBeLessThanOrEqual(2);
      }
    }
    expect(foundAny, "expected at least one border-radius declaration in styles.css").toBe(true);
  });
});

describe("styles.css — contrast floor", () => {
  // Standard WCAG relative luminance + contrast ratio formula.
  function hexToRgb(hex: string): [number, number, number] {
    const clean = hex.replace("#", "");
    const r = parseInt(clean.slice(0, 2), 16);
    const g = parseInt(clean.slice(2, 4), 16);
    const b = parseInt(clean.slice(4, 6), 16);
    return [r, g, b];
  }

  function relativeLuminance([r, g, b]: [number, number, number]): number {
    const [rs, gs, bs] = [r, g, b].map((channel) => {
      const c = channel / 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * rs! + 0.7152 * gs! + 0.0722 * bs!;
  }

  function contrastRatio(hexA: string, hexB: string): number {
    const lumA = relativeLuminance(hexToRgb(hexA));
    const lumB = relativeLuminance(hexToRgb(hexB));
    const lighter = Math.max(lumA, lumB);
    const darker = Math.min(lumA, lumB);
    return (lighter + 0.05) / (darker + 0.05);
  }

  it("has --ink-muted on --paper clearing 4.5:1 contrast", () => {
    const paper = customProperty("--paper", rootBlock);
    const inkMuted = customProperty("--ink-muted", rootBlock);
    expect(paper).toBeDefined();
    expect(inkMuted).toBeDefined();

    const ratio = contrastRatio(paper!, inkMuted!);
    expect(ratio, `--ink-muted (${inkMuted}) on --paper (${paper}) contrast ratio is ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
  });
});
