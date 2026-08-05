import json

import pytest

import build_comparison as bc
import load_pricing_catalog as lpc


# ---------------------------------------------------------------------------
# Fixtures. The default workload mixes Linux and macOS on purpose: a
# Linux-only vendor is the case the whole partial-coverage design exists for.
# ---------------------------------------------------------------------------

def build_usage(per_class=None, **extra):
    profile = {
        "owner": "octocat",
        "repo": "hello-world",
        "per_class_minutes_monthly": {"linux-x64-default": 5000.0, "macos": 320.0}
        if per_class is None else per_class,
    }
    profile.update(extra)
    return profile


def per_minute_vendor(rates, equivalents=None, plan_tier="Team", snapshot="2026-08-03"):
    entry = {
        "pricing_model": "per_minute_by_runner_class",
        "plan_tier": plan_tier,
        "source_url": "https://example.com/pricing",
        "snapshot_date": snapshot,
        "rates": rates,
    }
    if equivalents is not None:
        entry["runner_class_equivalents"] = equivalents
    return entry


def credit_based_vendor(credits_per_minute, usd_per_credit, equivalents=None):
    entry = {
        "pricing_model": "credit_based",
        "plan_tier": "Performance",
        "source_url": "https://example.com/pricing",
        "snapshot_date": "2026-08-03",
        "credits_per_minute": credits_per_minute,
        "usd_per_credit": usd_per_credit,
    }
    if equivalents is not None:
        entry["runner_class_equivalents"] = equivalents
    return entry


def build_catalog(vendors=None):
    if vendors is None:
        vendors = {
            "github-actions": per_minute_vendor({"linux-x64-default": 0.006, "macos": 0.062}),
            "gitlab-ci": per_minute_vendor({"linux-x64-default": 0.010, "macos": 0.060}),
            "starsling": per_minute_vendor(
                {"linux-x64-default": 0.004},
                {"linux-x64-default": "2 vCPU", "macos": None},
            ),
        }
    return {
        "catalog_version": "0.1.0",
        "disclaimer": "Rates are a snapshot, not live.",
        "vendors": vendors,
    }


def find(comparison, vendor):
    return next(v for v in comparison["vendors"] if v["vendor"] == vendor)


# ---------------------------------------------------------------------------
# Core arithmetic
# ---------------------------------------------------------------------------

class TestTotals:
    def test_current_vendor_cost_is_measured_usage_times_its_own_rates(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert c["current_vendor_monthly_cost"] == pytest.approx(5000 * 0.006 + 320 * 0.062)

    # The current vendor goes through the same replay path as everyone else,
    # so its number cannot drift from the ones it is compared against.
    def test_current_vendor_appears_in_the_vendor_list(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        gha = find(c, "github-actions")
        assert gha["is_current_vendor"] is True
        assert gha["total_monthly_cost"] == c["current_vendor_monthly_cost"]

    def test_only_the_current_vendor_is_flagged_as_current(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert [v["vendor"] for v in c["vendors"] if v["is_current_vendor"]] == ["github-actions"]

    def test_every_catalog_vendor_is_priced(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert {v["vendor"] for v in c["vendors"]} == {"github-actions", "gitlab-ci", "starsling"}

    def test_carries_catalog_provenance(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert c["catalog_version"] == "0.1.0"
        assert "snapshot" in c["catalog_disclaimer"]
        assert find(c, "gitlab-ci")["snapshot_date"] == "2026-08-03"
        assert find(c, "gitlab-ci")["plan_tier"] == "Team"


# ---------------------------------------------------------------------------
# Partial coverage — the reason this is not a plain ranking
# ---------------------------------------------------------------------------

class TestPartialCoverage:
    def test_linux_only_vendor_is_not_like_for_like(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert find(c, "starsling")["is_like_for_like"] is False
        assert find(c, "gitlab-ci")["is_like_for_like"] is True

    def test_excluded_class_is_reported_with_its_minutes(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        excluded = find(c, "starsling")["excluded_line_items"]
        assert excluded == [{"runner_class": "macos", "monthly_minutes": 320.0}]
        assert find(c, "starsling")["excluded_monthly_minutes"] == pytest.approx(320.0)

    # "excludes 320 macOS minutes" is only legible as a dollar figure.
    def test_excluded_minutes_are_priced_on_the_current_vendor(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert find(c, "starsling")["excluded_cost_on_current_vendor"] == pytest.approx(320 * 0.062)

    def test_full_coverage_vendors_carry_no_exclusion_fields(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert find(c, "gitlab-ci")["excluded_line_items"] == []
        assert "excluded_cost_on_current_vendor" not in find(c, "gitlab-ci")

    # This is the trap the design exists to prevent: the partial vendor is
    # cheapest by total and must be distinguishable from a real alternative.
    def test_partial_vendor_sorts_cheapest_but_is_flagged(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert c["vendors"][0]["vendor"] == "starsling"
        assert c["vendors"][0]["is_like_for_like"] is False

    def test_ordering_note_warns_against_ranking_on_total_alone(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert "is_like_for_like" in c["ordering_note"]
        assert "not a ranking" in c["ordering_note"]

    # A vendor missing a class the repo never runs is fully comparable.
    def test_unused_missing_class_does_not_make_a_vendor_partial(self):
        c = bc.build_comparison(build_usage({"linux-x64-default": 5000.0}), build_catalog())

        assert find(c, "starsling")["is_like_for_like"] is True
        assert find(c, "starsling")["excluded_line_items"] == []

    def test_excluded_cost_is_none_when_current_vendor_also_lacks_the_rate(self):
        catalog = build_catalog({
            "github-actions": per_minute_vendor(
                {"linux-x64-default": 0.006},
                {"linux-x64-default": "std", "macos": None},
            ),
            "starsling": per_minute_vendor(
                {"linux-x64-default": 0.004},
                {"linux-x64-default": "2 vCPU", "macos": None},
            ),
        })

        c = bc.build_comparison(build_usage(), catalog)

        assert find(c, "starsling")["excluded_cost_on_current_vendor"] is None

    # A class whose measured minutes round to zero still has a rate on the
    # current vendor. Deriving the rate as cost/minutes lost it and reported
    # None, which reads as "no rate for those classes" — a different claim.
    def test_zero_minute_exclusion_is_priced_at_zero_not_none(self):
        c = bc.build_comparison(
            build_usage({"linux-x64-default": 5000.0, "macos": 0.0}), build_catalog()
        )

        assert find(c, "starsling")["excluded_cost_on_current_vendor"] == 0.0

    # The current vendor's own rates are credits here. The excluded minutes
    # must be priced in dollars, not credits, or the gap is overstated by
    # orders of magnitude.
    def test_excluded_cost_is_dollars_when_current_vendor_prices_in_credits(self):
        catalog = build_catalog({
            "github-actions": credit_based_vendor(
                {"linux-x64-default": 5.0, "macos": 50.0}, 0.0006
            ),
            "starsling": per_minute_vendor(
                {"linux-x64-default": 0.004},
                {"linux-x64-default": "2 vCPU", "macos": None},
            ),
        })

        c = bc.build_comparison(build_usage(), catalog)

        assert find(c, "starsling")["excluded_cost_on_current_vendor"] == pytest.approx(
            320 * 50.0 * 0.0006
        )


# ---------------------------------------------------------------------------
# Vendor-attributed usage — a label a human confirmed already runs on a
# known vendor, not on whichever vendor is being priced.
# ---------------------------------------------------------------------------

class TestVendorAttributedUsage:
    def test_vendor_attributed_class_excluded_from_every_vendors_total(self):
        usage = build_usage({"linux-x64-default": 5000.0, "vendor:blacksmith": 800.0})
        c = bc.build_comparison(usage, build_catalog())

        # Nobody is priced for the attributed minutes -- not even a vendor
        # whose rate table happens not to mention "vendor:blacksmith" at all.
        for vendor_record in c["vendors"]:
            assert "vendor:blacksmith" not in [i["runner_class"] for i in vendor_record["line_items"]]
            assert "vendor:blacksmith" not in [i["runner_class"] for i in vendor_record["excluded_line_items"]]

    def test_vendor_attributed_usage_reported_at_top_level(self):
        usage = build_usage({"linux-x64-default": 5000.0, "vendor:blacksmith": 800.0})
        c = bc.build_comparison(usage, build_catalog())

        assert c["vendor_attributed_usage"] == [
            {"runner_class": "vendor:blacksmith", "monthly_minutes": 800.0, "attributed_vendor": "blacksmith"}
        ]

    def test_no_vendor_attributed_usage_is_an_empty_list(self):
        c = bc.build_comparison(build_usage(), build_catalog())
        assert c["vendor_attributed_usage"] == []

    def test_vendor_attributed_class_does_not_cause_unmapped_runner_class_error(self):
        # Without stripping it before replay, every catalog vendor would see
        # an unmapped class and end up in could_not_price -- including the
        # current vendor, which would abort the whole comparison.
        usage = build_usage({"linux-x64-default": 5000.0, "vendor:blacksmith": 800.0})
        c = bc.build_comparison(usage, build_catalog())

        assert c["could_not_price"] == []
        assert {v["vendor"] for v in c["vendors"]} == {"github-actions", "gitlab-ci", "starsling"}

    def test_current_vendor_total_excludes_attributed_minutes(self):
        usage = build_usage({"linux-x64-default": 5000.0, "vendor:blacksmith": 800.0})
        c = bc.build_comparison(usage, build_catalog())

        assert c["current_vendor_monthly_cost"] == pytest.approx(5000 * 0.006)

    def test_vendor_attributed_class_does_not_make_a_vendor_not_like_for_like(self):
        # The attributed minutes are excluded from everyone equally, so a
        # vendor that can otherwise run the whole rest of the workload should
        # still read as like-for-like -- is_like_for_like means "this vendor
        # specifically can't run it," a different claim from "this usage is
        # already attributed elsewhere."
        usage = build_usage({"linux-x64-default": 5000.0, "vendor:blacksmith": 800.0})
        c = bc.build_comparison(usage, build_catalog())

        assert find(c, "gitlab-ci")["is_like_for_like"] is True


# ---------------------------------------------------------------------------
# Vendors that cannot be priced at all
# ---------------------------------------------------------------------------

class TestCouldNotPrice:
    def test_unmapped_class_records_the_vendor_instead_of_failing(self):
        catalog = build_catalog({
            "github-actions": per_minute_vendor({"linux-x64-default": 0.006, "macos": 0.062}),
            "depot": per_minute_vendor({"linux-x64-default": 0.004}),
        })

        c = bc.build_comparison(build_usage(), catalog)

        assert [f["vendor"] for f in c["could_not_price"]] == ["depot"]
        assert c["could_not_price"][0]["missing_runner_classes"] == ["macos"]
        assert c["could_not_price"][0]["reason"] == "unmapped_runner_class"

    def test_other_vendors_are_still_priced(self):
        catalog = build_catalog({
            "github-actions": per_minute_vendor({"linux-x64-default": 0.006, "macos": 0.062}),
            "depot": per_minute_vendor({"linux-x64-default": 0.004}),
            "gitlab-ci": per_minute_vendor({"linux-x64-default": 0.010, "macos": 0.060}),
        })

        c = bc.build_comparison(build_usage(), catalog)

        assert {v["vendor"] for v in c["vendors"]} == {"github-actions", "gitlab-ci"}

    def test_unpriceable_vendor_is_not_silently_dropped(self):
        catalog = build_catalog({
            "github-actions": per_minute_vendor({"linux-x64-default": 0.006, "macos": 0.062}),
            "depot": per_minute_vendor({"linux-x64-default": 0.004}),
        })

        c = bc.build_comparison(build_usage(), catalog)

        assert c["could_not_price"]
        assert "depot" in c["could_not_price"][0]["detail"]

    # Without the current vendor there is no baseline, so there is no report.
    def test_unpriceable_current_vendor_raises(self):
        catalog = build_catalog({
            "github-actions": per_minute_vendor({"linux-x64-default": 0.006}),
            "gitlab-ci": per_minute_vendor({"linux-x64-default": 0.010, "macos": 0.060}),
        })

        with pytest.raises(bc.ComparisonError, match="current vendor"):
            bc.build_comparison(build_usage(), catalog)

    def test_current_vendor_absent_from_catalog_raises(self):
        with pytest.raises(bc.ComparisonError, match="not in the pricing catalog"):
            bc.build_comparison(build_usage(), build_catalog(), current_vendor="nope")

    def test_unsupported_pricing_model_is_recorded_not_raised(self):
        seat_based = per_minute_vendor({"linux-x64-default": 0.004, "macos": 0.05})
        seat_based["pricing_model"] = "per_active_user_flat_plus_usage"
        catalog = build_catalog({
            "github-actions": per_minute_vendor({"linux-x64-default": 0.006, "macos": 0.062}),
            "buildkite": seat_based,
        })

        c = bc.build_comparison(build_usage(), catalog)

        assert [f["vendor"] for f in c["could_not_price"]] == ["buildkite"]
        assert c["could_not_price"][0]["reason"] == "unsupported_pricing_model"
        assert c["could_not_price"][0]["missing_runner_classes"] == []
        assert [v["vendor"] for v in c["vendors"]] == ["github-actions"]


# ---------------------------------------------------------------------------
# Malformed input reaches a typed error, never a traceback
# ---------------------------------------------------------------------------

class TestUsageProfileValidation:
    @pytest.mark.parametrize("profile", [
        [1, 2],
        {"owner": "octocat"},
        {"owner": "o", "repo": "r", "per_class_minutes_monthly": []},
        {"owner": "o", "repo": "r", "per_class_minutes_monthly": {"linux-x64-default": "500"}},
        {"owner": "o", "repo": "r", "per_class_minutes_monthly": {"linux-x64-default": -1.0}},
        {"owner": "o", "repo": "r", "per_class_minutes_monthly": {"linux-x64-default": float("nan")}},
    ])
    def test_malformed_profile_raises_comparison_error(self, profile):
        with pytest.raises(bc.ComparisonError):
            bc.build_comparison(profile, build_catalog())


# ---------------------------------------------------------------------------
# Determinism and input safety
# ---------------------------------------------------------------------------

class TestDeterminismAndInputSafety:
    def test_equal_totals_are_ordered_by_vendor_name(self):
        rates = {"linux-x64-default": 0.006, "macos": 0.062}
        catalog = build_catalog({
            "github-actions": per_minute_vendor(dict(rates)),
            "zebra-ci": per_minute_vendor(dict(rates)),
            "alpha-ci": per_minute_vendor(dict(rates)),
        })

        c = bc.build_comparison(build_usage(), catalog)

        assert [v["vendor"] for v in c["vendors"]] == ["alpha-ci", "github-actions", "zebra-ci"]

    def test_caller_inputs_are_not_mutated_or_aliased(self):
        usage = build_usage()
        catalog = build_catalog()
        usage_before = json.loads(json.dumps(usage))
        catalog_before = json.loads(json.dumps(catalog))

        c = bc.build_comparison(usage, catalog)
        c["usage"]["per_class_minutes_monthly"]["macos"] = 999.0

        assert usage == usage_before
        assert catalog == catalog_before


# ---------------------------------------------------------------------------
# Usage provenance the report has to surface
# ---------------------------------------------------------------------------

class TestUsageProvenance:
    def test_low_confidence_is_carried_through(self):
        c = bc.build_comparison(build_usage(low_confidence=True), build_catalog())

        assert c["usage"]["low_confidence"] is True

    def test_low_confidence_defaults_to_false(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert c["usage"]["low_confidence"] is False

    def test_measured_usage_is_echoed(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert c["usage"]["per_class_minutes_monthly"]["macos"] == 320.0

    def test_repo_is_recorded(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert c["repo"] == "octocat/hello-world"


# ---------------------------------------------------------------------------
# Facts only — no ranking policy, no prose
# ---------------------------------------------------------------------------

class TestEmitsFactsNotJudgements:
    def test_no_recommendation_field_is_emitted(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        for key in ("recommendation", "cheapest", "best_vendor", "should_migrate", "savings"):
            assert key not in c

    def test_output_is_json_serializable(self):
        c = bc.build_comparison(build_usage(), build_catalog())

        assert json.loads(json.dumps(c))["repo"] == "octocat/hello-world"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

class TestMain:
    def _write(self, tmp_path):
        usage = tmp_path / "usage.json"
        usage.write_text(json.dumps(build_usage()))
        catalog = tmp_path / "catalog.json"
        catalog.write_text(json.dumps(build_catalog()))
        return str(usage), str(catalog)

    def test_writes_output_file_and_prints(self, tmp_path, capsys):
        usage, catalog = self._write(tmp_path)
        out = tmp_path / "nested" / "comparison.json"

        bc.main([usage, "--pricing-catalog", catalog, "--output", str(out)])

        written = json.loads(out.read_text())
        assert written["repo"] == "octocat/hello-world"
        assert "octocat/hello-world" in capsys.readouterr().out

    def test_missing_usage_profile_exits_nonzero(self, tmp_path, capsys):
        _, catalog = self._write(tmp_path)

        with pytest.raises(SystemExit) as excinfo:
            bc.main([str(tmp_path / "nope.json"), "--pricing-catalog", catalog])

        assert excinfo.value.code == 1
        assert "ci-cost:" in capsys.readouterr().err

    def test_invalid_catalog_exits_nonzero(self, tmp_path):
        usage, _ = self._write(tmp_path)
        bad = tmp_path / "bad.json"
        bad.write_text("{ not json")

        with pytest.raises(SystemExit) as excinfo:
            bc.main([usage, "--pricing-catalog", str(bad)])

        assert excinfo.value.code == 1

    def test_malformed_usage_profile_exits_nonzero(self, tmp_path):
        _, catalog = self._write(tmp_path)
        bad = tmp_path / "bad-usage.json"
        bad.write_text(json.dumps({"owner": "x"}))

        with pytest.raises(SystemExit) as excinfo:
            bc.main([str(bad), "--pricing-catalog", catalog])

        assert excinfo.value.code == 1

    # A malformed profile used to escape as a TypeError from the replay layer.
    def test_malformed_usage_profile_reports_what_is_wrong(self, tmp_path, capsys):
        _, catalog = self._write(tmp_path)
        bad = tmp_path / "bad-usage.json"
        bad.write_text(json.dumps({"owner": "o", "repo": "r", "per_class_minutes_monthly": []}))

        with pytest.raises(SystemExit):
            bc.main([str(bad), "--pricing-catalog", catalog])

        err = capsys.readouterr().err
        assert "ci-cost:" in err
        assert "per_class_minutes_monthly" in err
        assert "Traceback" not in err
