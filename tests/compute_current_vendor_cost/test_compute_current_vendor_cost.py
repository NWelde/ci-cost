import json
import os

import pytest

import compute_current_vendor_cost as ccvc


# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------

def build_pricing_markdown(vendors):
    """vendors: list of (name, table_body_lines_or_None). table_body_lines_or_None
    is a list of markdown table lines to place under "### Verified rate table",
    or None to omit the heading entirely."""
    lines = [
        "# Scraped vendor pricing data",
        "",
        "Generated: 2026-07-15",
        "",
    ]
    for name, table_lines in vendors:
        lines.append(f"## {name}")
        lines.append("")
        lines.append("Some prose about this vendor's plans.")
        lines.append("")
        if table_lines is not None:
            lines.append("### Verified rate table")
            lines.append("")
            lines.extend(table_lines)
            lines.append("")
    return "\n".join(lines)


WELL_FORMED_TABLE = [
    "| Runner class | Rate ($/min) |",
    "| --- | --- |",
    "| linux-x64-default | 0.006 |",
    "| windows-x64 | 0.016 |",
]

TODO_PLACEHOLDER_TABLE = [
    "| Runner class | Rate ($/min) |",
    "| --- | --- |",
]

MALFORMED_ROW_TABLE = [
    "| Runner class | Rate ($/min) |",
    "| --- | --- |",
    "| linux-x64-default | 0.006 | extra |",
]

NON_NUMERIC_RATE_TABLE = [
    "| Runner class | Rate ($/min) |",
    "| --- | --- |",
    "| linux-x64-default | not-a-number |",
]


# ---------------------------------------------------------------------------
# extract_catalog_generated_date
# ---------------------------------------------------------------------------

class TestExtractCatalogGeneratedDate:
    def test_finds_generated_date(self):
        markdown = "# Header\n\nGenerated: 2026-07-15\n\nrest of doc"
        assert ccvc.extract_catalog_generated_date(markdown) == "2026-07-15"

    def test_raises_when_missing(self):
        markdown = "# Header\n\nNo date line here.\n"
        with pytest.raises(ccvc.PricingDataParseError):
            ccvc.extract_catalog_generated_date(markdown)


# ---------------------------------------------------------------------------
# extract_vendor_section
# ---------------------------------------------------------------------------

class TestExtractVendorSection:
    def test_finds_correct_section_among_multiple_vendors(self):
        markdown = build_pricing_markdown([
            ("github-actions", WELL_FORMED_TABLE),
            ("circleci", WELL_FORMED_TABLE),
        ])
        section = ccvc.extract_vendor_section(markdown, "circleci")
        assert "### Verified rate table" in section
        # Should not bleed into the other vendor's section.
        assert "## github-actions" not in section

    def test_raises_when_vendor_not_present(self):
        markdown = build_pricing_markdown([("github-actions", WELL_FORMED_TABLE)])
        with pytest.raises(ccvc.PricingDataParseError):
            ccvc.extract_vendor_section(markdown, "no-such-vendor")


# ---------------------------------------------------------------------------
# extract_verified_rate_table
# ---------------------------------------------------------------------------

class TestExtractVerifiedRateTable:
    def test_parses_well_formed_table(self):
        markdown = build_pricing_markdown([("github-actions", WELL_FORMED_TABLE)])
        section = ccvc.extract_vendor_section(markdown, "github-actions")
        rate_table = ccvc.extract_verified_rate_table(section, "github-actions")
        assert rate_table == {"linux-x64-default": 0.006, "windows-x64": 0.016}

    def test_raises_on_unfilled_todo_placeholder(self):
        markdown = build_pricing_markdown([("github-actions", TODO_PLACEHOLDER_TABLE)])
        section = ccvc.extract_vendor_section(markdown, "github-actions")
        with pytest.raises(ccvc.PricingDataParseError):
            ccvc.extract_verified_rate_table(section, "github-actions")

    def test_raises_on_malformed_row_wrong_column_count(self):
        markdown = build_pricing_markdown([("github-actions", MALFORMED_ROW_TABLE)])
        section = ccvc.extract_vendor_section(markdown, "github-actions")
        with pytest.raises(ccvc.PricingDataParseError):
            ccvc.extract_verified_rate_table(section, "github-actions")

    def test_raises_on_non_numeric_rate(self):
        markdown = build_pricing_markdown([("github-actions", NON_NUMERIC_RATE_TABLE)])
        section = ccvc.extract_vendor_section(markdown, "github-actions")
        with pytest.raises(ccvc.PricingDataParseError):
            ccvc.extract_verified_rate_table(section, "github-actions")

    def test_raises_when_heading_entirely_missing(self):
        markdown = build_pricing_markdown([("github-actions", None)])
        section = ccvc.extract_vendor_section(markdown, "github-actions")
        with pytest.raises(ccvc.PricingDataParseError):
            ccvc.extract_verified_rate_table(section, "github-actions")


# ---------------------------------------------------------------------------
# load_verified_rate_table (file-reading integration)
# ---------------------------------------------------------------------------

class TestLoadVerifiedRateTable:
    def test_reads_rate_table_and_generated_date_from_file(self, tmp_path):
        markdown = build_pricing_markdown([("github-actions", WELL_FORMED_TABLE)])
        path = tmp_path / "pricing-data.md"
        path.write_text(markdown)

        rate_table, generated_date = ccvc.load_verified_rate_table(str(path), "github-actions")

        assert rate_table == {"linux-x64-default": 0.006, "windows-x64": 0.016}
        assert generated_date == "2026-07-15"

    def test_raises_when_vendor_missing_from_file(self, tmp_path):
        markdown = build_pricing_markdown([("github-actions", WELL_FORMED_TABLE)])
        path = tmp_path / "pricing-data.md"
        path.write_text(markdown)

        with pytest.raises(ccvc.PricingDataParseError):
            ccvc.load_verified_rate_table(str(path), "circleci")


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

        line_items, total_monthly_cost = ccvc.compute_current_vendor_cost(
            usage_profile, rate_table, "github-actions"
        )

        by_class = {item["runner_class"]: item for item in line_items}
        assert by_class["linux-x64-default"]["monthly_cost"] == pytest.approx(6.0)
        assert by_class["windows-x64"]["monthly_cost"] == pytest.approx(3.2)
        assert total_monthly_cost == pytest.approx(9.2)

    def test_line_items_sorted_by_runner_class(self):
        usage_profile = {
            "per_class_minutes_monthly": {
                "windows-x64": 10.0,
                "linux-x64-default": 10.0,
                "macos": 10.0,
            }
        }
        rate_table = {"windows-x64": 0.016, "linux-x64-default": 0.006, "macos": 0.08}

        line_items, _ = ccvc.compute_current_vendor_cost(usage_profile, rate_table, "github-actions")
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

    def test_missing_rate_error_carries_multiple_missing_class_names(self):
        usage_profile = {
            "per_class_minutes_monthly": {
                "windows-arm64": 50.0,
                "macos-4-core": 20.0,
            }
        }
        rate_table = {}

        with pytest.raises(ccvc.MissingRateForRunnerClassError) as excinfo:
            ccvc.compute_current_vendor_cost(usage_profile, rate_table, "github-actions")

        assert excinfo.value.missing_classes == {"windows-arm64", "macos-4-core"}
        assert "windows-arm64" in str(excinfo.value)
        assert "macos-4-core" in str(excinfo.value)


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
            self._usage_profile(), line_items, 0.6, "github-actions", "2026-07-15"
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
            self._usage_profile(), line_items, 1.6, "github-actions", "2026-07-15"
        )
        assert ccvc.ASSUMED_LINUX_X64_DEFAULT_RATE_NOTE not in report

    def test_low_confidence_warning_present_when_true(self):
        report = ccvc.render_cost_report(
            self._usage_profile(low_confidence=True), [], 0.0, "github-actions", "2026-07-15"
        )
        assert "Low confidence" in report

    def test_low_confidence_warning_absent_when_false(self):
        report = ccvc.render_cost_report(
            self._usage_profile(low_confidence=False), [], 0.0, "github-actions", "2026-07-15"
        )
        assert "Low confidence" not in report

    def test_header_contains_catalog_date_and_vendor_name(self):
        report = ccvc.render_cost_report(
            self._usage_profile(), [], 0.0, "github-actions", "2026-07-15"
        )
        assert "2026-07-15" in report
        assert "Vendor: github-actions" in report
        assert "acme/widgets" in report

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
            self._usage_profile(), line_items, 7.407, "github-actions", "2026-07-15"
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
    def _write_usage_profile(self, tmp_path, **overrides):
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
        path = tmp_path / "usage-profile.json"
        path.write_text(json.dumps(profile))
        return path

    def _write_pricing_data(self, tmp_path, vendors=None):
        if vendors is None:
            vendors = [("github-actions", WELL_FORMED_TABLE)]
        markdown = build_pricing_markdown(vendors)
        path = tmp_path / "pricing-data.md"
        path.write_text(markdown)
        return path

    def test_writes_report_file_and_prints_it(self, tmp_path, capsys):
        usage_path = self._write_usage_profile(tmp_path)
        pricing_path = self._write_pricing_data(tmp_path)
        output_path = tmp_path / "ci-cost-report.md"

        ccvc.main([
            str(usage_path),
            "--pricing-data", str(pricing_path),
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
        pricing_path = self._write_pricing_data(tmp_path)
        output_path = tmp_path / "ci-cost-report.md"

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(tmp_path / "does-not-exist.json"),
                "--pricing-data", str(pricing_path),
                "--vendor", "github-actions",
                "--output", str(output_path),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err
        assert not output_path.exists()

    def test_missing_pricing_data_file_exits_cleanly(self, tmp_path, capsys):
        usage_path = self._write_usage_profile(tmp_path)
        output_path = tmp_path / "ci-cost-report.md"

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(usage_path),
                "--pricing-data", str(tmp_path / "does-not-exist.md"),
                "--vendor", "github-actions",
                "--output", str(output_path),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err

    def test_vendor_not_found_exits_cleanly(self, tmp_path, capsys):
        usage_path = self._write_usage_profile(tmp_path)
        pricing_path = self._write_pricing_data(tmp_path)
        output_path = tmp_path / "ci-cost-report.md"

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(usage_path),
                "--pricing-data", str(pricing_path),
                "--vendor", "no-such-vendor",
                "--output", str(output_path),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err

    def test_unfilled_todo_rate_table_exits_cleanly(self, tmp_path, capsys):
        usage_path = self._write_usage_profile(tmp_path)
        pricing_path = self._write_pricing_data(
            tmp_path, vendors=[("github-actions", TODO_PLACEHOLDER_TABLE)]
        )
        output_path = tmp_path / "ci-cost-report.md"

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(usage_path),
                "--pricing-data", str(pricing_path),
                "--vendor", "github-actions",
                "--output", str(output_path),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err

    def test_missing_rate_for_runner_class_exits_cleanly(self, tmp_path, capsys):
        usage_path = self._write_usage_profile(
            tmp_path,
            per_class_minutes_monthly={"windows-arm64": 300.0},
        )
        pricing_path = self._write_pricing_data(tmp_path)  # only has linux-x64-default, windows-x64
        output_path = tmp_path / "ci-cost-report.md"

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(usage_path),
                "--pricing-data", str(pricing_path),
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
        usage_path = self._write_usage_profile(tmp_path)
        pricing_path = self._write_pricing_data(tmp_path)
        output_path = tmp_path / "reports" / "nested" / "ci-cost-report.md"

        ccvc.main([
            str(usage_path),
            "--pricing-data", str(pricing_path),
            "--vendor", "github-actions",
            "--output", str(output_path),
        ])

        assert output_path.exists()


# ---------------------------------------------------------------------------
# Regression checks for the Opus-review bug fixes (missing usage-profile
# fields, non-finite/negative rates, output-write failures, missing table
# separator row, unrelated later table merging, four-hash heading collision,
# sub-cent line-item rounding).
# ---------------------------------------------------------------------------

class TestBugFixRegressions:
    def _write_usage_profile(self, tmp_path, **overrides):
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
        path = tmp_path / "usage-profile.json"
        path.write_text(json.dumps(profile))
        return path

    def _write_pricing_data(self, tmp_path, vendors=None):
        if vendors is None:
            vendors = [("github-actions", WELL_FORMED_TABLE)]
        markdown = build_pricing_markdown(vendors)
        path = tmp_path / "pricing-data.md"
        path.write_text(markdown)
        return path

    # Finding 1: wrong-shape usage profile JSON must fail cleanly, not traceback.
    def test_finding1_usage_profile_missing_required_field_raises_clean_error(self):
        with pytest.raises(ccvc.UsageProfileParseError, match="per_class_minutes_monthly"):
            ccvc.validate_usage_profile({"owner": "acme", "repo": "widgets"})

    def test_finding1_main_exits_cleanly_on_malformed_usage_profile(self, tmp_path, capsys):
        usage_path = tmp_path / "usage-profile.json"
        usage_path.write_text(json.dumps({"owner": "acme", "repo": "widgets"}))
        pricing_path = self._write_pricing_data(tmp_path)

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(usage_path),
                "--pricing-data", str(pricing_path),
                "--vendor", "github-actions",
                "--output", str(tmp_path / "report.md"),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err

    # Finding 2: nan/inf/negative rates must be rejected, not silently rendered.
    @pytest.mark.parametrize("bad_rate", ["nan", "inf", "-inf", "-0.5"])
    def test_finding2_non_finite_or_negative_rate_rejected(self, bad_rate):
        table = [
            "| Runner class | Rate ($/min) |",
            "| --- | --- |",
            f"| linux-x64-default | {bad_rate} |",
        ]
        with pytest.raises(ccvc.PricingDataParseError):
            ccvc.extract_verified_rate_table("\n".join(["### Verified rate table", ""] + table), "github-actions")

    # Finding 3: output-write failures must exit cleanly, not traceback.
    def test_finding3_compute_cost_output_write_failure_exits_cleanly(self, tmp_path, capsys):
        usage_path = self._write_usage_profile(tmp_path)
        pricing_path = self._write_pricing_data(tmp_path)
        bad_output = tmp_path / "not-a-dir" / "report.md"
        (tmp_path / "not-a-dir").write_text("i am a file, not a directory")

        with pytest.raises(SystemExit) as excinfo:
            ccvc.main([
                str(usage_path),
                "--pricing-data", str(pricing_path),
                "--vendor", "github-actions",
                "--output", str(bad_output),
            ])

        assert excinfo.value.code == 1
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
        assert "ci-cost:" in captured.err

    # Finding 4: a rate table missing its separator row must error, not
    # silently drop the first real data row.
    def test_finding4_missing_separator_row_raises_instead_of_dropping_a_row(self):
        table = [
            "| Runner class | Rate ($/min) |",
            "| linux-x64-default | 0.006 |",
            "| windows-x64 | 0.010 |",
        ]
        with pytest.raises(ccvc.PricingDataParseError, match="separator"):
            ccvc.extract_verified_rate_table("\n".join(["### Verified rate table", ""] + table), "github-actions")

    # Finding 5: a second, unrelated pipe-table later in the same section must
    # not get merged into the rate table; a duplicated heading must error.
    def test_finding5_unrelated_later_table_not_merged_in(self):
        section = "\n".join([
            "### Verified rate table",
            "",
            "| Runner class | Rate ($/min) |",
            "| --- | --- |",
            "| linux-x64-default | 0.006 |",
            "",
            "Some unrelated prose with its own table below:",
            "",
            "| Foo | Bar |",
            "| --- | --- |",
            "| baz | qux |",
        ])
        rate_table = ccvc.extract_verified_rate_table(section, "github-actions")
        assert rate_table == {"linux-x64-default": 0.006}

    def test_finding5_duplicate_heading_raises(self):
        section = "\n".join([
            "### Verified rate table",
            "",
            "| Runner class | Rate ($/min) |",
            "| --- | --- |",
            "| linux-x64-default | 0.006 |",
            "",
            "### Verified rate table",
            "",
            "| Runner class | Rate ($/min) |",
            "| --- | --- |",
            "| windows-x64 | 0.010 |",
        ])
        with pytest.raises(ccvc.PricingDataParseError, match="2 'Verified rate table' headings"):
            ccvc.extract_verified_rate_table(section, "github-actions")

    # Finding 6: a four-hash heading must not accidentally match the
    # three-hash "### Verified rate table" pattern.
    def test_finding6_four_hash_heading_does_not_match(self):
        section = "\n".join([
            "#### Verified rate table",
            "",
            "| Runner class | Rate ($/min) |",
            "| --- | --- |",
            "| linux-x64-default | 0.006 |",
        ])
        with pytest.raises(ccvc.PricingDataParseError, match="No 'Verified rate table' section"):
            ccvc.extract_verified_rate_table(section, "github-actions")

    # Finding 7: sub-cent line-item costs must be visible, not rounded to $0.00.
    def test_finding7_subcent_line_item_cost_is_not_rounded_to_zero(self):
        usage_profile = {"owner": "acme", "repo": "widgets", "low_confidence": False}
        line_items = [{
            "runner_class": "linux-x64-default",
            "monthly_minutes": 0.4,
            "rate_per_minute": 0.002,
            "monthly_cost": 0.0008,
        }]
        report = ccvc.render_cost_report(usage_profile, line_items, 0.0008, "github-actions", "2026-08-02")
        assert "$0.00 |" not in report
        assert "$0.0008" in report
