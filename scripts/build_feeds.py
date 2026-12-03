"""Build the published feed files in docs/ from data/events/.

Outputs:
    docs/feed.json   JSON Feed 1.1, newest first, with a "_changepoints" block on each item
    docs/feed.xml    RSS 2.0, newest first
    docs/events.json plain array of events, oldest first (for scripts and notebooks)
    docs/events.csv  one row per event (for spreadsheets and dashboard annotation imports)
"""
from __future__ import annotations

import csv
import email.utils
import json
import pathlib
import sys
import datetime as dt
from xml.sax.saxutils import escape

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import DOCS_DIR, SITE_URL, load_events  # noqa: E402

TITLE = "Search and AI changepoints"
DESCRIPTION = ("Dated changes to Google Search, Bing, AI Overviews, AI Mode, ChatGPT, Perplexity and Claude "
               "that can change how people find and reach websites: ranking updates, search and retrieval "
               "changes, and model releases. Each item links to the vendor's own announcement.")
FIELDS = ["id", "start", "end", "announced", "date_precision", "company", "products", "category",
          "impact", "evidence", "regions", "title", "summary", "source_url", "additional_sources"]


def clean(ev: dict) -> dict:
    return {k: v for k, v in ev.items() if not k.startswith("_")}


def rfc822(day: str) -> str:
    d = dt.datetime.fromisoformat(day).replace(hour=12, tzinfo=dt.timezone.utc)
    return email.utils.format_datetime(d)


def latest(events: list[dict]) -> str:
    """Most recent added or last_verified date, so unchanged data builds identical files."""
    return max(max(e["added"], e["last_verified"]) for e in events)


def content_text(ev: dict) -> str:
    when = ev["start"] if not ev["end"] or ev["end"] == ev["start"] else f"{ev['start']} to {ev['end']}"
    lines = [ev["summary"], "", f"Dates: {when}", f"Category: {ev['category']}",
             f"Products: {', '.join(ev['products'])}", f"Regions: {', '.join(ev['regions'])}",
             f"Impact: {ev['impact']}", f"Evidence: {ev['evidence']}", f"Source: {ev['source']['url']}"]
    return "\n".join(lines)


def build_json_feed(events: list[dict]) -> dict:
    items = []
    for ev in sorted(events, key=lambda e: (e["start"], e["id"]), reverse=True):
        items.append({
            "id": f"{SITE_URL}/#{ev['id']}",
            "url": ev["source"]["url"],
            "title": ev["title"],
            "summary": ev["summary"],
            "content_text": content_text(ev),
            "date_published": f"{ev['start']}T12:00:00Z",
            "date_modified": f"{ev['last_verified']}T12:00:00Z",
            "tags": [ev["company"], ev["category"], *ev["products"]],
            "_changepoints": {k: ev[k] for k in (
                "id", "company", "products", "category", "start", "end", "announced", "date_precision",
                "evidence", "impact", "regions", "source", "additional_sources", "added", "last_verified")},
        })
    return {
        "version": "https://jsonfeed.org/version/1.1",
        "title": TITLE,
        "home_page_url": "https://github.com/jroakes/search-ai-changepoints",
        "feed_url": f"{SITE_URL}/feed.json",
        "description": DESCRIPTION,
        "language": "en-US",
        "authors": [{"name": "JR Oakes", "url": "https://github.com/jroakes"}],
        "_changepoints": {
            "about": "Each item's url is the vendor's own announcement. date_published is the start date at 12:00 UTC.",
            "schema": f"{SITE_URL}/schema/event.schema.json",
            "updated": latest(events),
            "count": len(items),
        },
        "items": items,
    }


def build_rss(events: list[dict]) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">', "<channel>",
           f"<title>{escape(TITLE)}</title>",
           "<link>https://github.com/jroakes/search-ai-changepoints</link>",
           f"<description>{escape(DESCRIPTION)}</description>",
           "<language>en-us</language>",
           f'<atom:link href="{SITE_URL}/feed.xml" rel="self" type="application/rss+xml"/>',
           f"<lastBuildDate>{rfc822(latest(events))}</lastBuildDate>"]
    for ev in sorted(events, key=lambda e: (e["start"], e["id"]), reverse=True):
        out += ["<item>",
                f"<title>{escape(ev['title'])}</title>",
                f"<link>{escape(ev['source']['url'])}</link>",
                f"<description>{escape(content_text(ev))}</description>",
                f"<pubDate>{rfc822(ev['start'])}</pubDate>",
                f'<guid isPermaLink="false">{escape(SITE_URL + "/#" + ev["id"])}</guid>',
                f"<category>{escape(ev['company'])}</category>",
                f"<category>{escape(ev['category'])}</category>",
                *[f"<category>{escape(p)}</category>" for p in ev["products"]],
                "</item>"]
    out += ["</channel>", "</rss>", ""]
    return "\n".join(out)


def write_csv(events: list[dict], path: pathlib.Path) -> None:
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(FIELDS)
        for ev in sorted(events, key=lambda e: (e["start"], e["id"])):
            w.writerow([ev["id"], ev["start"], ev["end"] or "", ev["announced"], ev["date_precision"],
                        ev["company"], ";".join(ev["products"]), ev["category"], ev["impact"],
                        ev["evidence"], ";".join(ev["regions"]), ev["title"], ev["summary"],
                        ev["source"]["url"], ";".join(ev["additional_sources"])])


def build_index(events: list[dict]) -> str:
    rows = []
    for ev in sorted(events, key=lambda e: (e["start"], e["id"]), reverse=True):
        when = ev["start"] if not ev["end"] or ev["end"] == ev["start"] else f"{ev['start']} to {ev['end']}"
        rows.append(
            f'<tr id="{escape(ev["id"])}"><td>{escape(when)}</td><td>{escape(ev["company"])}</td>'
            f'<td>{escape(ev["category"])}</td><td>{escape(ev["impact"])}</td>'
            f'<td><a href="{escape(ev["source"]["url"])}">{escape(ev["title"])}</a>'
            f'<br><span>{escape(ev["summary"])}</span></td></tr>')
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(TITLE)}</title>
<link rel="alternate" type="application/rss+xml" href="feed.xml" title="{escape(TITLE)}">
<link rel="alternate" type="application/feed+json" href="feed.json" title="{escape(TITLE)}">
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:2rem auto;max-width:1100px;padding:0 1rem;color:#1a1a1a;line-height:1.45}}
table{{border-collapse:collapse;width:100%;font-size:.92rem}}th,td{{text-align:left;vertical-align:top;padding:.5rem;border-bottom:1px solid #ddd}}
th{{background:#f4f4f4}}td:first-child{{white-space:nowrap}}td span{{color:#444}}tr:target{{background:#fff7d6}}
</style></head><body>
<h1>{escape(TITLE)}</h1>
<p>{escape(DESCRIPTION)}</p>
<p>Feeds: <a href="feed.json">JSON Feed</a> &middot; <a href="feed.xml">RSS</a> &middot; <a href="events.csv">CSV</a> &middot; <a href="events.json">JSON array</a> &middot; <a href="https://github.com/jroakes/search-ai-changepoints">Source and specifications</a></p>
<table><thead><tr><th>Dates</th><th>Company</th><th>Category</th><th>Impact</th><th>Change</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table></body></html>
"""


def main() -> None:
    events = [clean(e) for e in load_events()]
    DOCS_DIR.mkdir(exist_ok=True)
    (DOCS_DIR / "schema").mkdir(exist_ok=True)
    (DOCS_DIR / "feed.json").write_text(json.dumps(build_json_feed(events), indent=2, ensure_ascii=False) + "\n")
    (DOCS_DIR / "feed.xml").write_text(build_rss(events))
    (DOCS_DIR / "events.json").write_text(
        json.dumps(sorted(events, key=lambda e: (e["start"], e["id"])), indent=2, ensure_ascii=False) + "\n")
    write_csv(events, DOCS_DIR / "events.csv")
    (DOCS_DIR / "index.html").write_text(build_index(events))
    (DOCS_DIR / ".nojekyll").write_text("")
    schema = pathlib.Path(__file__).resolve().parent.parent / "schema" / "event.schema.json"
    (DOCS_DIR / "schema" / "event.schema.json").write_text(schema.read_text())
    print(f"Built feeds with {len(events)} events.")


if __name__ == "__main__":
    main()
