import json
import os

import pytest

import compute_current_vendor_cost as ccvc
import load_pricing_catalog as lpc

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_CATALOG_PATH = os.path.join(REPO_ROOT, "skills", "ci-cost", "references", "pricing-catalog.json")


# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------

def build_catalog(vendors=None, catalog_version="0.1.0"):
    catalog = {"catalog_version": catalog_version, "disclaimer": "test disclaimer"}
    if vendors is not None:
        catalog["vendors"] = vendors
    return catalog


def build_vendor(
    pricing_model="per_minute_by_runner_class",
    plan_tier="Team",
    source_url="https://example.com/pricing",
    snapshot_date="2026-08-02",
    rates=None,
    base_monthly_cost=0,
):
    return {
        "pricing_model": pricing_model,
        "plan_tier": plan_tier,
        "source_url": source_url,
        "snapshot_date": snapshot_date,
        "base_monthly_cost": base_monthly_cost,
        "rates": {"linux-x64-default": 0.006, "windows-x64": 0.016} if rates is None else rates,
    }


def write_json(path, data):
    with open(path, "w") as f:
        json.dump(data, f)
    return str(path)


def write_catalog_fixture(tmp_path, vendor_name="github-actions", **vendor_kwargs):
    catalog = build_catalog(vendors={vendor_name: build_vendor(**vendor_kwargs)})
    return write_json(tmp_path / "pricing-catalog.json", catalog)


def build_usage_profile(**overrides):
    profile = {
        "owner": "acme",
        "repo": "widgets",
        "window_days": 30,
        "sampled_days": 10.0,
        "sampled_run_count": 5,
        "sampled_job_count": 10,
        "low_confidence": False,
        "per_class_minutes_sampled": {"linux-x64-default": 100.0},
        "per_class_minutes_monthly": {"linux-x64-default": 300.0},
    }
    profile.update(overrides)
    return profile


def write_usage_profile(tmp_path, **overrides):
    return write_json(tmp_path / "usage-profile.json", build_usage_profile(**overrides))


# ---------------------------------------------------------------------------
# validate_usage_profile
# ---------------------------------------------------------------------------

class TestValidateUsageProfile:
    def test_valid_profile_does_not_raise(self):
        ccvc.validate_usage_profile(build_usage_profile())

    def test_non_dict_input_raises(self):
        with pytest.raises(ccvc.UsageProfileParseError, match="must be a JSON object"):
            ccvc.validate_usage_profile(["not", "a", "dict"])

    @pytest.mark.parametrize(
        "missing_fields",
        [
            ("owner",),
            ("repo",),
            ("per_class_minutes_monthly",),
            ("owner", "repo"),
            ("owner", "repo", "per_class_minutes_monthly"),
        ],
    )
    def test_missing_required_fields_raises_with_field_names(self, missing_fields):
        profile = build_usage_profile()
        for field in missing_fields:
            del profile[field]

        with pytest.raises(ccvc.UsageProfileParseError) as excinfo:
            ccvc.validate_usage_profile(profile)

        message = str(excinfo.value)
        assert "missing required field" in message
        for field in missing_fields:
            assert field in message


# ---------------------------------------------------------------------------
# load_usage_profile
# ---------------------------------------------------------------------------

class TestLoadUsageProfile:
    def test_reads_json_file_correctly(self, tmp_path):
        profile = build_usage_profile(owner="someowner", repo="somerepo")
        path = write_json(tmp_path / "usage-profile.json", profile)

        loaded = ccvc.load_usage_profile(path)

        assert loaded == profile


# ---------------------------------------------------------------------------
# load_vendor_pricing
# ---------------------------------------------------------------------------

class TestLoadVendorPricing:
    def test_happy_path_against_fixture_catalog(self, tmp_path):
        rates = {"linux-x64-default": 0.006, "windows-x64": 0.016}
        path = write_catalog_fixture(tmp_path, rates=rates, snapshot_date="2026-01-01")

        rate_table, snapshot_date, catalog_version, vendor_entry = ccvc.load_vendor_pricing(path, "github-actions")

        assert rate_table == rates
        assert snapshot_date == "2026-01-01"

    def test_happy_path_against_real_catalog(self):
        rate_table, snapshot_date, catalog_version, vendor_entry = ccvc.load_vendor_pricing(REAL_CATALOG_PATH, "github-actions")

        assert rate_table["linux-x64-default"] == 0.006
        assert rate_table["macos"] == 0.062
        assert snapshot_date == "2026-08-02"

    def test_missing_catalog_file_raises_pricing_catalog_error(self, tmp_path):
        missing_path = str(tmp_path / "does-not-exist.json")

        with pytest.raises(lpc.PricingCatalogError):
            ccvc.load_vendor_pricing(missing_path, "github-actions")

    def test_vendor_not_present_raises_pricing_catalog_error(self, tmp_path):
        path = write_catalog_fixture(tmp_path, vendor_name="github-actions")

        with pytest.raises(lpc.PricingCatalogError, match="no-such-vendor"):
            ccvc.load_vendor_pricing(path, "no-such-vendor")

    def test_malformed_catalog_json_raises_pricing_catalog_error(self, tmp_path):
        path = tmp_path / "pricing-catalog.json"
        path.write_text("{ not valid json ")

        with pytest.raises(lpc.PricingCatalogError):
            ccvc.load_vendor_pricing(str(path), "github-actions")


# ---------------------------------------------------------------------------
# compute_current_vendor_cost
# ---------------------------------------------------------------------------

class TestComputeCurrentVendorCost:
    def test_correct_per_class_cost_and_total(self):
        usage_profile = {
            "per_class_minutes_monthly": {
                "linux-x64-default": 1000.0,
                "windows-x64": 200.0,
            }
        }
        rate_table = {"linux-x64-default": 0.006, "windows-x64": 0.016}

        line_items, total_monthly_cost, vendor_attributed = ccvc.compute_current_vendor_cost(
            usage_profile, rate_table, "github-actions"
        )

        by_class = {item["runner_class"]: item for item in line_items}
        assert by_class["linux-x64-default"]["monthly_cost"] == pytest.approx(6.0)
        assert by_class["windows-x64"]["monthly_cost"] == pytest.approx(3.2)
        assert total_monthly_cost == pytest.approx(9.2)
        assert vendor_attributed == []

    def test_line_items_sorted_by_runner_class(self):
        usage_profile = {
            "per_class_minutes_monthly": {
                "windows-x64": 10.0,
                "linux-x64-default": 10.0,
                "macos": 10.0,
            }
        }
        rate_table = {"windows-x64": 0.016, "linux-x64-default": 0.006, "macos": 0.08}

        line_items, _, _ = ccvc.compute_current_vendor_cost(usage_profile, rate_table, "github-actions")
        assert [item["runner_class"] for item in line_items] == [
            "linux-x64-default",
            "macos",
            "windows-x64",
        ]

    def test_raises_missing_rate_for_runner_class_instead_of_silent_zero(self):
        usage_profile = {
            "per_class_minutes_monthly": {
                "linux-x64-default": 1000.0,
                "windows-arm64": 50.0,
            }
        }
        rate_table = {"linux-x64-default": 0.006}

        with pytest.raises(ccvc.MissingRateForRunnerClassError) as excinfo:
            ccvc.compute_current_vendor_cost(usage_profile, rate_table, "github-actions")

        assert excinfo.value.missing_classes == {"windows-arm64"}

    def test_missing_rate_error_carries_multiple_missing_class_names_and_mentions_catalog(self):
        usage_profile = {
            "per_class_minutes_monthly": {
                "windows-arm64": 50.0,
                "macos-4-core": 20.0,
            }
        }
        rate_table = {}

        with pytest.raises(ccvc.MissingRateForRunnerClassError) as excinfo:
            ccvc.compute_current_vendor_cost(usage_profile, rate_table, "github-actions")

        message = str(excinfo.value)
        assert excinfo.value.missing_classes == {"windows-arm64", "macos-4-core"}
        assert "windows-arm64" in message
        assert "macos-4-core" in message
        assert "pricing-catalog.json" in message
        assert "pricing-data.md" not in message


# ---------------------------------------------------------------------------
# split_vendor_attributed_minutes / vendor-attributed runner classes
# ---------------------------------------------------------------------------

class TestVendorAttributedMinutes:
    def test_splits_vendor_attributed_class_out_of_priceable_minutes(self):
        priceable, vendor_attributed = ccvc.split_vendor_attributed_minutes({
            "linux-x64-default": 1000.0,
            "vendor:blacksmith": 200.0,
        })
        assert priceable == {"linux-x64-default": 1000.0}
        assert vendor_attributed == [
            {"runner_class": "vendor:blacksmith", "monthly_minutes": 200.0, "attributed_vendor": "blacksmith"}
        ]

    def test_no_vendor_attributed_classes_returns_empty_list(self):
        priceable, vendor_attributed = ccvc.split_vendor_attributed_minutes({"linux-x64-default": 1000.0})
        assert priceable == {"linux-x64-default": 1000.0}
        assert vendor_attributed == []

    def test_vendor_attributed_class_does_not_trigger_missing_rate_error(self):
        # Without the split, "vendor:blacksmith" would have no entry in any
        # GitHub Actions rate table and would raise MissingRateForRunnerClassError
        # -- the wrong failure, since nothing is missing from the catalog.
        usage_profile = {
            "per_class_minutes_monthly": {
                "linux-x64-default": 1000.0,
                "vendor:blacksmith": 200.0,
            }
        }
        rate_table = {"linux-x64-default": 0.006}

        line_items, total_monthly_cost, vendor_attributed = ccvc.compute_current_vendor_cost(
            usage_profile, rate_table, "github-actions"
        )

        assert [item["runner_class"] for item in line_items] == ["linux-x64-default"]
        assert total_monthly_cost == pytest.approx(6.0)
        assert vendor_attributed == [
            {"runner_class": "vendor:blacksmith", "monthly_minutes": 200.0, "attributed_vendor": "blacksmith"}
        ]


# ---------------------------------------------------------------------------
# render_cost_report
# ---------------------------------------------------------------------------

class TestRenderCostReport:
    def _usage_profile(self, low_confidence=False):
        return {
            "owner": "acme",
            "repo": "widgets",
            "low_confidence": low_confidence,
        }

    def test_caveat_note_present_when_linux_x64_default_in_line_items(self):
        line_items = [
            {
                "runner_class": "linux-x64-default",
                "monthly_minutes": 100.0,
                "rate_per_minute": 0.006,
                "monthly_cost": 0.6,
            }
        ]
        report = ccvc.render_cost_report(
            self._usage_profile(), line_items, 0.6, "github-actions", "2026-07-15", "0.1.0"
        )
        assert ccvc.ASSUMED_LINUX_X64_DEFAULT_RATE_NOTE in report

    def test_caveat_note_absent_when_linux_x64_default_not_in_line_items(self):
        line_items = [
            {
                "runner_class": "windows-x64",
                "monthly_minutes": 100.0,
                "rate_per_minute": 0.016,
                "monthly_cost": 1.6,
            }
        ]
        report = ccvc.render_cost_report(
            self._usage_profile(), line_items, 1.6, "github-actions", "2026-07-15", "0.1.0"
        )
        assert ccvc.ASSUMED_LINUX_X64_DEFAULT_RATE_NOTE not in report

    def test_low_confidence_warning_present_when_true(self):
        report = ccvc.render_cost_report(
            self._usage_profile(low_confidence=True), [], 0.0, "github-actions", "2026-07-15", "0.1.0"
        )
        assert "Low confidence" in report

    def test_low_confidence_warning_absent_when_false(self):
        report = ccvc.render_cost_report(
            self._usage_profile(low_confidence=False), [], 0.0, "github-actions", "2026-07-15", "0.1.0"
        )
        assert "Low confidence" not in report

    def test_header_contains_vendor_name_and_catalog_snapshot_date(self):
        report = ccvc.render_cost_report(
            self._usage_profile(), [], 0.0, "github-actions", "2026-07-15", "0.1.0"
        )
        assert "2026-07-15" in report
        assert "Vendor: github-actions" in report
        assert "acme/widgets" in report

    def test_vendor_attributed_section_present_when_given(self):
        report = ccvc.render_cost_report(
            self._usage_profile(), [], 0.0, "github-actions", "2026-07-15", "0.1.0",
            vendor_attributed=[
                {"runner_class": "vendor:blacksmith", "monthly_minutes": 200.0, "attributed_vendor": "blacksmith"}
            ],
        )
        assert "already attributed to another vendor" in report
        assert "vendor:blacksmith" in report
        assert "200.00" in report
        assert "blacksmith" in report

    def test_vendor_attributed_section_absent_when_not_given(self):
        report = ccvc.render_cost_report(
            self._usage_profile(), [], 0.0, "github-actions", "2026-07-15", "0.1.0"
        )
        assert "already attributed to another vendor" not in report

    def test_dollar_amounts_formatted_with_correct_precision(self):
        line_items = [
            {
                "runner_class": "linux-x64-default",
                "monthly_minutes": 1234.5,
                "rate_per_minute": 0.006,
                "monthly_cost": 7.407,
            }
        ]
        report = ccvc.render_cost_report(
            self._usage_profile(), line_items, 7.407, "github-actions", "2026-07-15", "0.1.0"
        )
        # Rate is shown with 4 decimal places, minutes and totals with 2.
        assert "$0.0060" in report
        assert "1234.50" in report
        assert "$7.41" in report
        assert "**Total estimated monthly cost: $7.41**" in report


# ---------------------------------------------------------------------------
# main() end-to-end
# ---------------------------------------------------------------------------

class TestMain:
    def test_writes_report_file_and_prints_it(self, tmp_path, capsys):
        usage_path = write_usage_profile(tmp_path)
        catalog_path = write_catalog_fixture(tmp_path)
        output_path = tmp_path / "ci-cost-report.md"

        ccvc.main([
            str(usage_path),
            "--pricing-catalog", str(catalog_path),
            "--vendor", "github-actions",
            "--output", str(output_path),
        ])

        assert output_path.exists()
        content = output_path.read_text()
        assert "ci-cost report" in content
        assert "Total estimated monthly cost" in content

        captured = capsys.readouterr()
        assert "Total estimated monthly cost" in captured.out

    def test_missing_usage_profile_file_exits_cleanly(self, tmp_path, capsys):
        catalog_path = write_catalog_fixture(tmp_path)
        output_path = tmp_path / "ci-cost-report.md"

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(tmp_path / "does-not-exist.json"),
                "--pricing-catalog", str(catalog_path),
                "--vendor", "github-actions",
                "--output", str(output_path),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err
        assert not output_path.exists()

    def test_missing_pricing_catalog_file_exits_cleanly(self, tmp_path, capsys):
        usage_path = write_usage_profile(tmp_path)
        output_path = tmp_path / "ci-cost-report.md"

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(usage_path),
                "--pricing-catalog", str(tmp_path / "does-not-exist.json"),
                "--vendor", "github-actions",
                "--output", str(output_path),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err
        assert not output_path.exists()

    def test_vendor_not_found_exits_cleanly(self, tmp_path, capsys):
        usage_path = write_usage_profile(tmp_path)
        catalog_path = write_catalog_fixture(tmp_path)
        output_path = tmp_path / "ci-cost-report.md"

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(usage_path),
                "--pricing-catalog", str(catalog_path),
                "--vendor", "no-such-vendor",
                "--output", str(output_path),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err
        assert not output_path.exists()

    def test_malformed_usage_profile_json_exits_cleanly(self, tmp_path, capsys):
        usage_path = tmp_path / "usage-profile.json"
        usage_path.write_text(json.dumps({"owner": "acme", "repo": "widgets"}))
        catalog_path = write_catalog_fixture(tmp_path)
        output_path = tmp_path / "ci-cost-report.md"

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(usage_path),
                "--pricing-catalog", str(catalog_path),
                "--vendor", "github-actions",
                "--output", str(output_path),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err
        assert "per_class_minutes_monthly" in captured.err
        assert not output_path.exists()

    def test_missing_rate_for_runner_class_exits_cleanly(self, tmp_path, capsys):
        usage_path = write_usage_profile(
            tmp_path, per_class_minutes_monthly={"windows-arm64": 300.0}
        )
        catalog_path = write_catalog_fixture(tmp_path)  # only has linux-x64-default, windows-x64
        output_path = tmp_path / "ci-cost-report.md"

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(usage_path),
                "--pricing-catalog", str(catalog_path),
                "--vendor", "github-actions",
                "--output", str(output_path),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err
        assert "windows-arm64" in captured.err
        assert not output_path.exists()

    def test_output_parent_directory_created_if_missing(self, tmp_path):
        usage_path = write_usage_profile(tmp_path)
        catalog_path = write_catalog_fixture(tmp_path)
        output_path = tmp_path / "reports" / "nested" / "ci-cost-report.md"

        ccvc.main([
            str(usage_path),
            "--pricing-catalog", str(catalog_path),
            "--vendor", "github-actions",
            "--output", str(output_path),
        ])

        assert output_path.exists()

    def test_end_to_end_against_real_pricing_catalog(self, tmp_path, capsys):
        usage_path = write_usage_profile(
            tmp_path,
            per_class_minutes_monthly={
                "linux-x64-default": 1000.0,
                "linux-arm64": 200.0,
                "windows-x64": 150.0,
                "windows-arm64": 50.0,
                "macos": 30.0,
            },
        )
        output_path = tmp_path / "ci-cost-report.md"

        ccvc.main([
            str(usage_path),
            "--pricing-catalog", REAL_CATALOG_PATH,
            "--vendor", "github-actions",
            "--output", str(output_path),
        ])

        content = output_path.read_text()
        assert "Vendor: github-actions" in content
        assert "Pricing catalog version: 0.2.0, snapshot: 2026-08-02" in content
        # 1000*0.006 + 200*0.005 + 150*0.010 + 50*0.010 + 30*0.062 = 6 + 1 + 1.5 + 0.5 + 1.86 = 10.86
        assert "**Total estimated monthly cost: $10.86**" in content
        assert ccvc.ASSUMED_LINUX_X64_DEFAULT_RATE_NOTE in content

        captured = capsys.readouterr()
        assert "Total estimated monthly cost" in captured.out


# ---------------------------------------------------------------------------
# Regression checks for the Opus-review bug fixes (untyped
# per_class_minutes_monthly values crashing with a raw TypeError, and the
# report omitting catalog_version).
# ---------------------------------------------------------------------------

class TestBugFixRegressions:
    # Finding 1: non-dict / non-numeric / non-finite / negative values in
    # per_class_minutes_monthly must raise UsageProfileParseError, not crash
    # with a raw TypeError somewhere downstream.
    def test_finding1_per_class_minutes_monthly_not_a_dict_raises(self):
        profile = build_usage_profile(per_class_minutes_monthly=None)
        with pytest.raises(ccvc.UsageProfileParseError, match="per_class_minutes_monthly"):
            ccvc.validate_usage_profile(profile)

    @pytest.mark.parametrize("bad_value", ["60", None, ["not", "a", "number"], {}])
    def test_finding1_minute_value_wrong_type_raises(self, bad_value):
        profile = build_usage_profile(per_class_minutes_monthly={"macos": bad_value})
        with pytest.raises(ccvc.UsageProfileParseError, match="macos"):
            ccvc.validate_usage_profile(profile)

    @pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf"), -5.0])
    def test_finding1_minute_value_non_finite_or_negative_raises(self, bad_value):
        profile = build_usage_profile(per_class_minutes_monthly={"macos": bad_value})
        with pytest.raises(ccvc.UsageProfileParseError, match="macos"):
            ccvc.validate_usage_profile(profile)

    def test_finding1_boolean_minute_value_rejected(self):
        profile = build_usage_profile(per_class_minutes_monthly={"macos": True})
        with pytest.raises(ccvc.UsageProfileParseError, match="macos"):
            ccvc.validate_usage_profile(profile)

    def test_finding1_main_exits_cleanly_instead_of_raw_typeerror(self, tmp_path, capsys):
        usage_path = write_usage_profile(tmp_path, per_class_minutes_monthly={"macos": None})
        pricing_path = write_catalog_fixture(tmp_path, rates={"macos": 0.062})

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(usage_path),
                "--pricing-catalog", pricing_path,
                "--vendor", "github-actions",
                "--output", str(tmp_path / "report.md"),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err

    # Finding 2: the report must show the catalog version, not just the
    # snapshot date.
    def test_finding2_report_includes_catalog_version(self):
        report = ccvc.render_cost_report(
            build_usage_profile(), [], 0.0, "github-actions", "2026-07-15", "0.1.0"
        )
        assert "0.1.0" in report

    def test_finding2_load_vendor_pricing_returns_catalog_version(self, tmp_path):
        catalog = build_catalog(vendors={"github-actions": build_vendor()}, catalog_version="9.9.9")
        path = write_json(tmp_path / "pricing-catalog.json", catalog)
        _, _, catalog_version, _ = ccvc.load_vendor_pricing(path, "github-actions")
        assert catalog_version == "9.9.9"


# ---------------------------------------------------------------------------
# Fixed monthly fees
# ---------------------------------------------------------------------------

class TestBaseMonthlyCostInCurrentVendorCost:
    def test_fee_is_added_to_the_total(self):
        usage_profile = {"per_class_minutes_monthly": {"linux-x64-default": 1000.0}}
        rate_table = {"linux-x64-default": 0.006}

        _, total, _ = ccvc.compute_current_vendor_cost(
            usage_profile, rate_table, "depot", base_monthly_cost=20.0
        )

        assert total == pytest.approx(26.0)

    def test_default_of_no_fee_leaves_the_total_unchanged(self):
        usage_profile = {"per_class_minutes_monthly": {"linux-x64-default": 1000.0}}
        rate_table = {"linux-x64-default": 0.006}

        _, total, _ = ccvc.compute_current_vendor_cost(usage_profile, rate_table, "github-actions")

        assert total == pytest.approx(6.0)

    # None means "a fee exists that can't be priced", so it must not be
    # coerced into either a number or a silent zero in the total.
    def test_unpriceable_fee_contributes_nothing_to_the_total(self):
        usage_profile = {"per_class_minutes_monthly": {"linux-x64-default": 1000.0}}
        rate_table = {"linux-x64-default": 0.001}

        _, total, _ = ccvc.compute_current_vendor_cost(
            usage_profile, rate_table, "runs-on", base_monthly_cost=None
        )

        assert total == pytest.approx(1.0)


class TestBaseMonthlyCostInTheReport:
    def _render(self, **kwargs):
        return ccvc.render_cost_report(
            build_usage_profile(),
            [{"runner_class": "linux-x64-default", "monthly_minutes": 1000.0,
              "rate_per_minute": 0.006, "monthly_cost": 6.0}],
            kwargs.pop("total", 26.0),
            "depot", "2026-08-04", "0.2.0", **kwargs,
        )

    def test_report_shows_the_fee_and_the_usage_leg_separately(self):
        report = self._render(base_monthly_cost=20.0)

        assert "Fixed monthly fee: $20.00/mo" in report
        assert "Usage: $6.00/mo" in report
        assert "Total estimated monthly cost: $26.00" in report

    def test_no_fee_line_when_the_vendor_charges_none(self):
        report = self._render(total=6.0, base_monthly_cost=0)

        assert "Fixed monthly fee" not in report
        assert "Total estimated monthly cost: $6.00" in report

    # A usage-only total presented without this caveat is the exact failure
    # this field was added to prevent.
    def test_unpriceable_fee_is_disclosed_and_the_total_called_a_floor(self):
        report = self._render(
            total=6.0,
            base_monthly_cost=None,
            base_cost_note="Annual license from EUR 300/yr, tiered by runner volume.",
        )

        assert "covers usage only" in report
        assert "EUR 300" in report
        assert "floor" in report


# ---------------------------------------------------------------------------
# Public repositories
# ---------------------------------------------------------------------------

class TestPublicRepoFreeTierInCurrentVendorCost:
    FREE_TIER_VENDOR = {"standard_runners_free_for_public_repos": True}

    def test_public_repo_pays_nothing_for_standard_runners(self):
        usage_profile = {
            "per_class_minutes_monthly": {"linux-x64-default": 124924.77},
            "repo_visibility": "public",
        }

        line_items, total, _ = ccvc.compute_current_vendor_cost(
            usage_profile, {"linux-x64-default": 0.006}, "github-actions",
            vendor_entry=self.FREE_TIER_VENDOR,
        )

        assert total == 0
        assert line_items[0]["free_on_public_repo"] is True

    def test_private_repo_is_billed_normally(self):
        usage_profile = {
            "per_class_minutes_monthly": {"linux-x64-default": 1000.0},
            "repo_visibility": "private",
        }

        line_items, total, _ = ccvc.compute_current_vendor_cost(
            usage_profile, {"linux-x64-default": 0.006}, "github-actions",
            vendor_entry=self.FREE_TIER_VENDOR,
        )

        assert total == pytest.approx(6.0)
        assert "free_on_public_repo" not in line_items[0]

    def test_public_repo_still_pays_for_larger_runners(self):
        usage_profile = {
            "per_class_minutes_monthly": {"linux-x64-default": 1000.0, "linux-x64-16-core": 500.0},
            "repo_visibility": "public",
        }

        _, total, _ = ccvc.compute_current_vendor_cost(
            usage_profile, {"linux-x64-default": 0.006, "linux-x64-16-core": 0.032},
            "github-actions", vendor_entry=self.FREE_TIER_VENDOR,
        )

        assert total == pytest.approx(16.0)

    def test_report_explains_why_the_rows_are_zero(self):
        report = ccvc.render_cost_report(
            build_usage_profile(repo_visibility="public"),
            [{"runner_class": "linux-x64-default", "monthly_minutes": 1000.0,
              "rate_per_minute": 0, "monthly_cost": 0, "free_on_public_repo": True}],
            0, "github-actions", "2026-08-02", "0.2.0",
        )

        assert "does not charge for on public repositories" in report
        assert "This repository is public" in report

    def test_report_discloses_the_included_minutes_allowance(self):
        report = ccvc.render_cost_report(
            build_usage_profile(),
            [{"runner_class": "linux-x64-default", "monthly_minutes": 1000.0,
              "rate_per_minute": 0.006, "monthly_cost": 6.0}],
            6.0, "github-actions", "2026-08-02", "0.2.0",
            included_minutes_note="Team includes 3,000 minutes/month account-wide.",
        )

        assert "Included minutes:" in report
        assert "3,000" in report
        # disclosed, not deducted
        assert "Total estimated monthly cost: $6.00" in report

    def test_end_to_end_public_repo_against_the_real_catalog(self, tmp_path):
        usage_path = write_usage_profile(
            tmp_path,
            repo_visibility="public",
            per_class_minutes_monthly={"linux-x64-default": 124924.77},
        )
        output_path = tmp_path / "ci-cost-report.md"

        ccvc.main([
            str(usage_path),
            "--pricing-catalog", REAL_CATALOG_PATH,
            "--vendor", "github-actions",
            "--output", str(output_path),
        ])

        content = output_path.read_text()
        assert "Total estimated monthly cost: $0.00" in content
        assert "public repositories" in content


# ---------------------------------------------------------------------------
# Empty samples in the report
# ---------------------------------------------------------------------------

class TestNoMeasuredUsageInTheReport:
    def test_empty_line_items_produce_an_explicit_warning(self):
        report = ccvc.render_cost_report(
            build_usage_profile(per_class_minutes_monthly={}),
            [], 0, "github-actions", "2026-08-02", "0.2.0",
        )

        assert "**No measured usage.**" in report
        assert "no billable runner minutes" in report

    def test_all_zero_minutes_also_warns(self):
        report = ccvc.render_cost_report(
            build_usage_profile(),
            [{"runner_class": "linux-x64-default", "monthly_minutes": 0.0,
              "rate_per_minute": 0.006, "monthly_cost": 0.0}],
            0, "github-actions", "2026-08-02", "0.2.0",
        )

        assert "**No measured usage.**" in report

    def test_real_usage_produces_no_such_warning(self):
        report = ccvc.render_cost_report(
            build_usage_profile(),
            [{"runner_class": "linux-x64-default", "monthly_minutes": 1000.0,
              "rate_per_minute": 0.006, "monthly_cost": 6.0}],
            6.0, "github-actions", "2026-08-02", "0.2.0",
        )

        assert "No measured usage" not in report

    # The warning has to name the two things that actually cause it, or the
    # reader has no next step.
    def test_warning_names_the_likely_causes(self):
        report = ccvc.render_cost_report(
            build_usage_profile(per_class_minutes_monthly={}),
            [], 0, "github-actions", "2026-08-02", "0.2.0",
        )

        assert "GitHub Actions" in report
        assert "window" in report
