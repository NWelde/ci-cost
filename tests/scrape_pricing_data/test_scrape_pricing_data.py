import json
import os
import urllib.error

import pytest

import scrape_pricing_data as spd


# ---------------------------------------------------------------------------
# load_vendor_list
# ---------------------------------------------------------------------------

class TestLoadVendorList:
    def test_loads_json_list_from_path(self, tmp_path):
        vendor_file = tmp_path / "vendors.json"
        vendor_file.write_text(json.dumps([{"name": "acme-ci", "url": "https://example.com/pricing"}]))
        vendors = spd.load_vendor_list(str(vendor_file))
        assert vendors == [{"name": "acme-ci", "url": "https://example.com/pricing"}]

    def test_loads_real_pricing_vendors_file(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        path = os.path.join(repo_root, "maintainers", "ci-cost", "scripts", "pricing_vendors.json")
        vendors = spd.load_vendor_list(path)
        assert isinstance(vendors, list)
        assert any(v["name"] == "github-actions" for v in vendors)

    def test_missing_file_raises_vendor_list_error(self, tmp_path):
        with pytest.raises(spd.VendorListError) as excinfo:
            spd.load_vendor_list(str(tmp_path / "nope.json"))
        assert "not found" in str(excinfo.value)

    def test_malformed_json_raises_vendor_list_error(self, tmp_path):
        vendor_file = tmp_path / "vendors.json"
        vendor_file.write_text("{not json")
        with pytest.raises(spd.VendorListError) as excinfo:
            spd.load_vendor_list(str(vendor_file))
        assert "not valid JSON" in str(excinfo.value)

    def test_json_object_instead_of_list_raises_vendor_list_error(self, tmp_path):
        vendor_file = tmp_path / "vendors.json"
        vendor_file.write_text(json.dumps({"name": "acme-ci", "url": "https://example.com"}))
        with pytest.raises(spd.VendorListError) as excinfo:
            spd.load_vendor_list(str(vendor_file))
        assert "JSON array" in str(excinfo.value)

    def test_non_dict_entry_raises_vendor_list_error(self, tmp_path):
        vendor_file = tmp_path / "vendors.json"
        vendor_file.write_text(json.dumps(["acme-ci"]))
        with pytest.raises(spd.VendorListError) as excinfo:
            spd.load_vendor_list(str(vendor_file))
        assert "entry 0" in str(excinfo.value)

    def test_entry_missing_url_raises_vendor_list_error(self, tmp_path):
        vendor_file = tmp_path / "vendors.json"
        vendor_file.write_text(json.dumps([{"name": "acme-ci"}]))
        with pytest.raises(spd.VendorListError) as excinfo:
            spd.load_vendor_list(str(vendor_file))
        assert "url" in str(excinfo.value)

    def test_entry_missing_name_raises_vendor_list_error(self, tmp_path):
        vendor_file = tmp_path / "vendors.json"
        vendor_file.write_text(json.dumps([{"url": "https://example.com"}]))
        with pytest.raises(spd.VendorListError) as excinfo:
            spd.load_vendor_list(str(vendor_file))
        assert "name" in str(excinfo.value)


# ---------------------------------------------------------------------------
# truncate_scraped_markdown
# ---------------------------------------------------------------------------

class TestTruncateScrapedMarkdown:
    def test_short_markdown_is_returned_unchanged(self):
        assert spd.truncate_scraped_markdown("short text") == "short text"

    def test_exactly_at_limit_is_not_marked_truncated(self):
        markdown = "x" * spd.MAX_SCRAPED_TEXT_CHARS
        assert spd.truncate_scraped_markdown(markdown) == markdown

    def test_over_limit_appends_marker_with_omitted_count(self):
        markdown = "x" * (spd.MAX_SCRAPED_TEXT_CHARS + 250)
        truncated = spd.truncate_scraped_markdown(markdown)
        assert truncated.startswith("x" * spd.MAX_SCRAPED_TEXT_CHARS)
        assert "truncated" in truncated
        assert "250 characters omitted" in truncated


# ---------------------------------------------------------------------------
# render_vendor_section
# ---------------------------------------------------------------------------

class TestRenderVendorSection:
    def test_ok_status_includes_scraped_text_and_todo_marker(self):
        result = {
            "name": "github-actions",
            "url": "https://example.com/actions-pricing",
            "scraped_at": "2026-08-02",
            "status": "ok",
            "scraped_text": "Actions minutes are billed per minute.",
        }
        section = spd.render_vendor_section(result)
        assert "## github-actions" in section
        assert "https://example.com/actions-pricing" in section
        assert "2026-08-02" in section
        assert "Verified rate table" in section
        assert "TODO" in section
        assert "Actions minutes are billed per minute." in section
        assert "Scrape failed" not in section

    def test_failed_status_includes_error_and_no_scraped_text_section(self):
        result = {
            "name": "circleci",
            "url": "https://example.com/circleci-pricing",
            "scraped_at": "2026-08-02",
            "status": "failed",
            "error": "Firecrawl scrape of https://example.com/circleci-pricing failed: 500 Internal Server Error",
        }
        section = spd.render_vendor_section(result)
        assert "## circleci" in section
        assert "Scrape failed:" in section
        assert "500 Internal Server Error" in section
        assert "check manually" in section
        assert "Verified rate table" not in section


# ---------------------------------------------------------------------------
# render_pricing_data_markdown
# ---------------------------------------------------------------------------

class TestRenderPricingDataMarkdown:
    def test_includes_base_plan_policy_and_disclaimer(self):
        markdown = spd.render_pricing_data_markdown([])
        assert spd.BASE_PLAN_POLICY in markdown
        assert "staging artifact" in markdown
        assert "not a source" in markdown
        assert "pricing-catalog.json" in markdown

    def test_includes_sections_for_multiple_vendors_in_order(self):
        vendor_results = [
            {
                "name": "github-actions",
                "url": "https://example.com/gha",
                "scraped_at": "2026-08-02",
                "status": "ok",
                "scraped_text": "gha pricing text",
            },
            {
                "name": "circleci",
                "url": "https://example.com/circleci",
                "scraped_at": "2026-08-02",
                "status": "failed",
                "error": "boom",
            },
        ]
        markdown = spd.render_pricing_data_markdown(vendor_results)
        gha_index = markdown.index("## github-actions")
        circleci_index = markdown.index("## circleci")
        assert gha_index < circleci_index
        assert "gha pricing text" in markdown
        assert "boom" in markdown

    def test_includes_generated_date_header(self):
        markdown = spd.render_pricing_data_markdown([])
        assert "Generated:" in markdown
        assert "# Scraped vendor pricing data" in markdown


# ---------------------------------------------------------------------------
# scrape_all_vendors
# ---------------------------------------------------------------------------

class TestScrapeAllVendors:
    def test_calls_scrape_vendor_for_each_vendor_and_preserves_order(self, monkeypatch):
        calls = []

        def fake_scrape_vendor(vendor):
            calls.append(vendor["name"])
            return {"name": vendor["name"], "status": "ok"}

        monkeypatch.setattr(spd, "scrape_vendor", fake_scrape_vendor)
        vendors = [{"name": "a", "url": "https://a"}, {"name": "b", "url": "https://b"}]
        results = spd.scrape_all_vendors(vendors)
        assert calls == ["a", "b"]
        assert [r["name"] for r in results] == ["a", "b"]

    def test_empty_vendor_list_returns_empty_results(self, monkeypatch):
        assert spd.scrape_all_vendors([]) == []


# ---------------------------------------------------------------------------
# read_firecrawl_api_key_from_env
# ---------------------------------------------------------------------------

class TestReadFirecrawlApiKeyFromEnv:
    def test_raises_when_no_key_set(self, monkeypatch):
        monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
        with pytest.raises(spd.FirecrawlApiError):
            spd.read_firecrawl_api_key_from_env()

    def test_returns_key_when_present(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", "fake-firecrawl-key-for-tests")
        assert spd.read_firecrawl_api_key_from_env() == "fake-firecrawl-key-for-tests"


# ---------------------------------------------------------------------------
# fetch_page_markdown_via_firecrawl — outgoing request shape and success path
# ---------------------------------------------------------------------------

class FakeFirecrawlResponse:
    def __init__(self, payload_bytes):
        self.payload_bytes = payload_bytes

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.payload_bytes


def install_fake_urlopen(monkeypatch, payload_bytes, captured=None):
    def fake_urlopen(req):
        if captured is not None:
            captured["request"] = req
        return FakeFirecrawlResponse(payload_bytes)

    monkeypatch.setattr(spd.urllib.request, "urlopen", fake_urlopen)


class TestFetchPageMarkdownViaFirecrawlRequestShape:
    FAKE_KEY = "fake-firecrawl-key-for-tests"

    def test_request_url_method_headers_and_body(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)
        captured = {}
        payload = json.dumps({"success": True, "data": {"markdown": "pricing markdown"}}).encode("utf-8")
        install_fake_urlopen(monkeypatch, payload, captured)

        spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        req = captured["request"]
        assert req.full_url == spd.FIRECRAWL_SCRAPE_URL
        assert req.get_method() == "POST"
        assert req.get_header("Authorization") == f"Bearer {self.FAKE_KEY}"
        assert req.get_header("Content-type") == "application/json"
        assert json.loads(req.data.decode("utf-8")) == {
            "url": "https://example.com/pricing",
            "formats": ["markdown"],
        }

    def test_success_path_returns_markdown(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)
        payload = json.dumps({"success": True, "data": {"markdown": "# Pricing\n\n$0.008 per minute"}}).encode("utf-8")
        install_fake_urlopen(monkeypatch, payload)

        markdown = spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        assert markdown == "# Pricing\n\n$0.008 per minute"

    def test_long_markdown_is_truncated_with_visible_marker(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)
        long_markdown = "y" * (spd.MAX_SCRAPED_TEXT_CHARS + 42)
        payload = json.dumps({"success": True, "data": {"markdown": long_markdown}}).encode("utf-8")
        install_fake_urlopen(monkeypatch, payload)

        markdown = spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        assert markdown.startswith("y" * spd.MAX_SCRAPED_TEXT_CHARS)
        assert "42 characters omitted" in markdown


# ---------------------------------------------------------------------------
# fetch_page_markdown_via_firecrawl — malformed / unexpected response shapes
# ---------------------------------------------------------------------------

class TestFetchPageMarkdownViaFirecrawlResponseShape:
    FAKE_KEY = "fake-firecrawl-key-for-tests"

    def test_non_json_body_raises_vendor_page_fetch_error(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)
        install_fake_urlopen(monkeypatch, b"<html>502 Bad Gateway</html>")

        with pytest.raises(spd.VendorPageFetchError) as excinfo:
            spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        assert "non-JSON" in str(excinfo.value)
        assert self.FAKE_KEY not in str(excinfo.value)

    def test_non_dict_response_raises_vendor_page_fetch_error(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)
        install_fake_urlopen(monkeypatch, json.dumps(["unexpected"]).encode("utf-8"))

        with pytest.raises(spd.VendorPageFetchError) as excinfo:
            spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        assert "unexpected response shape" in str(excinfo.value)

    def test_null_data_raises_vendor_page_fetch_error(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)
        install_fake_urlopen(monkeypatch, json.dumps({"success": True, "data": None}).encode("utf-8"))

        with pytest.raises(spd.VendorPageFetchError) as excinfo:
            spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        assert "no data" in str(excinfo.value)

    def test_non_dict_data_raises_vendor_page_fetch_error(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)
        install_fake_urlopen(monkeypatch, json.dumps({"success": True, "data": "markdown here"}).encode("utf-8"))

        with pytest.raises(spd.VendorPageFetchError) as excinfo:
            spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        assert "unexpected data shape" in str(excinfo.value)

    def test_scrape_vendor_turns_malformed_response_into_failed_status(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)
        install_fake_urlopen(monkeypatch, b"not json at all")

        result = spd.scrape_vendor({"name": "acme-ci", "url": "https://example.com/pricing"})

        assert result["status"] == "failed"
        assert "non-JSON" in result["error"]


# ---------------------------------------------------------------------------
# fetch_page_markdown_via_firecrawl — mocked error-handling paths
# ---------------------------------------------------------------------------

class TestFetchPageMarkdownViaFirecrawlErrorHandling:
    FAKE_KEY = "fake-firecrawl-key-for-tests"

    def test_http_error_raises_vendor_page_fetch_error(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)

        def fake_urlopen(req):
            raise urllib.error.HTTPError(
                url="https://api.firecrawl.dev/v2/scrape", code=401, msg="Unauthorized", hdrs=None, fp=None
            )

        monkeypatch.setattr(spd.urllib.request, "urlopen", fake_urlopen)

        with pytest.raises(spd.VendorPageFetchError) as excinfo:
            spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        message = str(excinfo.value)
        assert "401" in message
        assert self.FAKE_KEY not in message

    def test_url_error_raises_vendor_page_fetch_error(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)

        def fake_urlopen(req):
            raise urllib.error.URLError("Name or service not known")

        monkeypatch.setattr(spd.urllib.request, "urlopen", fake_urlopen)

        with pytest.raises(spd.VendorPageFetchError) as excinfo:
            spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        message = str(excinfo.value)
        assert "Name or service not known" in message
        assert self.FAKE_KEY not in message

    def test_success_false_response_raises_vendor_page_fetch_error(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps({"success": False, "error": "invalid url"}).encode("utf-8")

        monkeypatch.setattr(spd.urllib.request, "urlopen", lambda req: FakeResponse())

        with pytest.raises(spd.VendorPageFetchError) as excinfo:
            spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        message = str(excinfo.value)
        assert "invalid url" in message
        assert self.FAKE_KEY not in message

    def test_success_true_but_missing_markdown_raises_vendor_page_fetch_error(self, monkeypatch):
        monkeypatch.setenv("FIRECRAWL_API_KEY", self.FAKE_KEY)

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps({"success": True, "data": {}}).encode("utf-8")

        monkeypatch.setattr(spd.urllib.request, "urlopen", lambda req: FakeResponse())

        with pytest.raises(spd.VendorPageFetchError) as excinfo:
            spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        message = str(excinfo.value)
        assert "no markdown content" in message
        assert self.FAKE_KEY not in message

    def test_request_never_leaks_key_via_exception_when_key_looks_distinctive(self, monkeypatch):
        distinctive_key = "sk-super-secret-distinctive-value-12345"
        monkeypatch.setenv("FIRECRAWL_API_KEY", distinctive_key)

        def fake_urlopen(req):
            raise urllib.error.HTTPError(
                url="https://api.firecrawl.dev/v2/scrape", code=403, msg="Forbidden", hdrs=None, fp=None
            )

        monkeypatch.setattr(spd.urllib.request, "urlopen", fake_urlopen)

        with pytest.raises(spd.VendorPageFetchError) as excinfo:
            spd.fetch_page_markdown_via_firecrawl("https://example.com/pricing")

        assert distinctive_key not in str(excinfo.value)


# ---------------------------------------------------------------------------
# LIVE / NETWORK TEST
#
# This actually calls the real Firecrawl API (https://api.firecrawl.dev/v2/scrape)
# against the real github-actions entry in maintainers/ci-cost/scripts/pricing_vendors.json, i.e.
# GitHub's real Actions billing docs page. It requires FIRECRAWL_API_KEY to be
# set in the environment when pytest is invoked (loaded from .env by the
# caller, not by this test file). This is the only test in this suite that
# makes a real network call and depends on external services / a valid key —
# skip it if you want a fast, fully offline run.
# ---------------------------------------------------------------------------

class TestLiveFirecrawlScrapeOfGithubActionsPricingPage:
    @pytest.mark.skipif(
        not os.environ.get("FIRECRAWL_API_KEY"),
        reason="FIRECRAWL_API_KEY not set in environment; skipping live Firecrawl integration test.",
    )
    def test_scrape_vendor_against_real_github_actions_billing_page(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        vendor_list_path = os.path.join(repo_root, "maintainers", "ci-cost", "scripts", "pricing_vendors.json")
        vendors = spd.load_vendor_list(vendor_list_path)
        github_actions_vendor = next(v for v in vendors if v["name"] == "github-actions")

        result = spd.scrape_vendor(github_actions_vendor)

        assert result["status"] == "ok", result.get("error")
        assert result["scraped_text"]
        assert len(result["scraped_text"]) > 0

        lowered = result["scraped_text"].lower()
        assert ("actions" in lowered) or ("minute" in lowered)


# ---------------------------------------------------------------------------
# main() end-to-end
# ---------------------------------------------------------------------------

class TestMainEndToEnd:
    def test_main_writes_output_file_with_real_vendor_list(self, tmp_path, monkeypatch):
        # This mocks fetch_page_markdown_via_firecrawl so it runs fully offline
        # and deterministically. True end-to-end coverage of the real Firecrawl
        # call comes from TestLiveFirecrawlScrapeOfGithubActionsPricingPage above.
        def fake_fetch_page_markdown_via_firecrawl(url):
            return f"Fake scraped markdown for {url}, mentioning Actions minutes pricing."

        monkeypatch.setattr(spd, "fetch_page_markdown_via_firecrawl", fake_fetch_page_markdown_via_firecrawl)

        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        vendor_list_path = os.path.join(repo_root, "maintainers", "ci-cost", "scripts", "pricing_vendors.json")
        output_path = tmp_path / "pricing-data.md"

        spd.main(["--vendor-list", vendor_list_path, "--output", str(output_path)])

        assert output_path.exists()
        content = output_path.read_text()
        assert "# Scraped vendor pricing data" in content
        assert "github-actions" in content
        assert spd.BASE_PLAN_POLICY in content
        assert "Fake scraped markdown for" in content
        assert "Verified rate table" in content

    def test_main_with_vendor_filter_only_includes_matching_vendor(self, tmp_path, monkeypatch):
        def fake_fetch_page_markdown_via_firecrawl(url):
            return "fake content"

        monkeypatch.setattr(spd, "fetch_page_markdown_via_firecrawl", fake_fetch_page_markdown_via_firecrawl)

        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        vendor_list_path = os.path.join(repo_root, "maintainers", "ci-cost", "scripts", "pricing_vendors.json")
        output_path = tmp_path / "pricing-data.md"

        spd.main([
            "--vendor-list", vendor_list_path,
            "--vendor", "github-actions",
            "--output", str(output_path),
        ])

        content = output_path.read_text()
        assert "github-actions" in content

    def test_main_exits_nonzero_when_vendor_filter_matches_nothing(self, tmp_path, monkeypatch, capsys):
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        vendor_list_path = os.path.join(repo_root, "maintainers", "ci-cost", "scripts", "pricing_vendors.json")
        output_path = tmp_path / "pricing-data.md"

        with pytest.raises(SystemExit) as excinfo:
            spd.main([
                "--vendor-list", vendor_list_path,
                "--vendor", "no-such-vendor",
                "--output", str(output_path),
            ])

        assert excinfo.value.code == 1
        assert not output_path.exists()

    def test_main_creates_missing_output_parent_directory(self, tmp_path, monkeypatch):
        monkeypatch.setattr(spd, "fetch_page_markdown_via_firecrawl", lambda url: "fake content")

        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        vendor_list_path = os.path.join(repo_root, "maintainers", "ci-cost", "scripts", "pricing_vendors.json")
        output_path = tmp_path / "references" / "pricing-data.md"

        spd.main(["--vendor-list", vendor_list_path, "--output", str(output_path)])

        assert output_path.exists()

    def test_main_exits_nonzero_but_still_writes_output_when_a_vendor_fails(self, tmp_path, monkeypatch):
        vendor_file = tmp_path / "vendors.json"
        vendor_file.write_text(json.dumps([
            {"name": "good-ci", "url": "https://example.com/good"},
            {"name": "bad-ci", "url": "https://example.com/bad"},
        ]))

        def fake_fetch_page_markdown_via_firecrawl(url):
            if url.endswith("/bad"):
                raise spd.VendorPageFetchError(f"Firecrawl scrape of {url} failed: 500 Internal Server Error")
            return "good content"

        monkeypatch.setattr(spd, "fetch_page_markdown_via_firecrawl", fake_fetch_page_markdown_via_firecrawl)
        output_path = tmp_path / "pricing-data.md"

        with pytest.raises(SystemExit) as excinfo:
            spd.main(["--vendor-list", str(vendor_file), "--output", str(output_path)])

        assert excinfo.value.code == 1
        content = output_path.read_text()
        assert "good content" in content
        assert "Scrape failed:" in content

    def test_main_exits_nonzero_on_malformed_vendor_list(self, tmp_path, capsys):
        vendor_file = tmp_path / "vendors.json"
        vendor_file.write_text("{not json")
        output_path = tmp_path / "pricing-data.md"

        with pytest.raises(SystemExit) as excinfo:
            spd.main(["--vendor-list", str(vendor_file), "--output", str(output_path)])

        assert excinfo.value.code == 1
        assert "not valid JSON" in capsys.readouterr().err
        assert not output_path.exists()

    def test_main_exits_nonzero_when_vendor_filter_matches_duplicate_names(self, tmp_path, monkeypatch, capsys):
        vendor_file = tmp_path / "vendors.json"
        vendor_file.write_text(json.dumps([
            {"name": "acme-ci", "url": "https://example.com/one"},
            {"name": "acme-ci", "url": "https://example.com/two"},
        ]))
        monkeypatch.setattr(spd, "fetch_page_markdown_via_firecrawl", lambda url: "fake content")
        output_path = tmp_path / "pricing-data.md"

        with pytest.raises(SystemExit) as excinfo:
            spd.main([
                "--vendor-list", str(vendor_file),
                "--vendor", "acme-ci",
                "--output", str(output_path),
            ])

        assert excinfo.value.code == 1
        assert "names must be unique" in capsys.readouterr().err
        assert not output_path.exists()
