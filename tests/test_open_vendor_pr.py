import copy
import json

import pytest

import load_pricing_catalog as lpc
import open_vendor_pr as ovp


def build_catalog():
    return {
        "catalog_version": "0.1.0",
        "disclaimer": "Rates are a snapshot, not live.",
        "vendors": {
            "github-actions": {
                "pricing_model": "per_minute_by_runner_class",
                "plan_tier": "Team",
                "source_url": "https://example.com/gha",
                "snapshot_date": "2026-08-02",
                "base_monthly_cost": 0,
                "rates": {"linux-x64-default": 0.006},
            }
        },
    }


def build_draft(vendor="gitlab-ci"):
    return {
        "vendor": vendor,
        "drafted_at": "2026-08-03",
        "baseline_vendor": "github-actions",
        "proposed_entry": {
            "pricing_model": "per_minute_by_runner_class",
            "plan_tier": "Premium",
            "source_url": "https://example.com/pricing",
            "snapshot_date": "2026-08-03",
            "base_monthly_cost": 0,
            "rates": {"linux-x64-default": 0.01, "macos": 0.06},
            "runner_class_equivalents": {
                "linux-x64-default": "Linux small",
                "macos": "macOS M1 medium",
                "windows-arm64": None,
            },
        },
        "evidence": {
            "linux-x64-default": {"source_quote": "Linux small | cost factor 1", "reasoning": "default tier", "confidence": "high"},
            "macos": {"source_quote": "macOS M1 | medium | 6", "reasoning": "cheapest mac tier", "confidence": "medium"},
            "windows-arm64": {"source_quote": "table lists no Windows Arm64", "reasoning": "absent from a complete table", "confidence": "high"},
            "base_monthly_cost": {"source_quote": "Pay only for what you use", "reasoning": "no platform fee on this tier", "confidence": "high"},
        },
        "needs_verification": [{"runner_class": "macos", "issue": "Beta status, rate may change."}],
    }


class TestMergeDraftIntoCatalog:
    def test_adds_the_vendor(self):
        merged = ovp.merge_draft_into_catalog(build_catalog(), build_draft())

        assert merged["vendors"]["gitlab-ci"]["rates"]["linux-x64-default"] == 0.01

    def test_leaves_existing_vendors_untouched(self):
        merged = ovp.merge_draft_into_catalog(build_catalog(), build_draft())

        assert merged["vendors"]["github-actions"] == build_catalog()["vendors"]["github-actions"]

    def test_preserves_catalog_level_fields(self):
        merged = ovp.merge_draft_into_catalog(build_catalog(), build_draft())

        assert merged["catalog_version"] == "0.1.0"
        assert merged["disclaimer"] == build_catalog()["disclaimer"]

    # catalog_version means something to the maintainer; bumping it silently
    # would misrepresent what changed.
    def test_does_not_bump_catalog_version(self):
        merged = ovp.merge_draft_into_catalog(build_catalog(), build_draft())

        assert merged["catalog_version"] == build_catalog()["catalog_version"]

    def test_does_not_mutate_the_input_catalog(self):
        catalog = build_catalog()
        before = copy.deepcopy(catalog)

        ovp.merge_draft_into_catalog(catalog, build_draft())

        assert catalog == before

    def test_refuses_to_overwrite_an_existing_vendor(self):
        with pytest.raises(ovp.VendorPrError, match="already in the catalog"):
            ovp.merge_draft_into_catalog(build_catalog(), build_draft(vendor="github-actions"))

    def test_replace_allows_resnapshotting(self):
        merged = ovp.merge_draft_into_catalog(build_catalog(), build_draft(vendor="github-actions"), replace=True)

        assert merged["vendors"]["github-actions"]["rates"]["linux-x64-default"] == 0.01

    def test_catalog_without_vendors_raises(self):
        with pytest.raises(ovp.VendorPrError, match="'vendors'"):
            ovp.merge_draft_into_catalog({"catalog_version": "0.1.0"}, build_draft())

    # A draft can be individually valid and still produce a catalog that
    # isn't, so the merged result has to pass the real catalog validator.
    def test_merged_catalog_passes_real_validation(self):
        merged = ovp.merge_draft_into_catalog(build_catalog(), build_draft())

        lpc.validate_pricing_catalog(merged, "test.json")

    def test_merged_catalog_is_loadable_after_a_round_trip(self, tmp_path):
        merged = ovp.merge_draft_into_catalog(build_catalog(), build_draft())
        path = tmp_path / "catalog.json"
        ovp.write_catalog(merged, str(path))

        reloaded = lpc.load_pricing_catalog(str(path))

        assert reloaded["vendors"]["gitlab-ci"]["rates"]["macos"] == 0.06


class TestPrBody:
    def test_includes_every_priced_class_with_its_quote(self):
        body = ovp.summarize_draft_for_pr(build_draft())

        assert "`linux-x64-default`" in body
        assert "Linux small | cost factor 1".replace("|", "\\|") in body
        assert "`macos`" in body

    # The reviewer is approving evidence, not a number, so lowest confidence
    # has to be the first thing they read.
    def test_lists_least_confident_rates_first(self):
        body = ovp.summarize_draft_for_pr(build_draft())
        rows = [l for l in body.splitlines() if l.startswith("| `")]

        assert rows[0].startswith("| `macos`")

    def test_separates_unavailable_classes_from_priced_ones(self):
        body = ovp.summarize_draft_for_pr(build_draft())

        assert "Recorded as unavailable" in body
        assert "`windows-arm64`" in body
        assert "cheaper than it is" in body

    def test_includes_needs_verification_items(self):
        body = ovp.summarize_draft_for_pr(build_draft())

        assert "Beta status, rate may change." in body

    def test_names_the_non_high_confidence_classes_in_the_checklist(self):
        body = ovp.summarize_draft_for_pr(build_draft())

        assert "Re-checked the non-high-confidence classes: `macos`" in body

    def test_states_the_rates_are_unverified(self):
        body = ovp.summarize_draft_for_pr(build_draft())

        assert "not a verified fact" in body

    def test_pipe_characters_in_quotes_do_not_break_the_table(self):
        draft = build_draft()
        draft["evidence"]["linux-x64-default"]["source_quote"] = "a | b | c"

        body = ovp.summarize_draft_for_pr(draft)

        assert "a \\| b \\| c" in body

    def test_credit_based_draft_shows_usd_per_credit(self):
        draft = build_draft()
        draft["proposed_entry"] = {
            "pricing_model": "credit_based",
            "plan_tier": "Performance",
            "source_url": "https://example.com/pricing",
            "snapshot_date": "2026-08-03",
            "base_monthly_cost": 0,
            "credits_per_minute": {"linux-x64-default": 10},
            "usd_per_credit": 0.0006,
            "runner_class_equivalents": {"linux-x64-default": "docker/medium"},
        }
        draft["evidence"] = {
            "linux-x64-default": {"source_quote": "10 credits/min", "reasoning": "medium tier", "confidence": "high"},
            "base_monthly_cost": {"source_quote": "No platform fee", "reasoning": "usage-only billing", "confidence": "high"},
        }
        draft["needs_verification"] = []

        body = ovp.summarize_draft_for_pr(draft)

        assert "usd_per_credit" in body
        assert "0.0006" in body
        assert "credits_per_minute" in body


class TestGitHelpers:
    def test_run_git_dry_run_makes_no_calls(self, capsys):
        assert ovp.run_git(["status"], dry_run=True) == ""
        assert "[dry-run] git status" in capsys.readouterr().out

    def test_open_pull_request_dry_run_makes_no_calls(self, capsys):
        result = ovp.open_pull_request("acme", "t", "b", "master", dry_run=True)

        assert "dry run" in result
        assert "[dry-run] gh pr create" in capsys.readouterr().out


class TestMain:
    def test_dry_run_prints_the_body_and_writes_nothing(self, tmp_path, capsys):
        catalog_path = tmp_path / "catalog.json"
        catalog_path.write_text(json.dumps(build_catalog()))
        draft_path = tmp_path / "gitlab-ci.json"
        draft_path.write_text(json.dumps(build_draft()))
        before = catalog_path.read_text()

        ovp.main([str(draft_path), "--catalog", str(catalog_path), "--dry-run"])

        out = capsys.readouterr().out
        assert "Proposed rates" in out
        assert "Would create branch 'catalog/add-gitlab-ci'" in out
        assert catalog_path.read_text() == before

    def test_invalid_draft_exits_nonzero_without_touching_the_catalog(self, tmp_path, capsys):
        catalog_path = tmp_path / "catalog.json"
        catalog_path.write_text(json.dumps(build_catalog()))
        draft = build_draft()
        del draft["evidence"]["macos"]["source_quote"]
        draft_path = tmp_path / "bad.json"
        draft_path.write_text(json.dumps(draft))
        before = catalog_path.read_text()

        with pytest.raises(SystemExit) as excinfo:
            ovp.main([str(draft_path), "--catalog", str(catalog_path), "--dry-run"])

        assert excinfo.value.code == 1
        assert catalog_path.read_text() == before

    def test_duplicate_vendor_exits_nonzero(self, tmp_path):
        catalog_path = tmp_path / "catalog.json"
        catalog_path.write_text(json.dumps(build_catalog()))
        draft_path = tmp_path / "d.json"
        draft_path.write_text(json.dumps(build_draft(vendor="github-actions")))

        with pytest.raises(SystemExit) as excinfo:
            ovp.main([str(draft_path), "--catalog", str(catalog_path), "--dry-run"])

        assert excinfo.value.code == 1


# ---------------------------------------------------------------------------
# Uncertainty survives the merge into the catalog
# ---------------------------------------------------------------------------

class TestNeedsVerificationSurvivesMerge:
    # This is the bug the field exists to fix: the validator enforced that
    # every medium/low-confidence claim was named, and then the merge threw
    # the whole list away, so no audit could ever see it.
    def test_needs_verification_is_carried_into_the_catalog_entry(self):
        draft = build_draft()
        draft["needs_verification"] = [
            {"runner_class": "macos", "issue": "Beta tier; rate may change on GA."}
        ]

        merged = ovp.merge_draft_into_catalog(build_catalog(), draft)

        entry = merged["vendors"][draft["vendor"]]
        assert entry["needs_verification"] == draft["needs_verification"]

    def test_an_empty_list_adds_no_field(self):
        draft = build_draft()
        draft["needs_verification"] = []

        merged = ovp.merge_draft_into_catalog(build_catalog(), draft)

        assert "needs_verification" not in merged["vendors"][draft["vendor"]]

    def test_the_merged_entry_still_passes_real_catalog_validation(self):
        draft = build_draft()
        draft["needs_verification"] = [
            {"runner_class": None, "issue": "Vendor-wide concern."}
        ]

        merged = ovp.merge_draft_into_catalog(build_catalog(), draft)

        lpc.validate_pricing_catalog(merged, "merged.json")

    def test_merging_does_not_mutate_the_draft_entry(self):
        draft = build_draft()
        draft["needs_verification"] = [{"runner_class": "macos", "issue": "Beta."}]

        ovp.merge_draft_into_catalog(build_catalog(), draft)

        assert "needs_verification" not in draft["proposed_entry"]
