import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import load_pricing_catalog as lpc
import skill_paths

API_ROOT = "https://api.github.com"
# 100 (GitHub's documented max) reliably 502s on some large job listings —
# observed reproducibly against facebook/react's largest runs (183 jobs).
# 50 stayed reliable in the same test.
PER_PAGE = 50

# Fetching each run's jobs is one API call per run (list_jobs_for_run), and
# with --max-runs in the hundreds/thousands that's the actual bottleneck —
# not GitHub's rate limit (5000/hr authenticated), but wall-clock time spent
# waiting on each request one at a time. 10 concurrent requests is a
# conservative number: GitHub doesn't publish a hard concurrency limit but
# does throttle bursts via undocumented secondary rate limits, so this stays
# well under anything likely to trip that.
JOB_FETCH_CONCURRENCY = 10

# `gh auth token` reads a local config file; it should return instantly. The
# timeout exists so a wedged CLI can't hang the audit indefinitely.
GH_CLI_TOKEN_TIMEOUT_SECONDS = 10

OS_NAME_BY_LABEL_PREFIX = {
    "ubuntu": "linux",
    "windows": "windows",
    "macos": "macos",
}

# GitHub's own billing table (maintainers/ci-cost/references/pricing-data.md) prices Linux and
# Windows separately by architecture (x64 vs arm64); macOS is billed at one
# flat rate regardless of architecture or core count, so it's intentionally
# not split here.
RUNNER_LABEL_CLASSES = {
    "ubuntu-latest": ("linux", "x64"),
    "ubuntu-24.04": ("linux", "x64"),
    "ubuntu-22.04": ("linux", "x64"),
    "ubuntu-20.04": ("linux", "x64"),
    "ubuntu-24.04-arm": ("linux", "arm64"),
    "ubuntu-22.04-arm": ("linux", "arm64"),
    "windows-latest": ("windows", "x64"),
    "windows-2022": ("windows", "x64"),
    "windows-2019": ("windows", "x64"),
    "windows-11-arm": ("windows", "arm64"),
    "macos-latest": ("macos", None),
    "macos-15": ("macos", None),
    "macos-14": ("macos", None),
    "macos-13": ("macos", None),
    "macos-12": ("macos", None),
}
SIZED_RUNNER_PATTERN = re.compile(
    r"^(ubuntu|windows|macos)-(?:latest|\d+(?:\.\d+)?)(-arm)?-(\d+)-core[s]?$"
)

MIN_RELIABLE_SAMPLE_DAYS = 1.0

# When --max-runs isn't given explicitly, the cap is sized to the repo's own
# activity instead of one fixed number for every repo. MAX_RUNS_FLOOR keeps a
# quiet repo from getting an oddly small cap from a noisy short sample;
# MAX_RUNS_CEILING keeps a very busy repo from turning one estimate into an
# unbounded number of per-run job-fetch calls. MAX_RUNS_SAFETY_MARGIN pads the
# projection so a slightly-quieter-than-usual recent page doesn't undercount.
MAX_RUNS_FLOOR = 200
MAX_RUNS_CEILING = 2000
MAX_RUNS_SAFETY_MARGIN = 1.2


class UnrecognizedRunnerLabelError(ValueError):
    def __init__(self, labels):
        super().__init__(
            f"No runner class recognized in labels {labels!r}. "
            "Add this label to RUNNER_LABEL_CLASSES / SIZED_RUNNER_PATTERN "
            "before sampling this repo."
        )
        self.labels = labels


class GitHubApiError(RuntimeError):
    pass


class InvalidRunnerLabelAliasError(ValueError):
    pass


@dataclass
class UsageProfile:
    owner: str
    repo: str
    window_days: int
    sampled_days: float
    sampled_run_count: int
    sampled_job_count: int
    max_runs_used: int
    max_runs_auto: bool
    repo_visibility: str = "private"
    window_possibly_truncated: bool = False
    estimated_runs_per_day: float = None
    low_confidence: bool = False
    per_class_minutes_sampled: dict = field(default_factory=dict)
    per_class_minutes_monthly: dict = field(default_factory=dict)

    @property
    def measured_minutes(self):
        """Minutes actually observed. The only figure here that is a fact."""
        return sum(self.per_class_minutes_sampled.values())

    @property
    def extrapolation_factor(self):
        """How far the measured minutes were stretched to reach a month.

        Emitted rather than left implicit inside per_class_minutes_monthly,
        because it is the single number that says how much of a monthly figure
        was observed and how much was assumed. A 1.3-day sample carries a
        factor near 23: every dollar downstream is that multiplier applied to
        a day and a bit of history, and a report that prints the dollars
        without the multiplier is presenting an assumption as a measurement.
        """
        return 30.0 / self.sampled_days if self.sampled_days else None

    def to_dict(self):
        return {
            "owner": self.owner,
            "repo": self.repo,
            "window_days": self.window_days,
            "sampled_days": round(self.sampled_days, 2),
            "measured_minutes": round(self.measured_minutes, 2),
            "extrapolation_factor": (
                round(self.extrapolation_factor, 2)
                if self.extrapolation_factor is not None
                else None
            ),
            "sampled_run_count": self.sampled_run_count,
            "sampled_job_count": self.sampled_job_count,
            "max_runs_used": self.max_runs_used,
            "max_runs_auto": self.max_runs_auto,
            "repo_visibility": self.repo_visibility,
            "window_possibly_truncated": self.window_possibly_truncated,
            "estimated_runs_per_day": (
                round(self.estimated_runs_per_day, 2)
                if self.estimated_runs_per_day is not None
                else None
            ),
            "low_confidence": self.low_confidence,
            "per_class_minutes_sampled": {
                k: round(v, 2) for k, v in self.per_class_minutes_sampled.items()
            },
            "per_class_minutes_monthly": {
                k: round(v, 2) for k, v in self.per_class_minutes_monthly.items()
            },
        }


def read_github_token_from_gh_cli():
    """Ask an installed `gh` for its stored token, or return None.

    Most people authenticate once with `gh auth login` and never export a
    token, so env-only lookup fails on a machine that is, by any ordinary
    reading, already authenticated. Returns None for every "gh can't help"
    case — not installed, not on PATH, not logged in — so the caller reports
    the absence of a token rather than a subprocess failure.
    """
    try:
        result = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=GH_CLI_TOKEN_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def read_github_token():
    """The token to authenticate with, from the environment or `gh`.

    Environment first: an explicitly exported token is a deliberate choice
    about which identity to use, and must win over whatever account `gh`
    happens to be logged into.
    """
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token

    token = read_github_token_from_gh_cli()
    if token:
        return token

    raise GitHubApiError(
        "No GitHub token found. Set GITHUB_TOKEN or GH_TOKEN, or "
        "authenticate the GitHub CLI with `gh auth login`."
    )


def call_github_api(path, params=None):
    # Token is read here only to build the request header for this one call —
    # it is never stored on module state, logged, or included below in any
    # exception message.
    token = read_github_token()
    url = f"{API_ROOT}{path}"
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise GitHubApiError(f"GitHub API request to {path} failed: {e.code} {e.reason}") from e
    except urllib.error.URLError as e:
        raise GitHubApiError(f"GitHub API request to {path} failed: {e.reason}") from e


def fetch_all_pages_from_github_api(path, list_key, params=None, max_items=None):
    items = []
    page = 1
    params = dict(params or {})
    while True:
        params["per_page"] = PER_PAGE
        params["page"] = page
        data = call_github_api(path, params)
        batch = data[list_key] if list_key else data
        items.extend(batch)
        if max_items is not None and len(items) >= max_items:
            return items[:max_items]
        if len(batch) < PER_PAGE:
            return items
        page += 1


def fetch_repo_visibility(owner, repo):
    """"public" or "private" for the audited repo.

    GitHub bills standard hosted runners at $0 on public repositories, so
    without this the audit reports a confident four-figure monthly spend to
    an open-source project whose real Actions bill is nothing.
    """
    return "public" if not call_github_api(f"/repos/{owner}/{repo}").get("private") else "private"


def list_workflow_runs(owner, repo, since=None, max_runs=200):
    params = {}
    if since is not None:
        params["created"] = f">={since.strftime('%Y-%m-%dT%H:%M:%SZ')}"
    return fetch_all_pages_from_github_api(
        f"/repos/{owner}/{repo}/actions/runs",
        list_key="workflow_runs",
        params=params,
        max_items=max_runs,
    )


def list_jobs_for_run(owner, repo, run_id):
    return fetch_all_pages_from_github_api(
        f"/repos/{owner}/{repo}/actions/runs/{run_id}/jobs",
        list_key="jobs",
    )


# Deliberately relative to the working directory, unlike the pricing catalog:
# this file records what a *particular audited repo* calls its runners, so it
# belongs beside that repo rather than inside the installed skill. The dot
# directory keeps it recognizable as tool state — an earlier version wrote a
# bare `references/` folder into the top of whatever project was being
# audited, which looks like something the project owns.
DEFAULT_RUNNER_LABEL_ALIASES_PATH = ".ci-cost/runner-label-aliases.json"


class InvalidRepoArgumentError(ValueError):
    def __init__(self, value):
        super().__init__(
            f"Repository must be given as owner/repo, e.g. octocat/hello-world — got {value!r}."
        )
        self.value = value


def split_owner_and_repo(value):
    """Split an "owner/repo" argument, or raise a reportable error.

    `value.split("/", 1)` on its own raises a bare ValueError that reaches the
    user as a traceback, on the very first argument they type.
    """
    owner, sep, repo = value.partition("/")
    if not sep or not owner.strip() or not repo.strip() or "/" in repo:
        raise InvalidRepoArgumentError(value)
    return owner, repo


def load_runner_label_aliases(path, known_vendor_ids=None):
    """Load a human-confirmed label -> resolution map, or {} if absent.

    Each value is one of two things, both only ever written after a human
    confirms them (see .claude/skills/ci-cost/SKILL.md Phase 1):

    - a known GitHub-hosted runner class, for custom label *naming* on top
      of standard GitHub-hosted infra (e.g. a repo's 'ubuntu-latest-16-core-oss'
      actually being GitHub's stock 16-core Linux runner);
    - "vendor:<id>", where <id> is a vendor already in the pricing catalog,
      for a label that isn't a naming quirk at all — the job already runs on
      that vendor's own infrastructure, not on GitHub-hosted infra under a
      different name. Resolving that case to a GitHub-hosted class would be
      the wrong question; this alias records the right answer instead.

    Every value is validated so a bad entry fails loudly here rather than
    silently mispricing later. 'self-hosted' is refused as a value: aliasing
    something into self-hosted would exclude it from pricing exactly where a
    human confirmed it wasn't. A 'vendor:<id>' value whose <id> isn't in
    known_vendor_ids (or where known_vendor_ids wasn't supplied at all) is
    refused the same way — an unvalidated vendor id would be a guess.
    """
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        aliases = json.load(f)
    if not isinstance(aliases, dict):
        raise InvalidRunnerLabelAliasError(f"{path} must contain a JSON object of label -> runner class")
    for label, value in aliases.items():
        if lpc.is_vendor_attributed_runner_class(value):
            vendor_id = lpc.vendor_id_from_attribution(value)
            if not vendor_id or known_vendor_ids is None or vendor_id not in known_vendor_ids:
                raise InvalidRunnerLabelAliasError(
                    f"{path}: {label!r} maps to {value!r}, which does not name a vendor "
                    "in the pricing catalog."
                )
            continue
        if value == "self-hosted" or not is_known_runner_class(value):
            raise InvalidRunnerLabelAliasError(
                f"{path}: {label!r} maps to {value!r}, which is not a "
                "known GitHub-hosted runner class classify_runner_labels can price."
            )
    return aliases


def classify_runner_labels(labels, aliases=None):
    aliases = aliases or {}
    if "self-hosted" in labels:
        return "self-hosted"
    for label in labels:
        if label in RUNNER_LABEL_CLASSES:
            os_name, arch = RUNNER_LABEL_CLASSES[label]
            return runner_class_name(os_name, arch, cores=None)
        match = SIZED_RUNNER_PATTERN.match(label)
        if match:
            label_prefix, arm_flag, cores = match.groups()
            os_name = OS_NAME_BY_LABEL_PREFIX[label_prefix]
            arch = "arm64" if arm_flag else "x64"
            return runner_class_name(os_name, arch, cores)
        if label in aliases:
            return aliases[label]
    raise UnrecognizedRunnerLabelError(labels)


def runner_class_name(os_name, arch, cores):
    if os_name == "macos":
        return f"macos-{cores}-core" if cores else "macos"
    if cores:
        return f"{os_name}-{arch}-{cores}-core"
    if os_name == "linux" and arch == "x64":
        # GitHub bills default (non-sized) Linux x64 jobs as either
        # actions_linux_slim ($0.002/min, 1-core) or actions_linux
        # ($0.006/min, 2-core) — nothing in the job data says which one a
        # given run actually got, so this stays its own explicit bucket
        # rather than guessing one of the two rates.
        return "linux-x64-default"
    return f"{os_name}-{arch}"


# Every name runner_class_name can return. Kept next to it so the two can't
# drift: sized variants are generated per core count and so can't be listed,
# but their shape is fixed.
KNOWN_RUNNER_CLASS_PATTERN = re.compile(
    r"^(?:"
    r"self-hosted"
    r"|macos(?:-\d+-core)?"
    r"|linux-x64-default"
    r"|linux-arm64|windows-x64|windows-arm64"
    r"|(?:linux|windows)-(?:x64|arm64)-\d+-core"
    r")$"
)


def is_known_runner_class(runner_class):
    """True if this is a name classify_runner_labels could actually produce.

    Note 'linux-x64' is not one of them — a default (non-sized) Linux x64 job
    is bucketed as 'linux-x64-default'.
    """
    return isinstance(runner_class, str) and bool(KNOWN_RUNNER_CLASS_PATTERN.match(runner_class))


def parse_github_timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def compute_job_duration_minutes(job):
    if job.get("status") != "completed" or not job.get("started_at") or not job.get("completed_at"):
        return None
    # GitHub stamps started_at/completed_at even for jobs that never ran on
    # a runner: skipped by an `if:` condition (runner_id null, timestamps
    # sometimes inverted) or cancelled while still queued (runner_id 0,
    # steps empty, but started_at/completed_at can span the whole queue
    # wait — not runtime). Both report a falsy runner_id. Those jobs
    # consumed zero billable minutes; without this check they'd either
    # crash classify_runner_labels on an empty labels list or silently
    # count queue time as usage.
    if not job.get("runner_id"):
        return None
    started = parse_github_timestamp(job["started_at"])
    completed = parse_github_timestamp(job["completed_at"])
    duration = (completed - started).total_seconds() / 60.0
    if duration < 0:
        raise ValueError(
            f"job {job.get('id', '?')} has completed_at before started_at "
            f"({job['started_at']} -> {job['completed_at']})"
        )
    return duration


def estimate_max_runs(owner, repo, window_days):
    """Size a run cap to this repo's own recent activity instead of one
    fixed number for every repo.

    Fetches a single page of the most recent runs (no `since` filter, so it
    reflects current activity regardless of the requested window) and
    measures the real gap between the newest and oldest run in that page to
    get a runs/day rate. That rate, projected across window_days with
    MAX_RUNS_SAFETY_MARGIN of headroom, becomes the cap — clamped to
    [MAX_RUNS_FLOOR, MAX_RUNS_CEILING].

    Returns (max_runs, runs_per_day). runs_per_day is None when the repo has
    fewer than 2 runs total, in which case there's nothing to project from
    and the floor is used as-is.
    """
    sample = fetch_all_pages_from_github_api(
        f"/repos/{owner}/{repo}/actions/runs",
        list_key="workflow_runs",
        params={},
        max_items=PER_PAGE,
    )
    if len(sample) < 2:
        return MAX_RUNS_FLOOR, None

    timestamps = [parse_github_timestamp(run["created_at"]) for run in sample]
    span_days = max(
        (max(timestamps) - min(timestamps)).total_seconds() / 86400.0,
        MIN_RELIABLE_SAMPLE_DAYS,
    )
    runs_per_day = len(sample) / span_days
    projected = runs_per_day * window_days * MAX_RUNS_SAFETY_MARGIN
    max_runs = int(min(max(projected, MAX_RUNS_FLOOR), MAX_RUNS_CEILING))
    return max_runs, runs_per_day


def sample_ci_usage_from_github(owner, repo, window_days=30, max_runs=None, label_aliases=None):
    label_aliases = label_aliases or {}
    max_runs_auto = max_runs is None
    estimated_runs_per_day = None
    if max_runs_auto:
        max_runs, estimated_runs_per_day = estimate_max_runs(owner, repo, window_days)

    since = datetime.now(timezone.utc) - timedelta(days=window_days)
    repo_visibility = fetch_repo_visibility(owner, repo)
    runs = list_workflow_runs(owner, repo, since=since, max_runs=max_runs)
    # The cap being hit means there may be more runs in the window that
    # weren't sampled — the monthly extrapolation below is still computed
    # from whatever was fetched, so this is surfaced rather than silently
    # under-counting a busier-than-estimated repo.
    window_possibly_truncated = len(runs) >= max_runs

    per_class_minutes = defaultdict(float)
    job_count = 0
    earliest_run_at = None

    for run in runs:
        created_at = parse_github_timestamp(run["created_at"])
        if earliest_run_at is None or created_at < earliest_run_at:
            earliest_run_at = created_at

    with ThreadPoolExecutor(max_workers=JOB_FETCH_CONCURRENCY) as executor:
        pending_futures = {
            executor.submit(list_jobs_for_run, owner, repo, run["id"]): run for run in runs
        }
        try:
            for future in as_completed(pending_futures):
                for job in future.result():
                    duration = compute_job_duration_minutes(job)
                    if duration is None:
                        continue
                    runner_class = classify_runner_labels(job.get("labels") or [], aliases=label_aliases)
                    per_class_minutes[runner_class] += duration
                    job_count += 1
        except Exception:
            # Fail loudly, same as the rest of this codebase's error handling
            # (see UnrecognizedRunnerLabelError) — but don't let futures that
            # haven't started yet burn more API-call budget on a sample that's
            # going to error out anyway. Futures already in flight still run
            # to completion; ThreadPoolExecutor has no hard-cancel for those.
            for pending_future in pending_futures:
                pending_future.cancel()
            raise

    now = datetime.now(timezone.utc)
    if earliest_run_at is not None:
        raw_sampled_days = (now - earliest_run_at).total_seconds() / 86400.0
    else:
        raw_sampled_days = float(window_days)
    sampled_days = min(window_days, max(raw_sampled_days, MIN_RELIABLE_SAMPLE_DAYS))
    low_confidence = raw_sampled_days < MIN_RELIABLE_SAMPLE_DAYS

    per_class_minutes_monthly = {
        k: v / sampled_days * 30.0 for k, v in per_class_minutes.items()
    }

    return UsageProfile(
        owner=owner,
        repo=repo,
        window_days=window_days,
        sampled_days=sampled_days,
        sampled_run_count=len(runs),
        sampled_job_count=job_count,
        max_runs_used=max_runs,
        max_runs_auto=max_runs_auto,
        repo_visibility=repo_visibility,
        window_possibly_truncated=window_possibly_truncated,
        estimated_runs_per_day=estimated_runs_per_day,
        low_confidence=low_confidence,
        per_class_minutes_sampled=dict(per_class_minutes),
        per_class_minutes_monthly=per_class_minutes_monthly,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description="Sample CI usage data via the GitHub API.")
    parser.add_argument("repo", help="owner/repo, e.g. octocat/hello-world")
    parser.add_argument("--window-days", type=int, default=30)
    parser.add_argument(
        "--max-runs",
        type=int,
        default=None,
        help=(
            "Cap on the number of workflow runs sampled. Defaults to an "
            "estimate sized to this repo's own recent activity and the "
            "requested --window-days (see estimate_max_runs), clamped to "
            f"[{MAX_RUNS_FLOOR}, {MAX_RUNS_CEILING}]. Pass a number to override."
        ),
    )
    parser.add_argument(
        "--output",
        help="Path to also write the usage profile JSON to, e.g. for the cost converter to read. Prints to stdout either way.",
    )
    parser.add_argument(
        "--label-aliases",
        default=DEFAULT_RUNNER_LABEL_ALIASES_PATH,
        help=(
            "Path to a JSON object of custom-label -> known-runner-class overrides "
            "(see load_runner_label_aliases). Missing file is fine — treated as no aliases."
        ),
    )
    parser.add_argument(
        "--pricing-catalog",
        default=skill_paths.PRICING_CATALOG_PATH,
        help="Path to the versioned pricing catalog, used to validate any 'vendor:<id>' label alias.",
    )
    args = parser.parse_args(argv)

    try:
        owner, repo = split_owner_and_repo(args.repo)
        catalog = lpc.load_pricing_catalog(args.pricing_catalog)
        label_aliases = load_runner_label_aliases(args.label_aliases, known_vendor_ids=set(catalog["vendors"]))
    except (InvalidRepoArgumentError, lpc.PricingCatalogError, InvalidRunnerLabelAliasError) as e:
        print(f"ci-cost: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        profile = sample_ci_usage_from_github(
            owner, repo, window_days=args.window_days, max_runs=args.max_runs, label_aliases=label_aliases
        )
    except (GitHubApiError, UnrecognizedRunnerLabelError) as e:
        print(f"ci-cost: {e}", file=sys.stderr)
        sys.exit(1)

    profile_json = json.dumps(profile.to_dict(), indent=2)
    print(profile_json)

    if args.output:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
            with open(args.output, "w") as f:
                f.write(profile_json)
                f.write("\n")
        except OSError as e:
            print(f"ci-cost: failed to write usage profile to {args.output}: {e}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
