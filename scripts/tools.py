"""Web tools the review agents call from the shell.

Usage:
    python scripts/tools.py search "google core update december 2026"
    python scripts/tools.py search "chatgpt search update" --news --range past_month
    python scripts/tools.py fetch https://blog.google/products/search/

search uses the ScrapingBee Google Search API (needs SCRAPINGBEE_API_KEY).
fetch requests the page directly and falls back to ScrapingBee when the site refuses.
Both print plain text so the agent can read the result.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import FetchError, fetch  # noqa: E402

MAX_CHARS = 20000


def search(query: str, news: bool, date_range: str | None) -> str:
    key = os.environ.get("SCRAPINGBEE_API_KEY")
    if not key:
        return "Search is unavailable: SCRAPINGBEE_API_KEY is not set. Use fetch on known vendor pages instead."
    params = {"search": query, "search_type": "news" if news else "classic", "country_code": "us",
              "language": "en"}
    if date_range:
        params["date_range"] = date_range
    r = httpx.get("https://app.scrapingbee.com/api/v1/google", params=params,
                  headers={"Authorization": f"Bearer {key}"}, timeout=90)
    if r.status_code >= 400:
        return f"Search failed with status {r.status_code}: {r.text[:300]}"
    data = r.json()
    rows = data.get("news_results") or data.get("organic_results") or []
    lines = []
    for i, row in enumerate(rows[:10], 1):
        title = row.get("title", "")
        url = row.get("url") or row.get("link", "")
        snippet = row.get("description") or row.get("snippet", "")
        date = row.get("date", "")
        lines.append(f"{i}. {title}\n   {url}\n   {date} {snippet}".rstrip())
    return "\n".join(lines) or "No results."


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--news", action="store_true")
    s.add_argument("--range", choices=["past_hour", "past_day", "past_week", "past_month", "past_year"])
    f = sub.add_parser("fetch")
    f.add_argument("url")
    args = ap.parse_args()

    if args.cmd == "search":
        print(search(args.query, args.news, args.range))
    else:
        try:
            _, text = fetch(args.url, as_text=True)
            print(text[:MAX_CHARS])
        except FetchError as exc:
            print(f"Could not load the page: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
