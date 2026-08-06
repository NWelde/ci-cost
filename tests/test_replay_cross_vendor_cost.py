import os

import pytest

import load_pricing_catalog as lpc
import replay_cross_vendor_cost as replay

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_CATALOG_PATH = os.path.join(REPO_ROOT, "skills", "ci-cost", "references", "pricing-catalog.json")


# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------

def build_usage_profile(per_class_minutes_monthly=None):
    return {
        "owner": "octocat",
        "repo": "hello-world",
        "per_class_minutes_monthly": (
            {"linux-x64-default": 1000.0} if per_class_minutes_monthly is None else per_class_minutes_monthly
        ),
    }


def build_per_minute_vendor(rates=None, runner_class_equivalents=None, base_monthly_cost=0, base_cost_note=None):
    vendor = {
        "pricing_model": "per_minute_by_runner_class",
        "plan_tier": "Team",
        "source_url": "https://example.com/pricing",
        "snapshot_date": "2026-08-03",
        "base_monthly_cost": base_monthly_cost,
        "rates": {"linux-x64-default": 0.006} if rates is None else rates,
    }
    if base_cost_note is not None:
        vendor["base_cost_note"] = base_cost_note
    if runner_class_equivalents is not None:
        vendor["runner_class_equivalents"] = runner_class_equivalents
    return vendor


def build_credit_vendor(
    credits_per_minute=None, usd_per_credit=0.0006, runner_class_equivalents=None, base_monthly_cost=0
):
    vendor = {
        "pricing_model": "credit_based",
        "plan_tier": "Performance",
        "source_url": "https://example.com/pricing",
        "snapshot_date": "2026-08-03",
        "base_monthly_cost": base_monthly_cost,
        "credits_per_minute": {"linux-x64-default": 10} if credits_per_minute is None else credits_per_minute,
        "usd_per_credit": usd_per_credit,
    }
    if runner_class_equivalents is not None:
        vendor["runner_class_equivalents"] = runner_class_equivalents
    return vendor


def build_catalog(vendors):
    return {"catalog_version": "0.1.0", "disclaimer": "test disclaimer", "vendors": vendors}


# ---------------------------------------------------------------------------
# per_minute_by_runner_class
# ---------------------------------------------------------------------------

class TestPerMinuteReplay:
    def test_single_class_cost(self):
        catalog = build_catalog({"acme": build_per_minute_vendor()})
        result = replay.replay_usage_for_vendor(build_usage_profile(), catalog, "acme")

        assert result.total_monthly_cost == pytest.approx(6.0)
        assert result.is_like_for_like

    def test_multiple_classes_sum(self):
        catalog = build_catalog({
            "acme": build_per_minute_vendor(rates={"linux-x64-default": 0.006, "macos": 0.062}),
        })
        usage = build_usage_profile({"linux-x64-default": 1000.0, "macos": 100.0})

        result = replay.replay_usage_for_vendor(usage, catalog, "acme")

        assert result.total_monthly_cost == pytest.approx(6.0 + 6.2)

    def test_line_items_are_sorted_by_runner_class(self):
        catalog = build_catalog({
            "acme": build_per_minute_vendor(rates={"macos": 0.062, "linux-x64-default": 0.006}),
        })
        usage = build_usage_profile({"macos": 100.0, "linux-x64-default": 1000.0})

        result = replay.replay_usage_for_vendor(usage, catalog, "acme")

        assert [item["runner_class"] for item in result.line_items] == ["linux-x64-default", "macos"]

    def test_zero_minutes_costs_nothing(self):
        catalog = build_catalog({"acme": build_per_minute_vendor()})
        usage = build_usage_profile({"linux-x64-default": 0.0})

        result = replay.replay_usage_for_vendor(usage, catalog, "acme")

        assert result.total_monthly_cost == 0.0
        assert result.is_like_for_like

    def test_result_carries_catalog_provenance(self):
        catalog = build_catalog({"acme": build_per_minute_vendor()})
        result = replay.replay_usage_for_vendor(build_usage_profile(), catalog, "acme")

        assert result.plan_tier == "Team"
        assert result.snapshot_date == "2026-08-03"
        assert result.pricing_model == "per_minute_by_runner_class"


# ---------------------------------------------------------------------------
# credit_based
# ---------------------------------------------------------------------------

class TestCreditBasedReplay:
    def test_credits_convert_to_dollars(self):
        catalog = build_catalog({"circleci": build_credit_vendor()})
        # 1000 min x 10 credits/min x $0.0006/credit
        result = replay.replay_usage_for_vendor(build_usage_profile(), catalog, "circleci")

        assert result.total_monthly_cost == pytest.approx(6.0)

    # The credit subtotal is what the vendor's own invoice shows, so it has
    # to survive into the result rather than being collapsed into dollars.
    def test_credit_subtotal_is_retained(self):
        catalog = build_catalog({"circleci": build_credit_vendor()})
        result = replay.replay_usage_for_vendor(build_usage_profile(), catalog, "circleci")

        item = result.line_items[0]
        assert item["monthly_credits"] == pytest.approx(10000.0)
        assert item["credits_per_minute"] == 10

    def test_effective_per_minute_rate_is_derived(self):
        catalog = build_catalog({"circleci": build_credit_vendor()})
        result = replay.replay_usage_for_vendor(build_usage_profile(), catalog, "circleci")

        assert result.line_items[0]["rate_per_minute"] == pytest.approx(0.006)

    # Credits are not dollars. A credit table read as a dollar table would
    # price this workload at $10,000/mo instead of $6.
    def test_credits_are_not_mistaken_for_dollars(self):
        catalog = build_catalog({"circleci": build_credit_vendor()})
        result = replay.replay_usage_for_vendor(build_usage_profile(), catalog, "circleci")

        assert result.total_monthly_cost < 10.0


# ---------------------------------------------------------------------------
# Unavailable vs unmapped — the distinction the design rests on
# ---------------------------------------------------------------------------

class TestUnavailableVersusUnmapped:
    def test_verified_unavailable_class_is_excluded_not_charged(self):
        catalog = build_catalog({
            "acme": build_per_minute_vendor(
                rates={"linux-x64-default": 0.006},
                runner_class_equivalents={"linux-x64-default": "docker/medium", "macos": None},
            ),
        })
        usage = build_usage_profile({"linux-x64-default": 1000.0, "macos": 320.0})

        result = replay.replay_usage_for_vendor(usage, catalog, "acme")

        assert result.total_monthly_cost == pytest.approx(6.0)
        assert result.excluded_monthly_minutes == pytest.approx(320.0)
        assert [item["runner_class"] for item in result.excluded_line_items] == ["macos"]

    # A partial total must be flagged as partial. Otherwise a vendor that
    # can't run the macOS half of the workload looks like the cheap option.
    def test_partial_coverage_is_not_like_for_like(self):
        catalog = build_catalog({
            "acme": build_per_minute_vendor(
                rates={"linux-x64-default": 0.006},
                runner_class_equivalents={"linux-x64-default": "docker/medium", "macos": None},
            ),
        })
        usage = build_usage_profile({"linux-x64-default": 1000.0, "macos": 320.0})

        result = replay.replay_usage_for_vendor(usage, catalog, "acme")

        assert not result.is_like_for_like

    def test_unmapped_class_raises_rather_than_being_excluded(self):
        catalog = build_catalog({
            "acme": build_per_minute_vendor(
                rates={"linux-x64-default": 0.006},
                runner_class_equivalents={"linux-x64-default": "docker/medium"},
            ),
        })
        usage = build_usage_profile({"linux-x64-default": 1000.0, "macos": 320.0})

        with pytest.raises(replay.UnmappedRunnerClassError) as excinfo:
            replay.replay_usage_for_vendor(usage, catalog, "acme")

        assert "macos" in str(excinfo.value)
        assert excinfo.value.missing_classes == {"macos"}

    # A vendor with no equivalence map at all (github-actions, the baseline)
    # still must not silently swallow a class it has no rate for.
    def test_unmapped_class_raises_when_vendor_has_no_equivalence_map(self):
        catalog = build_catalog({"acme": build_per_minute_vendor()})
        usage = build_usage_profile({"linux-x64-default": 1000.0, "linux-x64-64-core": 50.0})

        with pytest.raises(replay.UnmappedRunnerClassError, match="linux-x64-64-core"):
            replay.replay_usage_for_vendor(usage, catalog, "acme")

    def test_unmapped_error_names_the_vendor_and_the_catalog(self):
        catalog = build_catalog({"acme": build_per_minute_vendor()})
        usage = build_usage_profile({"windows-x64": 10.0})

        with pytest.raises(replay.UnmappedRunnerClassError) as excinfo:
            replay.replay_usage_for_vendor(usage, catalog, "acme")

        message = str(excinfo.value)
        assert "acme" in message
        assert "pricing-catalog.json" in message

    def test_unavailable_applies_to_credit_vendors_too(self):
        catalog = build_catalog({
            "circleci": build_credit_vendor(
                credits_per_minute={"linux-x64-default": 10},
                runner_class_equivalents={"linux-x64-default": "docker/medium", "macos": None},
            ),
        })
        usage = build_usage_profile({"linux-x64-default": 1000.0, "macos": 320.0})

        result = replay.replay_usage_for_vendor(usage, catalog, "circleci")

        assert result.total_monthly_cost == pytest.approx(6.0)
        assert not result.is_like_for_like

    # An unavailable class the repo never runs shouldn't make an otherwise
    # complete comparison look partial.
    def test_unused_unavailable_class_does_not_make_result_partial(self):
        catalog = build_catalog({
            "acme": build_per_minute_vendor(
                rates={"linux-x64-default": 0.006},
                runner_class_equivalents={"linux-x64-default": "docker/medium", "macos": None},
            ),
        })
        usage = build_usage_profile({"linux-x64-default": 1000.0})

        result = replay.replay_usage_for_vendor(usage, catalog, "acme")

        assert result.is_like_for_like
        assert result.excluded_line_items == []


# ---------------------------------------------------------------------------
# Unsupported archetypes and vendor lookup
# ---------------------------------------------------------------------------

class TestUnsupportedAndLookup:
    def test_unknown_vendor_raises_pricing_catalog_error(self):
        catalog = build_catalog({"acme": build_per_minute_vendor()})

        with pytest.raises(lpc.PricingCatalogError, match="nope"):
            replay.replay_usage_for_vendor(build_usage_profile(), catalog, "nope")

    def test_unmodelable_pricing_model_raises(self):
        vendor = build_per_minute_vendor()
        vendor["pricing_model"] = "per_active_user_flat_plus_usage"
        catalog = build_catalog({"buildkite": vendor})

        with pytest.raises(replay.UnsupportedPricingModelError) as excinfo:
            replay.replay_usage_for_vendor(build_usage_profile(), catalog, "buildkite")

        assert "per_active_user_flat_plus_usage" in str(excinfo.value)


# ---------------------------------------------------------------------------
# replay_usage_for_all_vendors
# ---------------------------------------------------------------------------

class TestReplayAllVendors:
    def test_results_are_sorted_cheapest_first(self):
        catalog = build_catalog({
            "pricey": build_per_minute_vendor(rates={"linux-x64-default": 0.020}),
            "cheap": build_per_minute_vendor(rates={"linux-x64-default": 0.002}),
            "middling": build_per_minute_vendor(rates={"linux-x64-default": 0.006}),
        })

        results = replay.replay_usage_for_all_vendors(build_usage_profile(), catalog)

        assert [result.vendor for result in results] == ["cheap", "middling", "pricey"]

    def test_mixed_archetypes_compare_on_dollars(self):
        catalog = build_catalog({
            "per-minute": build_per_minute_vendor(rates={"linux-x64-default": 0.010}),
            "credit": build_credit_vendor(credits_per_minute={"linux-x64-default": 10}, usd_per_credit=0.0006),
        })

        results = replay.replay_usage_for_all_vendors(build_usage_profile(), catalog)

        assert results[0].vendor == "credit"
        assert results[0].total_monthly_cost == pytest.approx(6.0)
        assert results[1].total_monthly_cost == pytest.approx(10.0)

    def test_explicit_vendor_subset_is_honoured(self):
        catalog = build_catalog({
            "acme": build_per_minute_vendor(),
            "other": build_per_minute_vendor(rates={"linux-x64-default": 0.001}),
        })

        results = replay.replay_usage_for_all_vendors(build_usage_profile(), catalog, vendors=["acme"])

        assert [result.vendor for result in results] == ["acme"]

    # One unmappable vendor must not be papered over by the others'
    # successful results.
    def test_one_unmapped_vendor_fails_the_whole_replay(self):
        catalog = build_catalog({
            "fine": build_per_minute_vendor(rates={"linux-x64-default": 0.006, "macos": 0.05}),
            "incomplete": build_per_minute_vendor(rates={"linux-x64-default": 0.006}),
        })
        usage = build_usage_profile({"linux-x64-default": 1000.0, "macos": 100.0})

        with pytest.raises(replay.UnmappedRunnerClassError, match="incomplete"):
            replay.replay_usage_for_all_vendors(usage, catalog)


# ---------------------------------------------------------------------------
# The real catalog
# ---------------------------------------------------------------------------

def test_replays_against_the_real_catalog():
    catalog = lpc.load_pricing_catalog(REAL_CATALOG_PATH)
    usage = build_usage_profile({"linux-x64-default": 1000.0, "macos": 100.0})

    result = replay.replay_usage_for_vendor(usage, catalog, "github-actions")

    assert result.total_monthly_cost == pytest.approx(1000 * 0.006 + 100 * 0.062)
    assert result.is_like_for_like


# ---------------------------------------------------------------------------
# Fixed monthly fees
# ---------------------------------------------------------------------------

class TestBaseMonthlyCostInReplay:
    def test_total_is_usage_plus_the_fixed_fee(self):
        catalog = build_catalog({
            "depot": build_per_minute_vendor(rates={"linux-x64-default": 0.004}, base_monthly_cost=20.0)
        })
        profile = build_usage_profile(per_class_minutes_monthly={"linux-x64-default": 1000.0})

        result = replay.replay_usage_for_vendor(profile, catalog, "depot")

        assert result.usage_monthly_cost == pytest.approx(4.0)
        assert result.base_monthly_cost == 20.0
        assert result.total_monthly_cost == pytest.approx(24.0)
        assert result.has_unmodeled_fees is False

    def test_zero_fee_leaves_the_total_equal_to_usage(self):
        catalog = build_catalog({
            "acme": build_per_minute_vendor(rates={"linux-x64-default": 0.006}, base_monthly_cost=0)
        })
        profile = build_usage_profile(per_class_minutes_monthly={"linux-x64-default": 1000.0})

        result = replay.replay_usage_for_vendor(profile, catalog, "acme")

        assert result.usage_monthly_cost == pytest.approx(6.0)
        assert result.total_monthly_cost == pytest.approx(6.0)
        assert result.has_unmodeled_fees is False

    # An unpriceable fee must not be silently coerced to zero; the total is
    # the usage leg alone and the flag is what says so.
    def test_unpriceable_fee_leaves_a_usage_only_total_and_raises_the_flag(self):
        catalog = build_catalog({
            "runs-on": build_per_minute_vendor(
                rates={"linux-x64-default": 0.001},
                base_monthly_cost=None,
                base_cost_note="Annual license from EUR 300/yr.",
            )
        })
        profile = build_usage_profile(per_class_minutes_monthly={"linux-x64-default": 1000.0})

        result = replay.replay_usage_for_vendor(profile, catalog, "runs-on")

        assert result.total_monthly_cost == pytest.approx(1.0)
        assert result.has_unmodeled_fees is True
        assert result.base_cost_note == "Annual license from EUR 300/yr."

    def test_credit_based_vendor_also_carries_its_fixed_fee(self):
        catalog = build_catalog({
            "circleci": build_credit_vendor(
                credits_per_minute={"linux-x64-default": 10},
                usd_per_credit=0.0006,
                base_monthly_cost=15.0,
            )
        })
        profile = build_usage_profile(per_class_minutes_monthly={"linux-x64-default": 1000.0})

        result = replay.replay_usage_for_vendor(profile, catalog, "circleci")

        assert result.usage_monthly_cost == pytest.approx(6.0)
        assert result.total_monthly_cost == pytest.approx(21.0)

    # The ordering has to reflect the fee, or the vendor with a large fee and
    # cheap minutes keeps sorting to the top of the table.
    def test_ordering_accounts_for_the_fixed_fee(self):
        catalog = build_catalog({
            "cheap-minutes-big-fee": build_per_minute_vendor(
                rates={"linux-x64-default": 0.001}, base_monthly_cost=50.0
            ),
            "dearer-minutes-no-fee": build_per_minute_vendor(
                rates={"linux-x64-default": 0.006}, base_monthly_cost=0
            ),
        })
        profile = build_usage_profile(per_class_minutes_monthly={"linux-x64-default": 1000.0})

        results = replay.replay_usage_for_all_vendors(profile, catalog)

        # 1.00 + 50.00 = 51.00 against 6.00 flat.
        assert [r.vendor for r in results] == ["dearer-minutes-no-fee", "cheap-minutes-big-fee"]

    def test_fee_applies_even_when_no_minutes_were_measured(self):
        catalog = build_catalog({
            "depot": build_per_minute_vendor(rates={"linux-x64-default": 0.004}, base_monthly_cost=20.0)
        })
        profile = build_usage_profile(per_class_minutes_monthly={})

        result = replay.replay_usage_for_vendor(profile, catalog, "depot")

        assert result.usage_monthly_cost == 0
        assert result.total_monthly_cost == pytest.approx(20.0)
