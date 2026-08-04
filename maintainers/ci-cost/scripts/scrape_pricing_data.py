import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

FIRECRAWL_SCRAPE_URL = "https://api.firecrawl.dev/v2/scrape"
MAX_SCRAPED_TEXT_CHARS = 20000

BASE_PLAN_POLICY = (
    "Base pricing plan = the cheapest pay-as-you-go / standard tier. "
    "Skip free tiers and skip enterprise/negotiated pricing."
)


class VendorPageFetchError(RuntimeError):
    pass


class FirecrawlApiError(RuntimeError):
    pass


class VendorListError(RuntimeError):
    pass


def read_firecrawl_api_key_from_env():
    key = os.environ.get("FIRECRAWL_API_KEY")
    if not key:
        raise FirecrawlApiError("No Firecrawl API key found in the FIRECRAWL_API_KEY environment variable.")
    return key


def load_vendor_list(path):
    try:
        with open(path) as f:
            vendors = json.load(f)
    except FileNotFoundError as e:
        raise VendorListError(f"Vendor list file not found: {path}") from e
    except json.JSONDecodeError as e:
        raise VendorListError(f"Vendor list {path} is not valid JSON: {e}") from e

    if not isinstance(vendors, list):
        raise VendorListError(f"Vendor list {path} must be a JSON array, got {type(vendors).__name__}.")

    for index, vendor in enumerate(vendors):
        if not isinstance(vendor, dict):
            raise VendorListError(f"Vendor list {path} entry {index} must be a JSON object, got {type(vendor).__name__}.")
        missing = [field for field in ("name", "url") if not vendor.get(field)]
        if missing:
            raise VendorListError(f"Vendor list {path} entry {index} is missing required field(s): {', '.join(missing)}.")

    return vendors


def fetch_page_markdown_via_firecrawl(url):
    # Token is read here only to build the request header for this one call —
    # it is never stored on module state, logged, or included below in any
    # exception message.
    api_key = read_firecrawl_api_key_from_env()
    body = json.dumps({"url": url, "formats": ["markdown"]}).encode("utf-8")
    req = urllib.request.Request(FIRECRAWL_SCRAPE_URL, data=body, method="POST")
    req.add_header("Authorization", f"Bearer {api_key}")
    req.add_header("Content-Type", "application/json")

    try:
        with urllib.request.urlopen(req) as resp:
            response = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise VendorPageFetchError(f"Firecrawl scrape of {url} failed: {e.code} {e.reason}") from e
    except urllib.error.URLError as e:
        raise VendorPageFetchError(f"Firecrawl scrape of {url} failed: {e.reason}") from e
    except json.JSONDecodeError as e:
        raise VendorPageFetchError(f"Firecrawl scrape of {url} returned a non-JSON response body: {e}") from e

    if not isinstance(response, dict):
        raise VendorPageFetchError(
            f"Firecrawl scrape of {url} returned an unexpected response shape: expected a JSON object, got {type(response).__name__}."
        )

    if not response.get("success"):
        raise VendorPageFetchError(f"Firecrawl scrape of {url} did not succeed: {response.get('error', 'unknown error')}")

    data = response.get("data")
    if data is None:
        raise VendorPageFetchError(f"Firecrawl scrape of {url} returned no data.")
    if not isinstance(data, dict):
        raise VendorPageFetchError(
            f"Firecrawl scrape of {url} returned an unexpected data shape: expected a JSON object, got {type(data).__name__}."
        )

    markdown = data.get("markdown")
    if not markdown:
        raise VendorPageFetchError(f"Firecrawl scrape of {url} returned no markdown content.")
    return truncate_scraped_markdown(markdown)


def truncate_scraped_markdown(markdown):
    if len(markdown) <= MAX_SCRAPED_TEXT_CHARS:
        return markdown
    omitted = len(markdown) - MAX_SCRAPED_TEXT_CHARS
    return f"{markdown[:MAX_SCRAPED_TEXT_CHARS]}\n\n[... truncated: {omitted} characters omitted — check the live page directly ...]"


def scrape_vendor(vendor):
    scraped_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        markdown = fetch_page_markdown_via_firecrawl(vendor["url"])
        return {
            "name": vendor["name"],
            "url": vendor["url"],
            "scraped_at": scraped_at,
            "status": "ok",
            "scraped_text": markdown,
        }
    except (VendorPageFetchError, FirecrawlApiError) as e:
        return {
            "name": vendor["name"],
            "url": vendor["url"],
            "scraped_at": scraped_at,
            "status": "failed",
            "error": str(e),
        }


def render_vendor_section(vendor_result):
    lines = [
        f"## {vendor_result['name']}",
        "",
        f"- Source: {vendor_result['url']}",
        f"- Scraped: {vendor_result['scraped_at']}",
        "",
    ]
    if vendor_result["status"] == "failed":
        lines.append(f"**Scrape failed:** {vendor_result['error']}")
        lines.append("")
        lines.append("No scraped content for this vendor — check manually.")
        lines.append("")
        return "\n".join(lines)

    lines.append("### Verified rate table")
    lines.append("")
    lines.append("_TODO: fill in after checking the live page yourself._")
    lines.append("")
    lines.append("### Scraped page content (via Firecrawl)")
    lines.append("")
    lines.append(vendor_result["scraped_text"])
    lines.append("")
    return "\n".join(lines)


def render_pricing_data_markdown(vendor_results):
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    lines = [
        "# Scraped vendor pricing data",
        "",
        f"Generated: {generated_at}",
        "",
        f"{BASE_PLAN_POLICY}",
        "",
        "This file is a staging artifact for manual verification, not a source "
        "of truth on its own. Every value here must be checked by hand against "
        "the vendor's live pricing page before it's transcribed into "
        "`pricing-catalog.json`.",
        "",
    ]
    for vendor_result in vendor_results:
        lines.append(render_vendor_section(vendor_result))
    return "\n".join(lines)


def scrape_all_vendors(vendors):
    return [scrape_vendor(vendor) for vendor in vendors]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Scrape vendor pricing pages for manual verification.")
    parser.add_argument(
        "--vendor-list",
        default="maintainers/ci-cost/scripts/pricing_vendors.json",
        help="Path to the vendor list JSON (name + url per vendor).",
    )
    parser.add_argument(
        "--vendor",
        help="Only scrape the vendor with this name, instead of the full list.",
    )
    parser.add_argument(
        "--output",
        default="maintainers/ci-cost/references/pricing-data.md",
        help="Path to write the generated markdown to.",
    )
    args = parser.parse_args(argv)

    try:
        vendors = load_vendor_list(args.vendor_list)
    except VendorListError as e:
        print(f"ci-cost: {e}", file=sys.stderr)
        sys.exit(1)

    if args.vendor:
        vendors = [v for v in vendors if v["name"] == args.vendor]
        if not vendors:
            print(f"ci-cost: no vendor named {args.vendor!r} in {args.vendor_list}", file=sys.stderr)
            sys.exit(1)
        if len(vendors) > 1:
            print(
                f"ci-cost: {len(vendors)} vendors named {args.vendor!r} in {args.vendor_list} — names must be unique",
                file=sys.stderr,
            )
            sys.exit(1)

    vendor_results = scrape_all_vendors(vendors)
    markdown = render_pricing_data_markdown(vendor_results)

    output_dir = os.path.dirname(os.path.abspath(args.output))
    os.makedirs(output_dir, exist_ok=True)
    with open(args.output, "w") as f:
        f.write(markdown)

    print(f"Wrote {args.output}")

    failed = [v["name"] for v in vendor_results if v["status"] == "failed"]
    if failed:
        print(f"ci-cost: scrape failed for: {', '.join(failed)} (see {args.output})", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
