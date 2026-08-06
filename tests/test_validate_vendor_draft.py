import copy
import json

import pytest

import validate_vendor_draft as vvd


# ---------------------------------------------------------------------------
# Fixture helpers
#
# The multi-class fixtures matter: with a single runner class there is no
# sibling name for a prefix-matching bug to hide behind, and 'macos' is a
# prefix of 'macos-12-core'.
# ---------------------------------------------------------------------------

def build_evidence(confidence="high"):
    return {
        "source_quote": "Docker medium (2 vCPU, 4GB): 10 credits/min",
        "reasoning": "2 vCPU matches the default GitHub Linux x64 runner.",
        "confidence": confidence,
    }


def build_credit_draft():
    return {
        "vendor": "circleci",
        "drafted_at": "2026-08-03",
        "baseline_vendor": "github-actions",
        "proposed_entry": {
            "pricing_model": "credit_based",
            "plan_tier": "Performance (pay-as-you-go)",
            "source_url": "https://example.com/pricing",
            "snapshot_date": "2026-08-03",
            "base_monthly_cost": 0,
            "credits_per_minute": {"linux-x64-default": 10},
            "usd_per_credit": 0.0006,
            "runner_class_equivalents": {"linux-x64-default": "docker/medium"},
        },
        "evidence": {
            "linux-x64-default": build_evidence(),
            "base_monthly_cost": build_evidence(),
        },
        "needs_verification": [],
    }


def build_multi_class_draft():
    return {
        "vendor": "circleci",
        "drafted_at": "2026-08-03",
        "baseline_vendor": "github-actions",
        "proposed_entry": {
            "pricing_model": "credit_based",
            "plan_tier": "Performance (pay-as-you-go)",
            "source_url": "https://example.com/pricing",
            "snapshot_date": "2026-08-03",
            "base_monthly_cost": 0,
            "credits_per_minute": {
                "linux-x64-default": 10,
                "linux-x64-4-core": 20,
                "macos": 50,
                "macos-12-core": 100,
            },
            "usd_per_credit": 0.0006,
            "runner_class_equivalents": {
                "linux-x64-default": "docker/medium",
                "linux-x64-4-core": "docker/large",
                "macos": "macos.m2.medium",
                "macos-12-core": "macos.m2pro.large",
            },
        },
        "evidence": {
            "linux-x64-default": build_evidence(),
            "linux-x64-4-core": build_evidence(),
            "macos": build_evidence(),
            "macos-12-core": build_evidence(),
            "base_monthly_cost": build_evidence(),
        },
        "needs_verification": [],
    }


def build_per_minute_draft():
    return {
        "vendor": "gitlab-ci",
        "drafted_at": "2026-08-03",
        "baseline_vendor": "github-actions",
        "proposed_entry": {
            "pricing_model": "per_minute_by_runner_class",
            "plan_tier": "Premium (pay-as-you-go)",
            "source_url": "https://example.com/pricing",
            "snapshot_date": "2026-08-03",
            "base_monthly_cost": 0,
            "rates": {"linux-x64-default": 0.008},
            "runner_class_equivalents": {"linux-x64-default": "saas-linux-small-amd64"},
        },
        "evidence": {
            "linux-x64-default": build_evidence(),
            "base_monthly_cost": build_evidence(),
        },
        "needs_verification": [],
    }


def build_self_hosted_draft():
    return {
        "vendor": "self-hosted-aws",
        "drafted_at": "2026-08-03",
        "baseline_vendor": "github-actions",
        "proposed_entry": {
            "pricing_model": "self_hosted_compute_estimate",
            "plan_tier": "EC2 on-demand",
            "source_url": "https://example.com/ec2-pricing",
            "snapshot_date": "2026-08-03",
            "base_monthly_cost": 0,
            "rates": {"linux-x64-default": 0.0016},
            "runner_class_equivalents": {"linux-x64-default": "c6i.large"},
        },
        "evidence": {
            "linux-x64-default": build_evidence(),
            "base_monthly_cost": build_evidence(),
        },
        "needs_verification": [],
    }


def write_draft(tmp_path, draft, name="draft.json"):
    path = tmp_path / name
    path.write_text(json.dumps(draft))
    return str(path)


# ---------------------------------------------------------------------------
# Happy paths
# ---------------------------------------------------------------------------

class TestValidDrafts:
    @pytest.mark.parametrize(
        "build",
        [build_credit_draft, build_per_minute_draft, build_self_hosted_draft, build_multi_class_draft],
    )
    def test_draft_is_valid(self, build):
        vvd.validate_vendor_draft(build(), "draft.json")

    def test_load_vendor_draft_returns_the_draft(self, tmp_path):
        path = write_draft(tmp_path, build_credit_draft())

        draft = vvd.load_vendor_draft(path)

        assert draft["vendor"] == "circleci"


# ---------------------------------------------------------------------------
# File and shape errors
# ---------------------------------------------------------------------------

class TestFileAndShape:
    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(vvd.VendorDraftError, match="not found"):
            vvd.load_vendor_draft(str(tmp_path / "nope.json"))

    def test_malformed_json_raises(self, tmp_path):
        path = tmp_path / "bad.json"
        path.write_text("{ not json")

        with pytest.raises(vvd.VendorDraftError, match="not valid JSON"):
            vvd.load_vendor_draft(str(path))

    def test_draft_not_an_object_raises(self):
        with pytest.raises(vvd.VendorDraftError, match="must be a JSON object"):
            vvd.validate_vendor_draft(["not", "a", "dict"], "draft.json")

    @pytest.mark.parametrize("field", list(vvd.REQUIRED_DRAFT_FIELDS))
    def test_missing_required_field_raises(self, field):
        draft = build_credit_draft()
        del draft[field]

        with pytest.raises(vvd.VendorDraftError, match="missing required field"):
            vvd.validate_vendor_draft(draft, "draft.json")

    @pytest.mark.parametrize("field", list(vvd.REQUIRED_DRAFT_STRING_FIELDS))
    @pytest.mark.parametrize("bad_value", ["", "   ", 42, None, {"x": 1}])
    def test_string_field_must_be_non_empty_string(self, field, bad_value):
        draft = build_credit_draft()
        draft[field] = bad_value

        with pytest.raises(vvd.VendorDraftError, match=field):
            vvd.validate_vendor_draft(draft, "draft.json")


# ---------------------------------------------------------------------------
# The proposed entry is checked with the real catalog validator, so a draft
# that passes here cannot fail once pasted into pricing-catalog.json.
# ---------------------------------------------------------------------------

class TestProposedEntryUsesRealCatalogValidation:
    def test_invalid_pricing_model_is_rejected(self):
        draft = build_credit_draft()
        draft["proposed_entry"]["pricing_model"] = "vibes_based"

        with pytest.raises(vvd.VendorDraftError, match="not a valid catalog entry"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_seat_based_pricing_model_is_rejected(self):
        draft = build_credit_draft()
        draft["proposed_entry"]["pricing_model"] = "per_active_user_flat_plus_usage"

        with pytest.raises(vvd.VendorDraftError, match="not a valid catalog entry"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_credit_entry_without_usd_per_credit_is_rejected(self):
        draft = build_credit_draft()
        del draft["proposed_entry"]["usd_per_credit"]

        with pytest.raises(vvd.VendorDraftError, match="usd_per_credit"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_negative_rate_is_rejected(self):
        draft = build_per_minute_draft()
        draft["proposed_entry"]["rates"]["linux-x64-default"] = -0.01

        with pytest.raises(vvd.VendorDraftError, match="not a valid catalog entry"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_priced_class_missing_from_equivalents_is_rejected(self):
        draft = build_credit_draft()
        draft["proposed_entry"]["credits_per_minute"]["macos"] = 50
        draft["evidence"]["macos"] = build_evidence()

        with pytest.raises(vvd.VendorDraftError, match="not a valid catalog entry"):
            vvd.validate_vendor_draft(draft, "draft.json")


# ---------------------------------------------------------------------------
# Runner class vocabulary
# ---------------------------------------------------------------------------

class TestRunnerClassVocabulary:
    @pytest.mark.parametrize(
        "bad_class",
        [
            "linux-x64-4core",   # missing hyphen
            "linux-x64",         # default Linux x64 is 'linux-x64-default'
            "ubuntu-latest",     # a label, not a class name
            "Linux-X64-Default",
            "docker/medium",     # the vendor's own name, not ci-cost's
        ],
    )
    def test_unknown_runner_class_is_rejected(self, bad_class):
        draft = build_credit_draft()
        draft["proposed_entry"]["credits_per_minute"] = {bad_class: 10}
        draft["proposed_entry"]["runner_class_equivalents"] = {bad_class: "docker/medium"}
        draft["evidence"] = {bad_class: build_evidence()}

        with pytest.raises(vvd.VendorDraftError, match="classify_runner_labels"):
            vvd.validate_vendor_draft(draft, "draft.json")

    @pytest.mark.parametrize(
        "good_class",
        ["linux-x64-default", "linux-arm64", "windows-x64", "windows-arm64", "macos", "macos-12-core", "linux-x64-64-core"],
    )
    def test_known_runner_classes_are_accepted(self, good_class):
        draft = build_credit_draft()
        draft["proposed_entry"]["credits_per_minute"] = {good_class: 10}
        draft["proposed_entry"]["runner_class_equivalents"] = {good_class: "docker/medium"}
        draft["evidence"] = {
            good_class: build_evidence(),
            "base_monthly_cost": build_evidence(),
        }

        vvd.validate_vendor_draft(draft, "draft.json")

    # A typo inside a null mapping would wrongly exclude nothing at all, and
    # the class it was meant to exclude would fail loudly at audit time.
    def test_unknown_runner_class_in_a_null_mapping_is_rejected(self):
        draft = build_credit_draft()
        draft["proposed_entry"]["runner_class_equivalents"]["mac-os"] = None
        draft["evidence"]["mac-os"] = build_evidence()

        with pytest.raises(vvd.VendorDraftError, match="classify_runner_labels"):
            vvd.validate_vendor_draft(draft, "draft.json")


# ---------------------------------------------------------------------------
# Evidence — an unsourced claim makes a draft more expensive to verify than
# to redo.
# ---------------------------------------------------------------------------

class TestEvidence:
    def test_priced_class_without_evidence_is_rejected(self):
        draft = build_credit_draft()
        draft["proposed_entry"]["credits_per_minute"]["macos"] = 50
        draft["proposed_entry"]["runner_class_equivalents"]["macos"] = "macos.m2.medium"

        with pytest.raises(vvd.VendorDraftError, match="no entry in 'evidence'"):
            vvd.validate_vendor_draft(draft, "draft.json")

    # Marking a class unavailable removes its minutes from the vendor's
    # total. That claim needs a source quote as much as a rate does.
    def test_unavailable_class_without_evidence_is_rejected(self):
        draft = build_credit_draft()
        draft["proposed_entry"]["runner_class_equivalents"]["macos"] = None

        with pytest.raises(vvd.VendorDraftError, match="no entry in 'evidence'"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_unavailable_class_with_evidence_is_accepted(self):
        draft = build_credit_draft()
        draft["proposed_entry"]["runner_class_equivalents"]["macos"] = None
        draft["evidence"]["macos"] = {
            "source_quote": "Resource classes: docker, arm. No macOS tier listed.",
            "reasoning": "The pricing page has no macOS section at all.",
            "confidence": "high",
        }

        vvd.validate_vendor_draft(draft, "draft.json")

    def test_evidence_for_an_unrelated_class_is_rejected(self):
        draft = build_credit_draft()
        draft["evidence"]["windows-x64"] = build_evidence()

        with pytest.raises(vvd.VendorDraftError, match="neither priced nor marked unavailable"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_evidence_not_a_dict_is_rejected(self):
        draft = build_credit_draft()
        draft["evidence"] = ["a quote"]

        with pytest.raises(vvd.VendorDraftError, match="'evidence' must be a JSON object"):
            vvd.validate_vendor_draft(draft, "draft.json")

    @pytest.mark.parametrize("field", list(vvd.REQUIRED_EVIDENCE_FIELDS))
    def test_evidence_entry_missing_field_is_rejected(self, field):
        draft = build_credit_draft()
        del draft["evidence"]["linux-x64-default"][field]

        with pytest.raises(vvd.VendorDraftError, match=f"missing '{field}'"):
            vvd.validate_vendor_draft(draft, "draft.json")

    @pytest.mark.parametrize("field", list(vvd.REQUIRED_EVIDENCE_FIELDS))
    @pytest.mark.parametrize("bad_value", ["", "   ", None, 42])
    def test_evidence_entry_empty_field_is_rejected(self, field, bad_value):
        draft = build_credit_draft()
        draft["evidence"]["linux-x64-default"][field] = bad_value

        with pytest.raises(vvd.VendorDraftError, match=field):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_unknown_confidence_value_is_rejected(self):
        draft = build_credit_draft()
        draft["evidence"]["linux-x64-default"]["confidence"] = "pretty sure"

        with pytest.raises(vvd.VendorDraftError, match="Must be one of"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_evidence_entry_not_a_dict_is_rejected(self):
        draft = build_credit_draft()
        draft["evidence"]["linux-x64-default"] = "10 credits/min"

        with pytest.raises(vvd.VendorDraftError, match="must be a JSON object"):
            vvd.validate_vendor_draft(draft, "draft.json")


# ---------------------------------------------------------------------------
# Uncertainty must be declared. This is the rule that makes the maintainer's
# hand-check possible: an uncertain row that looks confident reads exactly
# like a verified one.
# ---------------------------------------------------------------------------

class TestUncertaintyMustBeDeclared:
    @pytest.mark.parametrize("confidence", list(vvd.UNSURE_CONFIDENCE))
    def test_unsure_class_not_flagged_is_rejected(self, confidence):
        draft = build_credit_draft()
        draft["evidence"]["linux-x64-default"]["confidence"] = confidence

        with pytest.raises(vvd.VendorDraftError, match="not named in 'needs_verification'"):
            vvd.validate_vendor_draft(draft, "draft.json")

    @pytest.mark.parametrize("confidence", list(vvd.UNSURE_CONFIDENCE))
    def test_unsure_class_named_in_needs_verification_passes(self, confidence):
        draft = build_credit_draft()
        draft["evidence"]["linux-x64-default"]["confidence"] = confidence
        draft["needs_verification"] = [
            {"runner_class": "linux-x64-default", "issue": "docker/medium has 4GB vs GitHub's 7GB."}
        ]

        vvd.validate_vendor_draft(draft, "draft.json")

    # The bug a substring check would hide: 'macos' is a prefix of
    # 'macos-12-core', so flagging one must not discharge the other.
    def test_flagging_a_longer_sibling_class_does_not_discharge_the_shorter(self):
        draft = build_multi_class_draft()
        draft["evidence"]["macos"]["confidence"] = "low"
        draft["needs_verification"] = [
            {"runner_class": "macos-12-core", "issue": "Guessed the 12-core equivalent."}
        ]

        with pytest.raises(vvd.VendorDraftError, match="'macos'"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_flagging_a_shorter_sibling_class_does_not_discharge_the_longer(self):
        draft = build_multi_class_draft()
        draft["evidence"]["macos-12-core"]["confidence"] = "medium"
        draft["needs_verification"] = [
            {"runner_class": "macos", "issue": "Unsure about the base macOS tier."}
        ]

        with pytest.raises(vvd.VendorDraftError, match="macos-12-core"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_each_unsure_class_needs_its_own_flag(self):
        draft = build_multi_class_draft()
        draft["evidence"]["macos"]["confidence"] = "low"
        draft["evidence"]["linux-x64-4-core"]["confidence"] = "low"
        draft["needs_verification"] = [
            {"runner_class": "macos", "issue": "Unsure."},
            {"runner_class": "linux-x64-4-core", "issue": "Also unsure."},
        ]

        vvd.validate_vendor_draft(draft, "draft.json")

    def test_high_confidence_needs_no_flag(self):
        vvd.validate_vendor_draft(build_multi_class_draft(), "draft.json")

    def test_needs_verification_not_a_list_is_rejected(self):
        draft = build_credit_draft()
        draft["needs_verification"] = "everything"

        with pytest.raises(vvd.VendorDraftError, match="must be a JSON array"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_needs_verification_item_must_be_an_object(self):
        draft = build_credit_draft()
        draft["needs_verification"] = ["linux-x64-default is uncertain"]

        with pytest.raises(vvd.VendorDraftError, match="must be a JSON object"):
            vvd.validate_vendor_draft(draft, "draft.json")

    @pytest.mark.parametrize("field", ["runner_class", "issue"])
    def test_needs_verification_item_missing_field_is_rejected(self, field):
        draft = build_credit_draft()
        item = {"runner_class": "linux-x64-default", "issue": "unsure"}
        del item[field]
        draft["needs_verification"] = [item]

        with pytest.raises(vvd.VendorDraftError, match=field):
            vvd.validate_vendor_draft(draft, "draft.json")

    @pytest.mark.parametrize("bad_value", ["", "   ", None, 42])
    def test_needs_verification_issue_must_be_non_empty(self, bad_value):
        draft = build_credit_draft()
        draft["needs_verification"] = [{"runner_class": "linux-x64-default", "issue": bad_value}]

        with pytest.raises(vvd.VendorDraftError, match="issue"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_needs_verification_naming_an_unknown_class_is_rejected(self):
        draft = build_credit_draft()
        draft["needs_verification"] = [{"runner_class": "macos", "issue": "unsure"}]

        with pytest.raises(vvd.VendorDraftError, match="no entry in 'evidence'"):
            vvd.validate_vendor_draft(draft, "draft.json")

    # A vendor-wide concern isn't tied to any one class.
    def test_null_runner_class_is_allowed_for_vendor_wide_concerns(self):
        draft = build_credit_draft()
        draft["needs_verification"] = [
            {"runner_class": None, "issue": "Pricing page may have a regional variant I didn't check."}
        ]

        vvd.validate_vendor_draft(draft, "draft.json")

    def test_vendor_wide_concern_does_not_discharge_a_class_flag(self):
        draft = build_credit_draft()
        draft["evidence"]["linux-x64-default"]["confidence"] = "low"
        draft["needs_verification"] = [{"runner_class": None, "issue": "Generally unsure about this page."}]

        with pytest.raises(vvd.VendorDraftError, match="not named in 'needs_verification'"):
            vvd.validate_vendor_draft(draft, "draft.json")


# ---------------------------------------------------------------------------
# Summary rendering
# ---------------------------------------------------------------------------

class TestRenderDraftSummary:
    def test_summary_includes_vendor_rates_and_confidence(self):
        summary = vvd.render_draft_summary(build_credit_draft())

        assert "circleci" in summary
        assert "credit_based" in summary
        assert "docker/medium" in summary

    def test_summary_row_binds_class_rate_and_native_name_together(self):
        summary = vvd.render_draft_summary(build_multi_class_draft())

        row = next(line for line in summary.splitlines() if line.startswith("macos-12-core"))
        assert "100" in row
        assert "macos.m2pro.large" in row

    def test_summary_shows_usd_per_credit_for_credit_vendors(self):
        summary = vvd.render_draft_summary(build_credit_draft())

        assert "usd_per_credit" in summary
        assert "0.0006" in summary

    def test_summary_omits_usd_per_credit_for_per_minute_vendors(self):
        summary = vvd.render_draft_summary(build_per_minute_draft())

        assert "usd_per_credit" not in summary

    def test_summary_lists_unavailable_classes(self):
        draft = build_credit_draft()
        draft["proposed_entry"]["runner_class_equivalents"]["macos"] = None
        draft["evidence"]["macos"] = build_evidence()

        summary = vvd.render_draft_summary(draft)

        unavailable_line = next(line for line in summary.splitlines() if line.strip().startswith("macos"))
        assert "confidence" in unavailable_line
        assert "Verified unavailable" in summary

    def test_summary_lists_needs_verification_with_its_class(self):
        draft = build_credit_draft()
        draft["evidence"]["linux-x64-default"]["confidence"] = "low"
        draft["needs_verification"] = [{"runner_class": "linux-x64-default", "issue": "RAM differs"}]

        summary = vvd.render_draft_summary(draft)

        assert "NEEDS VERIFICATION" in summary
        assert "linux-x64-default: RAM differs" in summary

    def test_summary_labels_vendor_wide_concerns(self):
        draft = build_credit_draft()
        draft["needs_verification"] = [{"runner_class": None, "issue": "Regional variant unchecked."}]

        summary = vvd.render_draft_summary(draft)

        assert "(vendor-wide): Regional variant unchecked." in summary

    # The summary is what the maintainer reads before transcribing, so it
    # must never present itself as a verified result.
    def test_summary_always_states_it_is_a_draft(self):
        summary = vvd.render_draft_summary(build_credit_draft())

        assert "draft" in summary.lower()
        assert "pricing-catalog.json" in summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

class TestMain:
    def test_main_prints_summary_for_a_valid_draft(self, tmp_path, capsys):
        path = write_draft(tmp_path, build_multi_class_draft())

        vvd.main([path])

        out = capsys.readouterr().out
        assert "circleci" in out
        assert "macos.m2pro.large" in out
        assert "This is a draft" in out

    def test_main_exits_nonzero_on_an_invalid_draft(self, tmp_path, capsys):
        draft = build_credit_draft()
        del draft["evidence"]["linux-x64-default"]["source_quote"]
        path = write_draft(tmp_path, draft)

        with pytest.raises(SystemExit) as excinfo:
            vvd.main([path])

        assert excinfo.value.code == 1
        assert "ci-cost:" in capsys.readouterr().err

    def test_main_exits_nonzero_on_a_missing_file(self, tmp_path):
        with pytest.raises(SystemExit) as excinfo:
            vvd.main([str(tmp_path / "nope.json")])

        assert excinfo.value.code == 1


# ---------------------------------------------------------------------------
# Validation must not mutate the draft it was handed.
# ---------------------------------------------------------------------------

def test_validation_does_not_mutate_the_draft():
    draft = build_multi_class_draft()
    before = copy.deepcopy(draft)

    vvd.validate_vendor_draft(draft, "draft.json")

    assert draft == before


# ---------------------------------------------------------------------------
# The fixed monthly fee is a sourced claim, like every rate
# ---------------------------------------------------------------------------

class TestBaseMonthlyCostEvidence:
    def test_draft_without_fee_evidence_is_rejected(self):
        draft = build_per_minute_draft()
        del draft["evidence"]["base_monthly_cost"]

        with pytest.raises(vvd.VendorDraftError, match="base_monthly_cost"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_draft_missing_the_fee_entirely_is_rejected(self):
        draft = build_per_minute_draft()
        del draft["proposed_entry"]["base_monthly_cost"]

        with pytest.raises(vvd.VendorDraftError, match="base_monthly_cost"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_unpriceable_fee_needs_a_note(self):
        draft = build_per_minute_draft()
        draft["proposed_entry"]["base_monthly_cost"] = None

        with pytest.raises(vvd.VendorDraftError, match="base_cost_note"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_unpriceable_fee_with_a_note_is_accepted(self):
        draft = build_per_minute_draft()
        draft["proposed_entry"]["base_monthly_cost"] = None
        draft["proposed_entry"]["base_cost_note"] = "Annual license from EUR 300/yr."

        vvd.validate_vendor_draft(draft, "draft.json")

    # An unsure fee claim is exactly as dangerous as an unsure rate, so it
    # falls under the same must-be-flagged rule.
    def test_low_confidence_fee_must_be_named_in_needs_verification(self):
        draft = build_per_minute_draft()
        draft["evidence"]["base_monthly_cost"] = build_evidence(confidence="low")

        with pytest.raises(vvd.VendorDraftError, match="base_monthly_cost"):
            vvd.validate_vendor_draft(draft, "draft.json")

    def test_low_confidence_fee_flagged_in_needs_verification_passes(self):
        draft = build_per_minute_draft()
        draft["evidence"]["base_monthly_cost"] = build_evidence(confidence="low")
        draft["needs_verification"] = [
            {"runner_class": "base_monthly_cost", "issue": "No platform-fee line on the page."}
        ]

        vvd.validate_vendor_draft(draft, "draft.json")

    def test_summary_shows_a_verified_zero_fee_rather_than_staying_silent(self):
        summary = vvd.render_draft_summary(build_per_minute_draft())

        assert "Fixed monthly fee: none — verified $0" in summary

    def test_summary_shows_a_positive_fee(self):
        draft = build_per_minute_draft()
        draft["proposed_entry"]["base_monthly_cost"] = 20.0

        assert "Fixed monthly fee: $20.0/mo" in vvd.render_draft_summary(draft)

    def test_summary_calls_out_an_unpriceable_fee(self):
        draft = build_per_minute_draft()
        draft["proposed_entry"]["base_monthly_cost"] = None
        draft["proposed_entry"]["base_cost_note"] = "Annual license from EUR 300/yr."

        summary = vvd.render_draft_summary(draft)

        assert "UNPRICEABLE" in summary
        assert "cannot be presented as cheapest" in summary
