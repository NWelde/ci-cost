import json
import re
from datetime import datetime, timedelta, timezone

import pytest

import pull_github_data as pgd

# Captured before the autouse stub below replaces the module attribute, so the
# tests for this function itself can still reach the real implementation.
REAL_FETCH_REPO_VISIBILITY = pgd.fetch_repo_visibility


@pytest.fixture(autouse=True)
def stub_repo_visibility(monkeypatch):
    """Keep sampling tests off the network for the repo-metadata lookup.

    Sampling calls the repo endpoint to learn whether the repo is public,
    which is billed differently. Tests stub the runs and jobs endpoints
    individually; without this they would make one real request each. Tests
    about visibility itself override this with their own stub.
    """
    monkeypatch.setattr(pgd, "fetch_repo_visibility", lambda owner, repo: "private")


# ---------------------------------------------------------------------------
# classify_runner_labels
# ---------------------------------------------------------------------------

class TestClassifyRunnerLabels:
    def test_plain_os_label_linux_x64_is_the_ambiguous_default_bucket(self):
        # GitHub bills this as either actions_linux_slim or actions_linux —
        # not derivable from job data, so it's its own explicit bucket.
        assert pgd.classify_runner_labels(["ubuntu-latest"]) == "linux-x64-default"

    def test_plain_os_label_linux_x64_versioned(self):
        assert pgd.classify_runner_labels(["ubuntu-22.04"]) == "linux-x64-default"

    def test_plain_os_label_linux_arm64(self):
        assert pgd.classify_runner_labels(["ubuntu-24.04-arm"]) == "linux-arm64"

    def test_plain_os_label_windows_x64(self):
        assert pgd.classify_runner_labels(["windows-2022"]) == "windows-x64"

    def test_plain_os_label_windows_arm64(self):
        assert pgd.classify_runner_labels(["windows-11-arm"]) == "windows-arm64"

    def test_plain_os_label_macos_not_split_by_architecture(self):
        assert pgd.classify_runner_labels(["macos-14"]) == "macos"

    def test_sized_runner_label_ubuntu_x64(self):
        assert pgd.classify_runner_labels(["ubuntu-latest-4-cores"]) == "linux-x64-4-core"

    def test_sized_runner_label_ubuntu_arm64(self):
        assert pgd.classify_runner_labels(["ubuntu-24.04-arm-4-cores"]) == "linux-arm64-4-core"

    def test_sized_runner_label_windows_singular_core(self):
        # pattern allows "core" or "cores"
        assert pgd.classify_runner_labels(["windows-2022-8-core"]) == "windows-x64-8-core"

    def test_sized_runner_label_windows_arm64(self):
        assert pgd.classify_runner_labels(["windows-11-arm-8-cores"]) == "windows-arm64-8-core"

    def test_sized_runner_label_macos_versioned_not_split_by_cores_in_class_name(self):
        assert pgd.classify_runner_labels(["macos-13-4-cores"]) == "macos-4-core"

    def test_self_hosted_takes_priority_over_other_labels(self):
        # "self-hosted" wins even though other recognizable labels are present
        assert pgd.classify_runner_labels(["self-hosted", "ubuntu-latest", "x64"]) == "self-hosted"

    def test_self_hosted_alone(self):
        assert pgd.classify_runner_labels(["self-hosted"]) == "self-hosted"

    def test_unrecognized_label_raises(self):
        with pytest.raises(pgd.UnrecognizedRunnerLabelError):
            pgd.classify_runner_labels(["some-mystery-runner"])

    def test_unrecognized_label_error_is_a_value_error(self):
        # design requires failing loudly, not guessing
        with pytest.raises(ValueError):
            pgd.classify_runner_labels(["totally-unknown"])

    def test_unrecognized_label_error_message_includes_labels(self):
        labels = ["mystery-label"]
        with pytest.raises(pgd.UnrecognizedRunnerLabelError) as excinfo:
            pgd.classify_runner_labels(labels)
        assert excinfo.value.labels == labels
        assert "mystery-label" in str(excinfo.value)

    def test_empty_labels_raises(self):
        with pytest.raises(pgd.UnrecognizedRunnerLabelError):
            pgd.classify_runner_labels([])

    def test_first_matching_label_wins_when_multiple_present(self):
        # first label in the list that's recognized should be used
        assert pgd.classify_runner_labels(["ubuntu-latest", "windows-latest"]) == "linux-x64-default"

    def test_unaliased_label_still_raises_when_aliases_given(self):
        aliases = {"some-other-label": "linux-arm64"}
        with pytest.raises(pgd.UnrecognizedRunnerLabelError):
            pgd.classify_runner_labels(["ubuntu-latest-16-core-oss"], aliases=aliases)

    def test_alias_resolves_a_label_the_builtin_patterns_do_not_match(self):
        # e.g. next.js's custom "-oss" suffix on an otherwise-standard sized runner
        aliases = {"ubuntu-latest-16-core-oss": "linux-x64-16-core"}
        assert pgd.classify_runner_labels(["ubuntu-latest-16-core-oss"], aliases=aliases) == "linux-x64-16-core"

    def test_builtin_pattern_takes_priority_over_an_alias_for_the_same_label(self):
        # an alias should never override a label ci-cost already understands
        aliases = {"ubuntu-latest": "macos"}
        assert pgd.classify_runner_labels(["ubuntu-latest"], aliases=aliases) == "linux-x64-default"

    def test_self_hosted_label_ignores_aliases(self):
        aliases = {"self-hosted": "linux-x64-default"}
        assert pgd.classify_runner_labels(["self-hosted"], aliases=aliases) == "self-hosted"

    def test_no_aliases_argument_behaves_as_before(self):
        with pytest.raises(pgd.UnrecognizedRunnerLabelError):
            pgd.classify_runner_labels(["some-mystery-runner"])

    def test_vendor_attribution_alias_resolves_to_the_pseudo_class_verbatim(self):
        # classify_runner_labels doesn't need to know about vendor: aliases
        # specially -- it already returns whatever the alias maps to.
        aliases = {"blacksmith-2vcpu-ubuntu": "vendor:blacksmith"}
        assert pgd.classify_runner_labels(["blacksmith-2vcpu-ubuntu"], aliases=aliases) == "vendor:blacksmith"


# ---------------------------------------------------------------------------
# load_runner_label_aliases
# ---------------------------------------------------------------------------

class TestLoadRunnerLabelAliases:
    def test_missing_file_returns_empty_dict(self, tmp_path):
        path = tmp_path / "does-not-exist.json"
        assert pgd.load_runner_label_aliases(str(path)) == {}

    def test_loads_a_valid_alias_file(self, tmp_path):
        path = tmp_path / "aliases.json"
        path.write_text(json.dumps({"ubuntu-latest-16-core-oss": "linux-x64-16-core"}))
        assert pgd.load_runner_label_aliases(str(path)) == {"ubuntu-latest-16-core-oss": "linux-x64-16-core"}

    def test_rejects_a_value_that_is_not_a_known_runner_class(self, tmp_path):
        path = tmp_path / "aliases.json"
        path.write_text(json.dumps({"my-label": "totally-made-up-class"}))
        with pytest.raises(pgd.InvalidRunnerLabelAliasError):
            pgd.load_runner_label_aliases(str(path))

    def test_rejects_self_hosted_as_an_alias_target(self, tmp_path):
        # aliasing into self-hosted would exclude a job from pricing exactly
        # where a human confirmed it wasn't self-hosted
        path = tmp_path / "aliases.json"
        path.write_text(json.dumps({"my-label": "self-hosted"}))
        with pytest.raises(pgd.InvalidRunnerLabelAliasError):
            pgd.load_runner_label_aliases(str(path))

    def test_rejects_a_non_object_top_level_value(self, tmp_path):
        path = tmp_path / "aliases.json"
        path.write_text(json.dumps(["not", "an", "object"]))
        with pytest.raises(pgd.InvalidRunnerLabelAliasError):
            pgd.load_runner_label_aliases(str(path))

    def test_accepts_a_vendor_attribution_alias_for_a_known_vendor_id(self, tmp_path):
        path = tmp_path / "aliases.json"
        path.write_text(json.dumps({"blacksmith-2vcpu-ubuntu": "vendor:blacksmith"}))
        aliases = pgd.load_runner_label_aliases(str(path), known_vendor_ids={"blacksmith", "github-actions"})
        assert aliases == {"blacksmith-2vcpu-ubuntu": "vendor:blacksmith"}

    def test_rejects_a_vendor_attribution_alias_for_an_unknown_vendor_id(self, tmp_path):
        path = tmp_path / "aliases.json"
        path.write_text(json.dumps({"my-label": "vendor:not-a-real-vendor"}))
        with pytest.raises(pgd.InvalidRunnerLabelAliasError):
            pgd.load_runner_label_aliases(str(path), known_vendor_ids={"blacksmith", "github-actions"})

    def test_rejects_a_vendor_attribution_alias_when_known_vendor_ids_not_supplied(self, tmp_path):
        # An unvalidated vendor id would be a guess -- refuse rather than trust it.
        path = tmp_path / "aliases.json"
        path.write_text(json.dumps({"my-label": "vendor:blacksmith"}))
        with pytest.raises(pgd.InvalidRunnerLabelAliasError):
            pgd.load_runner_label_aliases(str(path))

    def test_rejects_a_vendor_attribution_alias_with_an_empty_vendor_id(self, tmp_path):
        path = tmp_path / "aliases.json"
        path.write_text(json.dumps({"my-label": "vendor:"}))
        with pytest.raises(pgd.InvalidRunnerLabelAliasError):
            pgd.load_runner_label_aliases(str(path), known_vendor_ids={"blacksmith"})


# ---------------------------------------------------------------------------
# _parse_timestamp
# ---------------------------------------------------------------------------

class TestParseTimestamp:
    def test_z_suffixed_timestamp_parses(self):
        dt = pgd.parse_github_timestamp("2024-01-01T00:00:00Z")
        assert dt.year == 2024
        assert dt.month == 1
        assert dt.day == 1
        assert dt.tzinfo is not None
        assert dt.utcoffset() == timedelta(0)

    def test_z_suffixed_timestamp_with_time(self):
        dt = pgd.parse_github_timestamp("2024-06-15T13:45:30Z")
        assert dt.hour == 13
        assert dt.minute == 45
        assert dt.second == 30


# ---------------------------------------------------------------------------
# job_duration_minutes
# ---------------------------------------------------------------------------

class TestJobDurationMinutes:
    def test_returns_none_when_not_completed(self):
        job = {
            "status": "in_progress",
            "started_at": "2024-01-01T00:00:00Z",
            "completed_at": "2024-01-01T00:05:00Z",
        }
        assert pgd.compute_job_duration_minutes(job) is None

    def test_returns_none_when_started_at_missing(self):
        job = {
            "status": "completed",
            "started_at": None,
            "completed_at": "2024-01-01T00:05:00Z",
        }
        assert pgd.compute_job_duration_minutes(job) is None

    def test_returns_none_when_completed_at_missing(self):
        job = {
            "status": "completed",
            "started_at": "2024-01-01T00:00:00Z",
            "completed_at": None,
        }
        assert pgd.compute_job_duration_minutes(job) is None

    def test_returns_none_when_both_timestamps_absent(self):
        job = {"status": "completed"}
        assert pgd.compute_job_duration_minutes(job) is None

    def test_correct_duration_five_and_half_minutes(self):
        job = {
            "status": "completed",
            "started_at": "2024-01-01T00:00:00Z",
            "completed_at": "2024-01-01T00:05:30Z",
            "runner_id": 1,
        }
        assert pgd.compute_job_duration_minutes(job) == pytest.approx(5.5)

    def test_correct_duration_over_an_hour(self):
        job = {
            "status": "completed",
            "started_at": "2024-01-01T10:00:00Z",
            "completed_at": "2024-01-01T11:30:00Z",
            "runner_id": 1,
        }
        assert pgd.compute_job_duration_minutes(job) == pytest.approx(90.0)

    def test_duration_is_positive(self):
        job = {
            "status": "completed",
            "started_at": "2024-01-01T00:00:00Z",
            "completed_at": "2024-01-01T00:00:45Z",
            "runner_id": 1,
        }
        duration = pgd.compute_job_duration_minutes(job)
        assert duration > 0
        assert duration == pytest.approx(0.75)

    def test_returns_none_for_skipped_job_with_no_runner_assigned(self):
        # Real shape observed from the GitHub API: a job skipped by an `if:`
        # condition still gets completed/started/completed_at timestamps a
        # second apart, but runner_id stays null since it never ran anywhere.
        job = {
            "status": "completed",
            "conclusion": "skipped",
            "started_at": "2024-01-01T00:00:00Z",
            "completed_at": "2024-01-01T00:00:01Z",
            "runner_id": None,
            "runner_name": None,
            "labels": [],
        }
        assert pgd.compute_job_duration_minutes(job) is None

    def test_returns_none_when_runner_id_missing_entirely(self):
        # Same guard should apply even if the key is absent rather than null.
        job = {
            "status": "completed",
            "started_at": "2024-01-01T00:00:00Z",
            "completed_at": "2024-01-01T00:05:00Z",
        }
        assert pgd.compute_job_duration_minutes(job) is None

    def test_still_counts_completed_job_with_runner_id_present(self):
        # Guard against a fix that's too broad and starts dropping real jobs.
        job = {
            "status": "completed",
            "conclusion": "success",
            "started_at": "2024-01-01T00:00:00Z",
            "completed_at": "2024-01-01T00:10:00Z",
            "runner_id": 12345,
            "runner_name": "GitHub Actions 4",
            "labels": ["ubuntu-latest"],
        }
        assert pgd.compute_job_duration_minutes(job) == pytest.approx(10.0)

    def test_raises_when_completed_at_precedes_started_at_with_real_runner(self):
        # A job with a runner_id (so it's treated as having actually run)
        # must never silently subtract minutes from the total if its
        # timestamps are inverted for some other reason — fail loudly
        # instead of guessing.
        job = {
            "status": "completed",
            "started_at": "2024-01-01T00:00:05Z",
            "completed_at": "2024-01-01T00:00:04Z",
            "runner_id": 1,
            "labels": ["ubuntu-latest"],
        }
        with pytest.raises(ValueError):
            pgd.compute_job_duration_minutes(job)


# ---------------------------------------------------------------------------
# estimate_max_runs
# ---------------------------------------------------------------------------

class TestEstimateMaxRuns:
    def _iso(self, dt):
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    def test_projects_recent_activity_across_the_window_with_margin(self, monkeypatch):
        # 20 runs spread evenly over the most recent 10 days -> 2 runs/day.
        # For a 30-day window that projects to 60 runs before margin, which
        # is still well under the floor, so the floor should win.
        now = datetime.now(timezone.utc)
        sample = [
            {"id": i, "created_at": self._iso(now - timedelta(days=i / 2))}
            for i in range(20)
        ]

        monkeypatch.setattr(
            pgd,
            "fetch_all_pages_from_github_api",
            lambda path, list_key=None, params=None, max_items=None: sample,
        )

        max_runs, runs_per_day = pgd.estimate_max_runs("acme", "widgets", window_days=30)

        # span is 9.5 days (ids 0..19 at half-day steps), so 20 / 9.5 runs/day.
        assert runs_per_day == pytest.approx(20 / 9.5, rel=1e-6)
        assert max_runs == pgd.MAX_RUNS_FLOOR

    def test_busy_repo_projects_above_the_floor(self, monkeypatch):
        # 50 runs spread over the most recent 1 day -> 50 runs/day. Over a
        # 90-day window with the safety margin that's well above the floor,
        # so the projected estimate (clamped to the ceiling) should be used.
        now = datetime.now(timezone.utc)
        sample = [
            {"id": i, "created_at": self._iso(now - timedelta(days=i / 50))}
            for i in range(50)
        ]

        monkeypatch.setattr(
            pgd,
            "fetch_all_pages_from_github_api",
            lambda path, list_key=None, params=None, max_items=None: sample,
        )

        max_runs, runs_per_day = pgd.estimate_max_runs("acme", "widgets", window_days=90)

        expected = int(min(runs_per_day * 90 * pgd.MAX_RUNS_SAFETY_MARGIN, pgd.MAX_RUNS_CEILING))
        assert max_runs == expected
        assert max_runs > pgd.MAX_RUNS_FLOOR

    def test_clamps_to_ceiling_for_an_extremely_busy_repo(self, monkeypatch):
        now = datetime.now(timezone.utc)
        # 50 runs within the last hour -> a huge runs/day rate.
        sample = [
            {"id": i, "created_at": self._iso(now - timedelta(minutes=i))}
            for i in range(50)
        ]

        monkeypatch.setattr(
            pgd,
            "fetch_all_pages_from_github_api",
            lambda path, list_key=None, params=None, max_items=None: sample,
        )

        max_runs, runs_per_day = pgd.estimate_max_runs("acme", "widgets", window_days=90)

        assert max_runs == pgd.MAX_RUNS_CEILING

    def test_fewer_than_two_runs_falls_back_to_the_floor_with_no_rate(self, monkeypatch):
        monkeypatch.setattr(
            pgd,
            "fetch_all_pages_from_github_api",
            lambda path, list_key=None, params=None, max_items=None: [],
        )

        max_runs, runs_per_day = pgd.estimate_max_runs("acme", "widgets", window_days=30)

        assert max_runs == pgd.MAX_RUNS_FLOOR
        assert runs_per_day is None

    def test_requests_a_single_page_with_no_since_filter(self, monkeypatch):
        captured = {}

        def fake_fetch(path, list_key=None, params=None, max_items=None):
            captured["path"] = path
            captured["list_key"] = list_key
            captured["params"] = params
            captured["max_items"] = max_items
            return []

        monkeypatch.setattr(pgd, "fetch_all_pages_from_github_api", fake_fetch)

        pgd.estimate_max_runs("acme", "widgets", window_days=30)

        assert captured["path"] == "/repos/acme/widgets/actions/runs"
        assert captured["list_key"] == "workflow_runs"
        assert captured["params"] == {}
        assert captured["max_items"] == pgd.PER_PAGE


# ---------------------------------------------------------------------------
# sample_usage
# ---------------------------------------------------------------------------

class TestSampleUsage:
    def _iso(self, dt):
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    def test_sums_minutes_per_class_and_extrapolates_monthly(self, monkeypatch):
        now = datetime.now(timezone.utc)
        run1_created = now - timedelta(days=10)
        run2_created = now - timedelta(days=5)

        runs = [
            {"id": 1, "created_at": self._iso(run1_created)},
            {"id": 2, "created_at": self._iso(run2_created)},
        ]

        jobs_by_run = {
            1: [
                {
                    "status": "completed",
                    "started_at": "2024-01-01T00:00:00Z",
                    "completed_at": "2024-01-01T01:00:00Z",  # 60 min
                    "runner_id": 1,
                    "labels": ["ubuntu-latest"],
                },
                {
                    "status": "completed",
                    "started_at": "2024-01-01T00:00:00Z",
                    "completed_at": "2024-01-01T00:40:00Z",  # 40 min
                    "runner_id": 2,
                    "labels": ["ubuntu-latest"],
                },
                {
                    # not completed -> should be skipped without crashing
                    "status": "in_progress",
                    "started_at": "2024-01-01T00:00:00Z",
                    "completed_at": None,
                    "runner_id": 3,
                    "labels": ["ubuntu-latest"],
                },
            ],
            2: [
                {
                    "status": "completed",
                    "started_at": "2024-01-01T00:00:00Z",
                    "completed_at": "2024-01-01T00:50:00Z",  # 50 min
                    "runner_id": 4,
                    "labels": ["windows-2022"],
                },
            ],
        }

        def fake_list_workflow_runs(owner, repo, since=None, max_runs=200):
            assert owner == "acme"
            assert repo == "widgets"
            return runs

        def fake_list_jobs_for_run(owner, repo, run_id):
            return jobs_by_run[run_id]

        monkeypatch.setattr(pgd, "list_workflow_runs", fake_list_workflow_runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", fake_list_jobs_for_run)

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)

        assert profile.sampled_run_count == 2
        assert profile.sampled_job_count == 3  # skipped in-progress job not counted

        assert profile.per_class_minutes_sampled["linux-x64-default"] == pytest.approx(100.0)
        assert profile.per_class_minutes_sampled["windows-x64"] == pytest.approx(50.0)

        # earliest run was 10 days ago -> sampled_days ~ 10 (allow small test-runtime drift)
        assert profile.sampled_days == pytest.approx(10.0, abs=0.02)

        expected_linux_monthly = 100.0 / profile.sampled_days * 30.0
        expected_windows_monthly = 50.0 / profile.sampled_days * 30.0
        assert profile.per_class_minutes_monthly["linux-x64-default"] == pytest.approx(expected_linux_monthly)
        assert profile.per_class_minutes_monthly["windows-x64"] == pytest.approx(expected_windows_monthly)

    def test_skips_jobs_with_no_completed_duration_without_crashing(self, monkeypatch):
        now = datetime.now(timezone.utc)
        runs = [{"id": 1, "created_at": self._iso(now - timedelta(days=1))}]
        jobs = [
            {"status": "queued", "started_at": None, "completed_at": None, "labels": ["ubuntu-latest"]},
            {"status": "in_progress", "started_at": "2024-01-01T00:00:00Z", "completed_at": None, "labels": ["ubuntu-latest"]},
        ]

        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: jobs)

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)

        assert profile.sampled_job_count == 0
        assert profile.per_class_minutes_sampled == {}
        assert profile.per_class_minutes_monthly == {}

    def test_sampled_days_floors_at_one(self, monkeypatch):
        now = datetime.now(timezone.utc)
        # run created just a few seconds ago -> sampled_days would be << 1 without flooring
        runs = [{"id": 1, "created_at": self._iso(now)}]
        jobs = [
            {
                "status": "completed",
                "started_at": "2024-01-01T00:00:00Z",
                "completed_at": "2024-01-01T00:10:00Z",
                "runner_id": 1,
                "labels": ["ubuntu-latest"],
            }
        ]
        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: jobs)

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)
        assert profile.sampled_days == pytest.approx(1.0, abs=0.01)
        assert profile.low_confidence is True
        assert profile.sampled_job_count == 1

    def test_low_confidence_false_with_full_window_of_history(self, monkeypatch):
        now = datetime.now(timezone.utc)
        runs = [{"id": 1, "created_at": self._iso(now - timedelta(days=10))}]
        jobs = [
            {
                "status": "completed",
                "started_at": "2024-01-01T00:00:00Z",
                "completed_at": "2024-01-01T00:10:00Z",
                "runner_id": 1,
                "labels": ["ubuntu-latest"],
            }
        ]
        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: jobs)

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)
        assert profile.low_confidence is False
        assert profile.sampled_job_count == 1

    def test_skipped_job_with_empty_labels_does_not_crash_sampling(self, monkeypatch):
        # Regression test: a skipped job (no runner ever assigned) used to
        # reach classify_runner_labels with an empty labels list and raise
        # UnrecognizedRunnerLabelError, aborting the whole sample.
        now = datetime.now(timezone.utc)
        runs = [{"id": 1, "created_at": self._iso(now - timedelta(days=1))}]
        jobs = [
            {
                "status": "completed",
                "conclusion": "skipped",
                "started_at": "2024-01-01T00:00:00Z",
                "completed_at": "2024-01-01T00:00:01Z",
                "runner_id": None,
                "runner_name": None,
                "labels": [],
            },
            {
                "status": "completed",
                "conclusion": "success",
                "started_at": "2024-01-01T00:00:00Z",
                "completed_at": "2024-01-01T00:10:00Z",
                "runner_id": 1,
                "runner_name": "GitHub Actions 1",
                "labels": ["ubuntu-latest"],
            },
        ]

        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: jobs)

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)

        assert profile.sampled_job_count == 1
        assert profile.per_class_minutes_sampled == {"linux-x64-default": pytest.approx(10.0)}

    def test_no_runs_uses_window_days_as_sampled_days(self, monkeypatch):
        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: [])
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: [])

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=14, max_runs=200)

        assert profile.sampled_run_count == 0
        assert profile.sampled_job_count == 0
        assert profile.sampled_days == 14.0
        assert profile.per_class_minutes_sampled == {}

    def test_label_aliases_resolve_a_custom_label_instead_of_raising(self, monkeypatch):
        now = datetime.now(timezone.utc)
        runs = [{"id": 1, "created_at": self._iso(now - timedelta(days=1))}]
        jobs = [
            {
                "status": "completed",
                "started_at": "2024-01-01T00:00:00Z",
                "completed_at": "2024-01-01T00:10:00Z",
                "runner_id": 1,
                "labels": ["ubuntu-latest-16-core-oss"],
            }
        ]
        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: jobs)

        # Without an alias, this label is unrecognized.
        with pytest.raises(pgd.UnrecognizedRunnerLabelError):
            pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)

        profile = pgd.sample_ci_usage_from_github(
            "acme",
            "widgets",
            window_days=30,
            max_runs=200,
            label_aliases={"ubuntu-latest-16-core-oss": "linux-x64-16-core"},
        )
        assert profile.per_class_minutes_sampled == {"linux-x64-16-core": pytest.approx(10.0)}

    def test_job_fetches_run_concurrently_not_one_at_a_time(self, monkeypatch):
        # Regression test for the sequential-fetch bottleneck: with N runs and
        # a thread pool, all N list_jobs_for_run calls should be in flight
        # together (up to JOB_FETCH_CONCURRENCY), not called one after another
        # waiting for each to return before starting the next.
        import threading
        import time

        now = datetime.now(timezone.utc)
        run_count = 5
        runs = [
            {"id": i, "created_at": self._iso(now - timedelta(days=1))} for i in range(run_count)
        ]

        concurrent_calls = []
        lock = threading.Lock()
        barrier = threading.Barrier(run_count, timeout=2)

        def fake_list_jobs_for_run(owner, repo, run_id):
            with lock:
                concurrent_calls.append(run_id)
            # Every call must reach this point before any of them proceed --
            # only possible if all run_count calls are in flight at once.
            barrier.wait()
            return []

        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", fake_list_jobs_for_run)

        pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)

        assert len(concurrent_calls) == run_count

    def test_sums_correctly_across_many_concurrently_fetched_runs(self, monkeypatch):
        now = datetime.now(timezone.utc)
        run_count = 25
        runs = [
            {"id": i, "created_at": self._iso(now - timedelta(days=1))} for i in range(run_count)
        ]

        def fake_list_jobs_for_run(owner, repo, run_id):
            return [
                {
                    "status": "completed",
                    "started_at": "2024-01-01T00:00:00Z",
                    "completed_at": "2024-01-01T00:01:00Z",  # 1 min
                    "runner_id": 1,
                    "labels": ["ubuntu-latest"],
                }
            ]

        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", fake_list_jobs_for_run)

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)

        assert profile.sampled_job_count == run_count
        assert profile.per_class_minutes_sampled["linux-x64-default"] == pytest.approx(float(run_count))

    def test_error_from_one_run_still_raises_and_stops_the_sample(self, monkeypatch):
        now = datetime.now(timezone.utc)
        run_count = 20
        runs = [
            {"id": i, "created_at": self._iso(now - timedelta(days=1))} for i in range(run_count)
        ]

        def fake_list_jobs_for_run(owner, repo, run_id):
            if run_id == 7:
                raise pgd.GitHubApiError("simulated 502")
            return []

        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", fake_list_jobs_for_run)

        with pytest.raises(pgd.GitHubApiError):
            pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)

    def test_unrecognized_label_from_one_job_still_raises_and_stops_the_sample(self, monkeypatch):
        now = datetime.now(timezone.utc)
        runs = [{"id": 1, "created_at": self._iso(now - timedelta(days=1))}]
        jobs = [
            {
                "status": "completed",
                "started_at": "2024-01-01T00:00:00Z",
                "completed_at": "2024-01-01T00:10:00Z",
                "runner_id": 1,
                "labels": ["some-totally-unknown-label"],
            }
        ]
        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: jobs)

        with pytest.raises(pgd.UnrecognizedRunnerLabelError):
            pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)


# ---------------------------------------------------------------------------
# sample_usage: auto-sized --max-runs
# ---------------------------------------------------------------------------

class TestSampleUsageAutoMaxRuns:
    def _iso(self, dt):
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    def test_max_runs_none_triggers_auto_estimate_and_records_it(self, monkeypatch):
        now = datetime.now(timezone.utc)
        runs = [{"id": 1, "created_at": self._iso(now - timedelta(days=1))}]

        monkeypatch.setattr(pgd, "estimate_max_runs", lambda owner, repo, window_days: (350, 12.5))
        monkeypatch.setattr(
            pgd,
            "list_workflow_runs",
            lambda owner, repo, since=None, max_runs=None: runs if max_runs == 350 else (_ for _ in ()).throw(
                AssertionError(f"expected the auto-estimated cap, got max_runs={max_runs}")
            ),
        )
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: [])

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=None)

        assert profile.max_runs_used == 350
        assert profile.max_runs_auto is True
        assert profile.estimated_runs_per_day == pytest.approx(12.5)
        assert profile.window_possibly_truncated is False

    def test_explicit_max_runs_skips_the_estimate(self, monkeypatch):
        def fail_if_called(owner, repo, window_days):
            raise AssertionError("estimate_max_runs should not run when max_runs is given explicitly")

        monkeypatch.setattr(pgd, "estimate_max_runs", fail_if_called)
        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: [])
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: [])

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=75)

        assert profile.max_runs_used == 75
        assert profile.max_runs_auto is False
        assert profile.estimated_runs_per_day is None

    def test_window_possibly_truncated_when_sampled_run_count_hits_the_cap(self, monkeypatch):
        now = datetime.now(timezone.utc)
        runs = [{"id": i, "created_at": self._iso(now - timedelta(days=1))} for i in range(5)]

        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: [])

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=5)

        assert profile.sampled_run_count == 5
        assert profile.window_possibly_truncated is True

    def test_window_not_truncated_when_sample_falls_short_of_the_cap(self, monkeypatch):
        now = datetime.now(timezone.utc)
        runs = [{"id": 1, "created_at": self._iso(now - timedelta(days=1))}]

        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: [])

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)

        assert profile.sampled_run_count == 1
        assert profile.window_possibly_truncated is False


# ---------------------------------------------------------------------------
# read_github_token
# ---------------------------------------------------------------------------

class FakeCompletedProcess:
    def __init__(self, returncode=0, stdout=""):
        self.returncode = returncode
        self.stdout = stdout


@pytest.fixture
def no_gh_cli(monkeypatch):
    """Make `gh auth token` behave as if the CLI isn't installed.

    Without this, any test asserting "no token available" would pick up the
    real `gh` token of whoever runs the suite — passing or failing based on
    the developer's machine, and pulling a live credential into the test.
    """
    def gh_not_installed(*args, **kwargs):
        raise FileNotFoundError("gh")

    monkeypatch.setattr(pgd.subprocess, "run", gh_not_installed)


class TestGetAuthToken:
    def test_raises_when_no_token_set_and_no_gh_cli(self, monkeypatch, no_gh_cli):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.delenv("GH_TOKEN", raising=False)
        with pytest.raises(pgd.GitHubApiError):
            pgd.read_github_token()

    def test_uses_github_token_when_set(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "fake-token-for-tests")
        monkeypatch.delenv("GH_TOKEN", raising=False)
        assert pgd.read_github_token() == "fake-token-for-tests"

    def test_falls_back_to_gh_token_when_github_token_absent(self, monkeypatch):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.setenv("GH_TOKEN", "fake-gh-token-for-tests")
        assert pgd.read_github_token() == "fake-gh-token-for-tests"

    def test_github_token_takes_priority_over_gh_token(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "fake-github-token-for-tests")
        monkeypatch.setenv("GH_TOKEN", "fake-gh-token-for-tests")
        assert pgd.read_github_token() == "fake-github-token-for-tests"

    def test_falls_back_to_gh_cli_when_no_env_token(self, monkeypatch):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.delenv("GH_TOKEN", raising=False)
        captured = {}

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            return FakeCompletedProcess(stdout="fake-cli-token-for-tests\n")

        monkeypatch.setattr(pgd.subprocess, "run", fake_run)
        assert pgd.read_github_token() == "fake-cli-token-for-tests"
        assert captured["argv"] == ["gh", "auth", "token"]

    def test_env_token_wins_over_gh_cli(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "fake-env-token-for-tests")
        monkeypatch.delenv("GH_TOKEN", raising=False)

        def gh_must_not_run(*args, **kwargs):
            raise AssertionError("gh should not be consulted when an env token is set")

        monkeypatch.setattr(pgd.subprocess, "run", gh_must_not_run)
        assert pgd.read_github_token() == "fake-env-token-for-tests"

    def test_raises_when_gh_cli_is_not_logged_in(self, monkeypatch):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.delenv("GH_TOKEN", raising=False)
        monkeypatch.setattr(
            pgd.subprocess, "run", lambda *a, **k: FakeCompletedProcess(returncode=1)
        )
        with pytest.raises(pgd.GitHubApiError):
            pgd.read_github_token()

    def test_raises_when_gh_cli_returns_empty_output(self, monkeypatch):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.delenv("GH_TOKEN", raising=False)
        monkeypatch.setattr(
            pgd.subprocess, "run", lambda *a, **k: FakeCompletedProcess(stdout="  \n")
        )
        with pytest.raises(pgd.GitHubApiError):
            pgd.read_github_token()

    def test_raises_when_gh_cli_times_out(self, monkeypatch):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.delenv("GH_TOKEN", raising=False)

        def gh_times_out(*args, **kwargs):
            raise pgd.subprocess.TimeoutExpired(cmd="gh", timeout=1)

        monkeypatch.setattr(pgd.subprocess, "run", gh_times_out)
        with pytest.raises(pgd.GitHubApiError):
            pgd.read_github_token()

    def test_error_message_names_both_env_and_gh_login(self, monkeypatch, no_gh_cli):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.delenv("GH_TOKEN", raising=False)
        with pytest.raises(pgd.GitHubApiError) as excinfo:
            pgd.read_github_token()
        message = str(excinfo.value)
        assert "GITHUB_TOKEN" in message
        assert "gh auth login" in message

    def test_request_builds_bearer_header_from_fake_token(self, monkeypatch):
        # Verify the Authorization header is built correctly using an
        # obviously-fake token value; never assert against a real one.
        monkeypatch.setenv("GITHUB_TOKEN", "fake-token-for-tests")
        monkeypatch.delenv("GH_TOKEN", raising=False)

        captured = {}

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return b'{"ok": true}'

        def fake_urlopen(req):
            captured["auth_header"] = req.get_header("Authorization")
            return FakeResponse()

        monkeypatch.setattr(pgd.urllib.request, "urlopen", fake_urlopen)

        pgd.call_github_api("/some/path")

        assert captured["auth_header"] == "Bearer fake-token-for-tests"

    def test_request_urlencodes_query_params(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "fake-token-for-tests")
        monkeypatch.delenv("GH_TOKEN", raising=False)

        captured = {}

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return b'{"ok": true}'

        def fake_urlopen(req):
            captured["url"] = req.full_url
            return FakeResponse()

        monkeypatch.setattr(pgd.urllib.request, "urlopen", fake_urlopen)

        pgd.call_github_api("/some/path", params={"created": ">=2024-01-01T00:00:00Z", "page": 1})

        assert captured["url"] == (
            "https://api.github.com/some/path"
            "?created=%3E%3D2024-01-01T00%3A00%3A00Z&page=1"
        )


# ---------------------------------------------------------------------------
# UsageProfile.to_dict
# ---------------------------------------------------------------------------

class TestUsageProfileToDict:
    def test_shape_and_rounding(self):
        profile = pgd.UsageProfile(
            owner="acme",
            repo="widgets",
            window_days=30,
            sampled_days=9.87,
            sampled_run_count=5,
            sampled_job_count=12,
            max_runs_used=200,
            max_runs_auto=True,
            window_possibly_truncated=False,
            estimated_runs_per_day=3.456,
            per_class_minutes_sampled={"linux": 123.456, "windows": 10.001},
            per_class_minutes_monthly={"linux": 987.654, "windows": 33.336},
        )
        d = profile.to_dict()

        assert d == {
            "owner": "acme",
            "repo": "widgets",
            "window_days": 30,
            "sampled_days": 9.87,
            "measured_minutes": 133.46,
            "extrapolation_factor": 3.04,
            "sampled_run_count": 5,
            "sampled_job_count": 12,
            "max_runs_used": 200,
            "max_runs_auto": True,
            "repo_visibility": "private",
            "window_possibly_truncated": False,
            "estimated_runs_per_day": 3.46,
            "low_confidence": False,
            "per_class_minutes_sampled": {"linux": 123.46, "windows": 10.0},
            "per_class_minutes_monthly": {"linux": 987.65, "windows": 33.34},
        }

    def test_empty_dicts_default(self):
        profile = pgd.UsageProfile(
            owner="acme",
            repo="widgets",
            window_days=30,
            sampled_days=1.0,
            sampled_run_count=0,
            sampled_job_count=0,
            max_runs_used=200,
            max_runs_auto=False,
        )
        d = profile.to_dict()
        assert d["per_class_minutes_sampled"] == {}
        assert d["per_class_minutes_monthly"] == {}
        assert d["estimated_runs_per_day"] is None
        assert d["window_possibly_truncated"] is False


# ---------------------------------------------------------------------------
# _paginate
# ---------------------------------------------------------------------------

class TestPaginate:
    def test_stops_when_page_shorter_than_per_page(self, monkeypatch):
        page1_items = [{"id": i} for i in range(pgd.PER_PAGE)]  # full page: 100 items
        page2_items = [{"id": i} for i in range(pgd.PER_PAGE, pgd.PER_PAGE + 7)]  # 7 items

        calls = []

        def fake_request(path, params=None):
            calls.append(dict(params))
            page = params["page"]
            if page == 1:
                return {"things": page1_items}
            elif page == 2:
                return {"things": page2_items}
            raise AssertionError("should not request a third page")

        monkeypatch.setattr(pgd, "call_github_api", fake_request)

        result = pgd.fetch_all_pages_from_github_api("/some/path", list_key="things")

        assert result == page1_items + page2_items
        assert len(calls) == 2
        assert calls[0]["page"] == 1
        assert calls[1]["page"] == 2

    def test_stops_immediately_when_first_page_is_short(self, monkeypatch):
        items = [{"id": 1}, {"id": 2}]

        def fake_request(path, params=None):
            return {"things": items}

        monkeypatch.setattr(pgd, "call_github_api", fake_request)

        result = pgd.fetch_all_pages_from_github_api("/some/path", list_key="things")
        assert result == items

    def test_max_items_cutoff(self, monkeypatch):
        page1_items = [{"id": i} for i in range(pgd.PER_PAGE)]  # full page
        page2_items = [{"id": i} for i in range(pgd.PER_PAGE, pgd.PER_PAGE * 2)]  # full page
        cutoff = pgd.PER_PAGE + pgd.PER_PAGE // 2  # partway into page 2

        def fake_request(path, params=None):
            page = params["page"]
            if page == 1:
                return {"things": page1_items}
            elif page == 2:
                return {"things": page2_items}
            raise AssertionError("should not request a third page")

        monkeypatch.setattr(pgd, "call_github_api", fake_request)

        result = pgd.fetch_all_pages_from_github_api("/some/path", list_key="things", max_items=cutoff)

        assert len(result) == cutoff
        assert result == (page1_items + page2_items)[:cutoff]

    def test_max_items_cutoff_within_first_page(self, monkeypatch):
        page1_items = [{"id": i} for i in range(pgd.PER_PAGE)]

        def fake_request(path, params=None):
            return {"things": page1_items}

        monkeypatch.setattr(pgd, "call_github_api", fake_request)

        result = pgd.fetch_all_pages_from_github_api("/some/path", list_key="things", max_items=5)
        assert result == page1_items[:5]

    def test_no_list_key_uses_raw_data(self, monkeypatch):
        items = [{"id": 1}, {"id": 2}]

        def fake_request(path, params=None):
            return items

        monkeypatch.setattr(pgd, "call_github_api", fake_request)

        result = pgd.fetch_all_pages_from_github_api("/some/path", list_key=None)
        assert result == items


# ---------------------------------------------------------------------------
# main() --output flag
# ---------------------------------------------------------------------------

class TestMainOutputFlag:
    def _iso(self, dt):
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    def _mock_a_single_run_with_one_job(self, monkeypatch):
        now = datetime.now(timezone.utc)
        runs = [{"id": 1, "created_at": self._iso(now - timedelta(days=5))}]
        jobs = [
            {
                "status": "completed",
                "started_at": "2024-01-01T00:00:00Z",
                "completed_at": "2024-01-01T00:10:00Z",
                "runner_id": 1,
                "labels": ["ubuntu-latest"],
            }
        ]
        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: jobs)
        monkeypatch.setattr(pgd, "estimate_max_runs", lambda owner, repo, window_days: (200, None))

    def _write_minimal_catalog(self, tmp_path):
        catalog_path = tmp_path / "pricing-catalog.json"
        catalog_path.write_text(json.dumps({
            "catalog_version": "0.1.0",
            "disclaimer": "test",
            "vendors": {
                "github-actions": {
                    "pricing_model": "per_minute_by_runner_class",
                    "plan_tier": "Team",
                    "source_url": "https://example.com",
                    "snapshot_date": "2026-08-02",
                    "base_monthly_cost": 0,
                    "rates": {"linux-x64-default": 0.006},
                },
            },
        }))
        return str(catalog_path)

    def test_output_flag_writes_valid_json_and_still_prints_to_stdout(self, tmp_path, monkeypatch, capsys):
        self._mock_a_single_run_with_one_job(monkeypatch)
        output_path = tmp_path / "usage-profile.json"
        catalog_path = self._write_minimal_catalog(tmp_path)

        pgd.main(["acme/widgets", "--output", str(output_path), "--pricing-catalog", catalog_path])

        assert output_path.exists()
        written = json.loads(output_path.read_text())
        assert written["owner"] == "acme"
        assert written["repo"] == "widgets"
        assert "linux-x64-default" in written["per_class_minutes_monthly"]

        captured = capsys.readouterr()
        printed = json.loads(captured.out)
        assert printed == written

    def test_without_output_flag_no_file_written_only_stdout(self, tmp_path, monkeypatch, capsys):
        self._mock_a_single_run_with_one_job(monkeypatch)
        catalog_path = self._write_minimal_catalog(tmp_path)

        # Default behavior unchanged: the file-writing branch must not run at
        # all when --output isn't given, so os.makedirs must never be called.
        def fail_if_called(*args, **kwargs):
            raise AssertionError("os.makedirs should not be called without --output")

        monkeypatch.setattr(pgd.os, "makedirs", fail_if_called)

        pgd.main(["acme/widgets", "--pricing-catalog", catalog_path])

        captured = capsys.readouterr()
        printed = json.loads(captured.out)
        assert printed["owner"] == "acme"
        assert printed["repo"] == "widgets"

    def test_output_flag_creates_missing_parent_directory(self, tmp_path, monkeypatch):
        self._mock_a_single_run_with_one_job(monkeypatch)
        output_path = tmp_path / "nested" / "dir" / "usage-profile.json"
        catalog_path = self._write_minimal_catalog(tmp_path)

        pgd.main(["acme/widgets", "--output", str(output_path), "--pricing-catalog", catalog_path])

        assert output_path.exists()
        written = json.loads(output_path.read_text())
        assert written["owner"] == "acme"

    def test_missing_pricing_catalog_exits_cleanly(self, tmp_path, monkeypatch, capsys):
        # main() now always loads the pricing catalog (to validate any
        # 'vendor:<id>' alias), even when no alias file is in play at all --
        # a missing/invalid catalog must fail cleanly, not with a traceback.
        self._mock_a_single_run_with_one_job(monkeypatch)

        with pytest.raises(SystemExit) as excinfo:
            pgd.main(["acme/widgets", "--pricing-catalog", str(tmp_path / "does-not-exist.json")])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err

    def test_invalid_pricing_catalog_json_exits_cleanly(self, tmp_path, monkeypatch, capsys):
        self._mock_a_single_run_with_one_job(monkeypatch)
        catalog_path = tmp_path / "pricing-catalog.json"
        catalog_path.write_text("{ not valid json")

        with pytest.raises(SystemExit) as excinfo:
            pgd.main(["acme/widgets", "--pricing-catalog", str(catalog_path)])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err

    def test_vendor_attribution_alias_resolves_a_label_end_to_end(self, tmp_path, monkeypatch, capsys):
        now = datetime.now(timezone.utc)
        runs = [{"id": 1, "created_at": self._iso(now - timedelta(days=5))}]
        jobs = [
            {
                "status": "completed",
                "started_at": "2024-01-01T00:00:00Z",
                "completed_at": "2024-01-01T00:10:00Z",
                "runner_id": 1,
                "labels": ["blacksmith-2vcpu-ubuntu"],
            }
        ]
        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: jobs)
        monkeypatch.setattr(pgd, "estimate_max_runs", lambda owner, repo, window_days: (200, None))

        catalog_path = tmp_path / "pricing-catalog.json"
        catalog_path.write_text(json.dumps({
            "catalog_version": "0.1.0",
            "disclaimer": "test",
            "vendors": {
                "github-actions": {
                    "pricing_model": "per_minute_by_runner_class",
                    "plan_tier": "Team",
                    "source_url": "https://example.com",
                    "snapshot_date": "2026-08-02",
                    "base_monthly_cost": 0,
                    "rates": {"linux-x64-default": 0.006},
                },
                "blacksmith": {
                    "pricing_model": "per_minute_by_runner_class",
                    "plan_tier": "Team",
                    "source_url": "https://example.com",
                    "snapshot_date": "2026-08-02",
                    "base_monthly_cost": 0,
                    "rates": {"linux-x64-default": 0.003},
                },
            },
        }))
        aliases_path = tmp_path / "aliases.json"
        aliases_path.write_text(json.dumps({"blacksmith-2vcpu-ubuntu": "vendor:blacksmith"}))

        pgd.main([
            "acme/widgets",
            "--pricing-catalog", str(catalog_path),
            "--label-aliases", str(aliases_path),
        ])

        printed = json.loads(capsys.readouterr().out)
        # 10 sampled minutes over a 5-day-old earliest run, extrapolated to 30 days.
        assert printed["per_class_minutes_monthly"] == {"vendor:blacksmith": pytest.approx(60.0)}


# ---------------------------------------------------------------------------
# Repository visibility
# ---------------------------------------------------------------------------

class TestFetchRepoVisibility:
    def test_public_repo_reports_public(self, monkeypatch):
        monkeypatch.setattr(pgd, "call_github_api", lambda path, params=None: {"private": False})
        assert REAL_FETCH_REPO_VISIBILITY("facebook", "react") == "public"

    def test_private_repo_reports_private(self, monkeypatch):
        monkeypatch.setattr(pgd, "call_github_api", lambda path, params=None: {"private": True})
        assert REAL_FETCH_REPO_VISIBILITY("acme", "widgets") == "private"

    def test_it_asks_the_repo_endpoint(self, monkeypatch):
        captured = {}

        def fake_call(path, params=None):
            captured["path"] = path
            return {"private": True}

        monkeypatch.setattr(pgd, "call_github_api", fake_call)
        REAL_FETCH_REPO_VISIBILITY("acme", "widgets")

        assert captured["path"] == "/repos/acme/widgets"


class TestVisibilityInTheUsageProfile:
    def _sample(self, monkeypatch, visibility):
        run_at = datetime.now(timezone.utc) - timedelta(days=5)
        runs = [{"id": 1, "created_at": run_at.strftime("%Y-%m-%dT%H:%M:%SZ")}]
        jobs = [{
            "id": 10, "runner_id": 3, "labels": ["ubuntu-latest"],
            "started_at": "2026-08-01T00:00:00Z", "completed_at": "2026-08-01T00:10:00Z",
        }]
        monkeypatch.setattr(pgd, "fetch_repo_visibility", lambda owner, repo: visibility)
        monkeypatch.setattr(pgd, "list_workflow_runs", lambda owner, repo, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda owner, repo, run_id: jobs)
        # Explicit cap: auto-sizing would call estimate_max_runs, which makes
        # its own API request. These tests are about visibility, not the cap.
        return pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)

    def test_public_visibility_is_recorded(self, monkeypatch):
        profile = self._sample(monkeypatch, "public")
        assert profile.repo_visibility == "public"
        assert profile.to_dict()["repo_visibility"] == "public"

    def test_private_visibility_is_recorded(self, monkeypatch):
        assert self._sample(monkeypatch, "private").repo_visibility == "private"


# ---------------------------------------------------------------------------
# owner/repo argument parsing
# ---------------------------------------------------------------------------

class TestSplitOwnerAndRepo:
    def test_splits_a_well_formed_argument(self):
        assert pgd.split_owner_and_repo("facebook/react") == ("facebook", "react")

    def test_allows_dots_and_dashes(self):
        assert pgd.split_owner_and_repo("my-org/my.repo") == ("my-org", "my.repo")

    # The bare ValueError from str.split reached the user as a traceback, on
    # the very first argument they type.
    @pytest.mark.parametrize(
        "bad", ["octocat", "", "   ", "/react", "facebook/", "facebook/react/extra", "/"]
    )
    def test_malformed_arguments_raise_a_reportable_error(self, bad):
        with pytest.raises(pgd.InvalidRepoArgumentError):
            pgd.split_owner_and_repo(bad)

    def test_error_message_shows_the_expected_form_and_the_bad_value(self):
        with pytest.raises(pgd.InvalidRepoArgumentError) as excinfo:
            pgd.split_owner_and_repo("octocat")
        message = str(excinfo.value)
        assert "owner/repo" in message
        assert "octocat" in message

    def test_main_exits_cleanly_rather_than_raising(self, capsys, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "fake-token-for-tests")
        with pytest.raises(SystemExit) as excinfo:
            pgd.main(["octocat"])
        assert excinfo.value.code == 1
        err = capsys.readouterr().err
        assert err.startswith("ci-cost:")
        assert "Traceback" not in err


# ---------------------------------------------------------------------------
# Where the runner-label alias file lives
# ---------------------------------------------------------------------------

class TestRunnerLabelAliasPath:
    # It is deliberately cwd-relative (it describes the audited repo, not the
    # skill) but must not drop a bare `references/` directory into the top of
    # someone's project, where it looks like something they own.
    def test_default_path_is_a_dot_directory_beside_the_audited_repo(self):
        assert pgd.DEFAULT_RUNNER_LABEL_ALIASES_PATH == ".ci-cost/runner-label-aliases.json"

    def test_default_path_is_relative_not_inside_the_installed_skill(self):
        import os
        assert not os.path.isabs(pgd.DEFAULT_RUNNER_LABEL_ALIASES_PATH)
        assert "skills" not in pgd.DEFAULT_RUNNER_LABEL_ALIASES_PATH


# ---------------------------------------------------------------------------
# The basis behind every monthly figure
# ---------------------------------------------------------------------------

class TestExtrapolationBasis:
    def _profile(self, sampled_days=1.31, sampled=None):
        return pgd.UsageProfile(
            owner="facebook", repo="react", window_days=2,
            sampled_days=sampled_days, sampled_run_count=200, sampled_job_count=3952,
            max_runs_used=200, max_runs_auto=True,
            per_class_minutes_sampled={"linux-x64-default": 4712.9} if sampled is None else sampled,
        )

    def test_measured_minutes_sums_what_was_observed(self):
        assert self._profile().measured_minutes == pytest.approx(4712.9)

    def test_measured_minutes_sums_across_classes(self):
        p = self._profile(sampled={"linux-x64-default": 100.0, "macos": 25.5})
        assert p.measured_minutes == pytest.approx(125.5)

    # A 1.31-day sample carries a ~23x multiplier. Emitting it is the whole
    # point: it says how much of a monthly figure was observed.
    def test_extrapolation_factor_is_thirty_over_sampled_days(self):
        assert self._profile().extrapolation_factor == pytest.approx(30.0 / 1.31)

    def test_a_full_month_sample_has_a_factor_of_one(self):
        assert self._profile(sampled_days=30.0).extrapolation_factor == pytest.approx(1.0)

    def test_zero_sampled_days_yields_no_factor_rather_than_dividing(self):
        assert self._profile(sampled_days=0).extrapolation_factor is None

    def test_both_appear_in_the_serialized_profile(self):
        d = self._profile().to_dict()
        assert d["measured_minutes"] == pytest.approx(4712.9)
        assert d["extrapolation_factor"] == pytest.approx(22.9, abs=0.01)

    # The factor must be consistent with the monthly minutes it explains, or
    # the report's stated basis would not reproduce its own headline.
    def test_factor_reproduces_the_monthly_extrapolation(self, monkeypatch):
        run_at = datetime.now(timezone.utc) - timedelta(days=10)
        runs = [{"id": 1, "created_at": run_at.strftime("%Y-%m-%dT%H:%M:%SZ")}]
        jobs = [{
            "id": 1, "runner_id": 3, "labels": ["ubuntu-latest"], "status": "completed",
            "started_at": "2026-08-01T00:00:00Z", "completed_at": "2026-08-01T01:00:00Z",
        }]
        monkeypatch.setattr(pgd, "list_workflow_runs", lambda o, r, since=None, max_runs=200: runs)
        monkeypatch.setattr(pgd, "list_jobs_for_run", lambda o, r, run_id: jobs)

        profile = pgd.sample_ci_usage_from_github("acme", "widgets", window_days=30, max_runs=200)

        monthly = profile.per_class_minutes_monthly["linux-x64-default"]
        assert monthly == pytest.approx(profile.measured_minutes * profile.extrapolation_factor)
