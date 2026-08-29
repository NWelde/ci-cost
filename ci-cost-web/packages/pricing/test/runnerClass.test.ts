import { describe, expect, it } from "vitest";
import {
  classifyRunnerLabels,
  isKnownRunnerClass,
  isLargerRunnerClass,
  runnerClassName,
  UnrecognizedRunnerLabelError,
} from "../src/runnerClass.js";

// Every mapping below is checked against the Python reference implementation:
// skills/ci-cost/scripts/pull_github_data.py — RUNNER_LABEL_CLASSES,
// SIZED_RUNNER_PATTERN, classify_runner_labels, runner_class_name,
// KNOWN_RUNNER_CLASS_PATTERN, is_known_runner_class, UnrecognizedRunnerLabelError —
// and skills/ci-cost/scripts/load_pricing_catalog.py — is_larger_runner_class.

describe("classifyRunnerLabels", () => {
  it("self-hosted wins outright over a co-present OS label", () => {
    // classify_runner_labels: `if "self-hosted" in labels: return "self-hosted"`
    // checked before any RUNNER_LABEL_CLASSES lookup, regardless of order.
    expect(classifyRunnerLabels(["self-hosted", "ubuntu-22.04"])).toBe("self-hosted");
    expect(classifyRunnerLabels(["ubuntu-22.04", "self-hosted"])).toBe("self-hosted");
  });

  it("ubuntu-latest and ubuntu-22.04 map to linux-x64-default", () => {
    // RUNNER_LABEL_CLASSES["ubuntu-latest"] = ("linux", "x64"); runner_class_name
    // with cores=None and os_name == "linux" and arch == "x64" returns
    // "linux-x64-default" rather than guessing actions_linux vs actions_linux_slim.
    expect(classifyRunnerLabels(["ubuntu-latest"])).toBe("linux-x64-default");
    expect(classifyRunnerLabels(["ubuntu-22.04"])).toBe("linux-x64-default");
  });

  it("ubuntu-24.04-arm maps to linux-arm64", () => {
    // RUNNER_LABEL_CLASSES["ubuntu-24.04-arm"] = ("linux", "arm64")
    expect(classifyRunnerLabels(["ubuntu-24.04-arm"])).toBe("linux-arm64");
  });

  it("windows-11-arm maps to windows-arm64", () => {
    // RUNNER_LABEL_CLASSES["windows-11-arm"] = ("windows", "arm64")
    expect(classifyRunnerLabels(["windows-11-arm"])).toBe("windows-arm64");
  });

  it("macos-14 and macos-latest map to the single macos class", () => {
    // runner_class_name: os_name == "macos" and no cores -> "macos" (arch is
    // always None for macOS in RUNNER_LABEL_CLASSES, so it never splits by arch).
    expect(classifyRunnerLabels(["macos-14"])).toBe("macos");
    expect(classifyRunnerLabels(["macos-latest"])).toBe("macos");
  });

  it("generates sized classes from the core count in the label", () => {
    // SIZED_RUNNER_PATTERN: ^(ubuntu|windows|macos)-(?:latest|\d+(?:\.\d+)?)(-arm)?-(\d+)-core[s]?$
    expect(classifyRunnerLabels(["ubuntu-22.04-8-core"])).toBe("linux-x64-8-core");
    expect(classifyRunnerLabels(["ubuntu-22.04-arm-16-core"])).toBe("linux-arm64-16-core");
    expect(classifyRunnerLabels(["macos-latest-12-core"])).toBe("macos-12-core");
    // A core count no catalog lists still generates a name — sized names are
    // generated, not looked up, and the pattern accepts the plural "-cores" too.
    expect(classifyRunnerLabels(["ubuntu-latest-64-cores"])).toBe("linux-x64-64-core");
  });

  it("uses an alias only after the built-in tables miss", () => {
    // load_runner_label_aliases loads a label -> known-runner-class map (e.g. from
    // .ci-cost/runner-label-aliases.json); classify_runner_labels checks it last,
    // per label, only once RUNNER_LABEL_CLASSES and SIZED_RUNNER_PATTERN both miss.
    const aliases = { "ubuntu-latest-16-core-oss": "linux-x64-16-core" };

    expect(classifyRunnerLabels(["ubuntu-latest-16-core-oss"], aliases)).toBe(
      "linux-x64-16-core",
    );

    // A label the built-in tables DO recognize must resolve from those tables,
    // never from the alias, even if the alias map also defines it differently.
    const conflictingAliases = { "ubuntu-latest": "macos" };
    expect(classifyRunnerLabels(["ubuntu-latest"], conflictingAliases)).toBe(
      "linux-x64-default",
    );
  });

  it("throws UnrecognizedRunnerLabelError for a label nothing maps to", () => {
    expect(() => classifyRunnerLabels(["totally-unknown-label"])).toThrow(
      UnrecognizedRunnerLabelError,
    );
  });

  it("never falls through to a default class on multiple unknown labels", () => {
    expect(() => classifyRunnerLabels(["custom-a", "custom-b"])).toThrow(
      UnrecognizedRunnerLabelError,
    );
  });
});

describe("runnerClassName / isKnownRunnerClass", () => {
  it("every name runnerClassName can produce passes isKnownRunnerClass", () => {
    const produced = [
      runnerClassName("linux", "x64", null),
      runnerClassName("linux", "arm64", null),
      runnerClassName("windows", "x64", null),
      runnerClassName("windows", "arm64", null),
      runnerClassName("macos", null, null),
      runnerClassName("macos", null, "12"),
      runnerClassName("linux", "x64", "8"),
      runnerClassName("linux", "arm64", "16"),
      runnerClassName("windows", "x64", "4"),
      runnerClassName("windows", "arm64", "32"),
    ];

    for (const name of produced) {
      expect(isKnownRunnerClass(name)).toBe(true);
    }
  });

  it("isKnownRunnerClass rejects linux-x64 and ubuntu-latest", () => {
    // KNOWN_RUNNER_CLASS_PATTERN comment: "Note 'linux-x64' is not one of them —
    // a default (non-sized) Linux x64 job is bucketed as 'linux-x64-default'."
    // "ubuntu-latest" is a GitHub Actions label, never a runner class name.
    expect(isKnownRunnerClass("linux-x64")).toBe(false);
    expect(isKnownRunnerClass("ubuntu-latest")).toBe(false);
  });
});

describe("isLargerRunnerClass", () => {
  it("is true only for sized (-core) classes", () => {
    // load_pricing_catalog.is_larger_runner_class: runner_class.endswith("-core")
    expect(isLargerRunnerClass("linux-x64-8-core")).toBe(true);
    expect(isLargerRunnerClass("macos-12-core")).toBe(true);
    expect(isLargerRunnerClass("windows-arm64-16-core")).toBe(true);

    expect(isLargerRunnerClass("linux-x64-default")).toBe(false);
    expect(isLargerRunnerClass("linux-arm64")).toBe(false);
    expect(isLargerRunnerClass("windows-x64")).toBe(false);
    expect(isLargerRunnerClass("macos")).toBe(false);
    expect(isLargerRunnerClass("self-hosted")).toBe(false);
  });
});
