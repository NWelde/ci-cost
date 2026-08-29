import type { RunnerClass } from "./types.js";

const OS_NAME_BY_LABEL_PREFIX: Record<string, string> = {
  ubuntu: "linux",
  windows: "windows",
  macos: "macos",
};

// GitHub's own billing table (maintainers/ci-cost/references/pricing-data.md) prices Linux and
// Windows separately by architecture (x64 vs arm64); macOS is billed at one
// flat rate regardless of architecture or core count, so it's intentionally
// not split here.
const RUNNER_LABEL_CLASSES: Record<string, readonly [os: string, arch: string | null]> = {
  "ubuntu-latest": ["linux", "x64"],
  "ubuntu-24.04": ["linux", "x64"],
  "ubuntu-22.04": ["linux", "x64"],
  "ubuntu-20.04": ["linux", "x64"],
  "ubuntu-24.04-arm": ["linux", "arm64"],
  "ubuntu-22.04-arm": ["linux", "arm64"],
  "windows-latest": ["windows", "x64"],
  "windows-2022": ["windows", "x64"],
  "windows-2019": ["windows", "x64"],
  "windows-11-arm": ["windows", "arm64"],
  "macos-latest": ["macos", null],
  "macos-15": ["macos", null],
  "macos-14": ["macos", null],
  "macos-13": ["macos", null],
  "macos-12": ["macos", null],
};

const SIZED_RUNNER_PATTERN = /^(ubuntu|windows|macos)-(?:latest|\d+(?:\.\d+)?)(-arm)?-(\d+)-cores?$/;

export class UnrecognizedRunnerLabelError extends Error {
  labels: readonly string[];

  constructor(labels: readonly string[]) {
    super(
      `No runner class recognized in labels ${JSON.stringify(labels)}. ` +
        "Add this label to RUNNER_LABEL_CLASSES / SIZED_RUNNER_PATTERN " +
        "before sampling this repo.",
    );
    this.name = "UnrecognizedRunnerLabelError";
    this.labels = labels;
  }
}

export function classifyRunnerLabels(
  labels: readonly string[],
  aliases: Readonly<Record<string, string>> = {},
): RunnerClass {
  if (labels.includes("self-hosted")) {
    return "self-hosted";
  }
  for (const label of labels) {
    const known = RUNNER_LABEL_CLASSES[label];
    if (known) {
      const [osName, arch] = known;
      return runnerClassName(osName, arch, null);
    }
    const match = SIZED_RUNNER_PATTERN.exec(label);
    if (match) {
      const [, labelPrefix, armFlag, cores] = match;
      const osName = OS_NAME_BY_LABEL_PREFIX[labelPrefix as string] as string;
      const arch = armFlag ? "arm64" : "x64";
      return runnerClassName(osName, arch, cores as string);
    }
    if (label in aliases) {
      return aliases[label] as string;
    }
  }
  throw new UnrecognizedRunnerLabelError(labels);
}

export function runnerClassName(
  osName: string,
  arch: string | null,
  cores: string | null,
): RunnerClass {
  if (osName === "macos") {
    return cores ? `macos-${cores}-core` : "macos";
  }
  if (cores) {
    return `${osName}-${arch}-${cores}-core`;
  }
  if (osName === "linux" && arch === "x64") {
    // GitHub bills default (non-sized) Linux x64 jobs as either
    // actions_linux_slim ($0.002/min, 1-core) or actions_linux
    // ($0.006/min, 2-core) — nothing in the job data says which one a
    // given run actually got, so this stays its own explicit bucket
    // rather than guessing one of the two rates.
    return "linux-x64-default";
  }
  return `${osName}-${arch}`;
}

// Every name runnerClassName can return. Kept next to it so the two can't
// drift: sized variants are generated per core count and so can't be listed,
// but their shape is fixed.
export const KNOWN_RUNNER_CLASS_PATTERN =
  /^(?:self-hosted|macos(?:-\d+-core)?|linux-x64-default|linux-arm64|windows-x64|windows-arm64|(?:linux|windows)-(?:x64|arm64)-\d+-core)$/;

// True if this is a name classifyRunnerLabels could actually produce.
// Note "linux-x64" is not one of them — a default (non-sized) Linux x64 job
// is bucketed as "linux-x64-default".
export function isKnownRunnerClass(runnerClass: unknown): runnerClass is RunnerClass {
  return typeof runnerClass === "string" && KNOWN_RUNNER_CLASS_PATTERN.test(runnerClass);
}

// True for a sized runner class, e.g. "linux-x64-16-core".
//
// The distinction matters only for the public-repo free tier: GitHub gives
// away its standard hosted runners on public repositories but bills larger
// runners there at the same rate as anywhere else. classifyRunnerLabels
// names every sized class with a "-<n>-core" suffix and never gives a
// standard class one.
export function isLargerRunnerClass(runnerClass: unknown): boolean {
  return typeof runnerClass === "string" && runnerClass.endsWith("-core");
}
