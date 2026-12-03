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


def write_event(ev: dict) -> pathlib.Path:
    ev = {k: v for k, v in ev.items() if not k.startswith("_")}
    path = EVENTS_DIR / f"{ev['id']}.json"
    path.write_text(json.dumps(ev, indent=2, ensure_ascii=False) + "\n")
    return path


def host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def domain_matches(hostname: str, domain: str) -> bool:
    domain = domain.lower().strip()
    return hostname == domain or hostname.endswith("." + domain)


def classify_domain(url: str, rules: dict | None = None) -> str:
    """Return 'blocked', 'official', 'primary_record', 'observed_only' or 'unknown'."""
    rules = rules or load_yaml("allowed_sources.yaml")
    h = host(url)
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
    """Fetch a URL. Tries a direct request first, then ScrapingBee, then Firecrawl when keys are set.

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

    key = os.environ.get("FIRECRAWL_API_KEY")
    if key:
        try:
            r = httpx.post("https://api.firecrawl.dev/v2/scrape",
                           headers={"Authorization": f"Bearer {key}"},
                           json={"url": url, "formats": ["markdown"]}, timeout=120)
            data = r.json() if r.status_code < 500 else {}
            md = (data.get("data") or {}).get("markdown")
            if md:
                return 200, md
            errors.append(f"firecrawl {r.status_code}")
        except (httpx.HTTPError, ValueError) as exc:
            errors.append(f"firecrawl {exc!r}")

    raise FetchError(f"{url}: " + "; ".join(errors))
