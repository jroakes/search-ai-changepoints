"""Shared helpers for the changepoints scripts."""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
EVENTS_DIR = ROOT / "data" / "events"
STATE_DIR = ROOT / "state"
WORK_DIR = ROOT / "work"
DOCS_DIR = ROOT / "docs"
SITE_URL = os.environ.get("CHANGEPOINTS_SITE_URL", "https://jroakes.github.io/search-ai-changepoints")
USER_AGENT = "search-ai-changepoints/1.0 (+https://github.com/jroakes/search-ai-changepoints)"


# Each product belongs to one platform (the brand people see in their traffic data) and one
# search type. Events store both lists so feeds can be filtered without knowing the products.
PRODUCT_MAP = {
    "google-search":       ("google", "traditional-search"),
    "google-discover":     ("google", "traditional-search"),
    "google-sge":          ("google", "ai-search"),
    "google-ai-overviews": ("google", "ai-search"),
    "google-ai-mode":      ("google", "ai-search"),
    "gemini-app":          ("gemini", "ai-assistant"),
    "gemini-api":          ("gemini", "developer-api"),
    "bing":                ("bing", "traditional-search"),
    "bing-ai-search":      ("bing", "ai-search"),
    "bing-api":            ("bing", "developer-api"),
    "copilot":             ("copilot", "ai-assistant"),
    "chatgpt":             ("chatgpt", "ai-assistant"),
    "openai-api":          ("chatgpt", "developer-api"),
    "perplexity":          ("perplexity", "ai-search"),
    "perplexity-api":      ("perplexity", "developer-api"),
    "claude":              ("claude", "ai-assistant"),
    "claude-api":          ("claude", "developer-api"),
}
PLATFORMS = ["google", "bing", "gemini", "copilot", "chatgpt", "perplexity", "claude"]
SEARCH_TYPES = ["traditional-search", "ai-search", "ai-assistant", "developer-api"]


def derive_filters(products: list[str]) -> tuple[list[str], list[str]]:
    """Return (platforms, search_types) for a list of products, in a fixed order."""
    plats = {PRODUCT_MAP[p][0] for p in products}
    types = {PRODUCT_MAP[p][1] for p in products}
    return [x for x in PLATFORMS if x in plats], [x for x in SEARCH_TYPES if x in types]


def today() -> str:
    return dt.date.today().isoformat()


def load_yaml(name: str) -> dict:
    return yaml.safe_load((ROOT / "config" / name).read_text())


def load_events() -> list[dict]:
    events = []
    for path in sorted(EVENTS_DIR.glob("*.json")):
        ev = json.loads(path.read_text())
        ev["_path"] = path
        events.append(ev)
    return events


FIELD_ORDER = ["id", "title", "summary", "company", "platforms", "search_types", "products", "category",
               "start", "end", "announced", "date_precision", "evidence", "impact", "regions", "source",
               "additional_sources", "found_via", "added", "last_verified"]


def write_event(ev: dict) -> pathlib.Path:
    ev = {k: v for k, v in ev.items() if not k.startswith("_")}
    ev["platforms"], ev["search_types"] = derive_filters(ev["products"])
    ev = {k: ev[k] for k in FIELD_ORDER if k in ev}
    path = EVENTS_DIR / f"{ev['id']}.json"
    path.write_text(json.dumps(ev, indent=2, ensure_ascii=False) + "\n")
    return path


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def borrowed_wording(text: str, other: str, n: int = 6) -> tuple[float, str]:
    """Share of n-word runs in text that also appear in other, and the longest shared run.

    Used to keep event wording independent of third-party trackers that point us to events.
    """
    a, b = _words(text), _words(other)
    if len(a) < n or len(b) < n:
        return 0.0, ""
    grams_b = {tuple(b[i:i + n]) for i in range(len(b) - n + 1)}
    grams_a = [tuple(a[i:i + n]) for i in range(len(a) - n + 1)]
    hits = [i for i, g in enumerate(grams_a) if g in grams_b]
    longest, run_start, best = 0, None, (0, 0)
    for j, i in enumerate(hits):
        if j == 0 or i != hits[j - 1] + 1:
            run_start = i
        length = i - run_start + n
        if length > longest:
            longest, best = length, (run_start, run_start + length)
    return len(hits) / len(grams_a), " ".join(a[best[0]:best[1]])


def host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def domain_matches(hostname: str, domain: str) -> bool:
    domain = domain.lower().strip()
    return hostname == domain or hostname.endswith("." + domain)


def classify_domain(url: str, rules: dict | None = None) -> str:
    """Return 'blocked', 'official', 'curated', 'primary_record', 'observed_only' or 'unknown'."""
    rules = rules or load_yaml("allowed_sources.yaml")
    h = host(url)
    if any(url.lower().startswith(prefix.lower()) for prefix in rules.get("official_accounts", [])):
        return "official"
    if any(url.lower().startswith(prefix.lower()) for prefix in rules.get("curated_histories", [])):
        return "curated"
    if any(domain_matches(h, d) for d in rules.get("blocked", [])):
        return "blocked"
    for domains in rules.get("official", {}).values():
        if any(domain_matches(h, d) for d in domains):
            return "official"
    if any(domain_matches(h, d) for d in rules.get("primary_records", [])):
        return "primary_record"
    if any(domain_matches(h, d) for d in rules.get("observed_only", [])):
        return "observed_only"
    return "unknown"


def html_to_text(raw: str) -> str:
    """Reduce an HTML page to its visible text, one block per line."""
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "svg", "head", "template", "iframe"]):
        tag.decompose()
    text = soup.get_text("\n")
    out, prev = [], None
    for ln in text.split("\n"):
        ln = re.sub(r"\s+", " ", ln).strip()
        if ln and ln != prev:
            out.append(ln)
        prev = ln
    return "\n".join(out)


class FetchError(RuntimeError):
    pass


def fetch(url: str, *, as_text: bool = False, timeout: float = 30.0) -> tuple[int, str]:
    """Fetch a URL. Tries a direct request first, then ScrapingBee when SCRAPINGBEE_API_KEY is set.

    Returns (status_code, body). With as_text=True, HTML bodies are reduced to plain text.
    """
    errors = []
    try:
        r = httpx.get(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
                      follow_redirects=True, timeout=timeout)
        if r.status_code < 400:
            body = r.text
            if as_text and "html" in r.headers.get("content-type", ""):
                body = html_to_text(body)
            return r.status_code, body
        errors.append(f"direct {r.status_code}")
    except httpx.HTTPError as exc:
        errors.append(f"direct {exc!r}")

    key = os.environ.get("SCRAPINGBEE_API_KEY")
    if key:
        try:
            r = httpx.get("https://app.scrapingbee.com/api/v1/",
                          params={"api_key": key, "url": url, "render_js": "false"}, timeout=90)
            if r.status_code < 400:
                body = html_to_text(r.text) if as_text else r.text
                return 200, body
            errors.append(f"scrapingbee {r.status_code}")
        except httpx.HTTPError as exc:
            errors.append(f"scrapingbee {exc!r}")

    raise FetchError(f"{url}: " + "; ".join(errors))
