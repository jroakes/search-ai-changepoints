"""Build the published feed files in docs/ from data/events/.

Outputs (the three data files share one flat set of columns, oldest event first):
    docs/events.csv   one row per event (spreadsheets, Looker Studio)
    docs/events.jsonl one JSON object per line (BigQuery and other warehouses)
    docs/events.json  one JSON array (scripts and notebooks)
    docs/feed.xml     RSS 2.0, newest first
    docs/feeds/       RSS split by platform and by search type
    docs/index.html   a browsable table with filters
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
from common import DOCS_DIR, PLATFORMS, SEARCH_TYPES, SITE_URL, load_events  # noqa: E402

TITLE = "Search and AI changepoints"
DESCRIPTION = ("Changepoints for website traffic analysis, 2003 to present: Google and Bing ranking updates, "
               "AI search and assistant launches, retrieval changes and model releases from Google, Microsoft, "
               "OpenAI, Perplexity and Anthropic. Filter by platform and search type, then overlay the start "
               "dates on analytics charts. Sources are the companies' own announcements, the Moz and Search "
               "Engine Journal histories for older Google updates, or primary reporting for changes that were "
               "never announced.")
# One flat record per event, with the same column names in events.csv, events.json and events.jsonl.
# List columns are arrays in JSON and JSONL (REPEATED STRING in BigQuery) and semicolon-joined in CSV.
COLUMNS = ["event_id", "start_date", "end_date", "announced_date", "date_precision", "title", "summary",
           "company", "platforms", "search_types", "products", "category", "impact", "evidence", "regions",
           "source_url", "source_publisher", "other_source_urls", "found_via_name", "found_via_url",
           "added_date", "last_verified_date"]
LIST_COLUMNS = {"platforms", "search_types", "products", "regions", "other_source_urls"}


def record(ev: dict) -> dict:
    return {
        "event_id": ev["id"], "start_date": ev["start"], "end_date": ev["end"],
        "announced_date": ev["announced"], "date_precision": ev["date_precision"],
        "title": ev["title"], "summary": ev["summary"], "company": ev["company"],
        "platforms": ev["platforms"], "search_types": ev["search_types"], "products": ev["products"],
        "category": ev["category"], "impact": ev["impact"], "evidence": ev["evidence"], "regions": ev["regions"],
        "source_url": ev["source"]["url"], "source_publisher": ev["source"].get("publisher", ""),
        "other_source_urls": ev["additional_sources"],
        "found_via_name": (ev.get("found_via") or {}).get("name"),
        "found_via_url": (ev.get("found_via") or {}).get("url"),
        "added_date": ev["added"],
        "last_verified_date": ev["last_verified"],
    }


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
    lines = [ev["summary"], "", f"Dates: {when}", f"Platforms: {', '.join(ev['platforms'])}",
             f"Search types: {', '.join(ev['search_types'])}", f"Category: {ev['category']}",
             f"Products: {', '.join(ev['products'])}", f"Regions: {', '.join(ev['regions'])}",
             f"Impact: {ev['impact']}", f"Evidence: {ev['evidence']}", f"Source: {ev['source']['url']}"]
    if ev.get("found_via"):
        lines.append(f"Found via: {ev['found_via']['name']} ({ev['found_via']['url']})")
    return "\n".join(lines)


def build_rss(events: list[dict], title: str = TITLE, slug: str = "feed") -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">', "<channel>",
           f"<title>{escape(title)}</title>",
           "<link>https://github.com/jroakes/search-ai-changepoints</link>",
           f"<description>{escape(DESCRIPTION)}</description>",
           "<language>en-us</language>",
           f'<atom:link href="{SITE_URL}/{slug}.xml" rel="self" type="application/rss+xml"/>',
           f"<lastBuildDate>{rfc822(latest(events))}</lastBuildDate>"]
    for ev in sorted(events, key=lambda e: (e["start"], e["id"]), reverse=True):
        out += ["<item>",
                f"<title>{escape(ev['title'])}</title>",
                f"<link>{escape(ev['source']['url'])}</link>",
                f"<description>{escape(content_text(ev))}</description>",
                f"<pubDate>{rfc822(ev['start'])}</pubDate>",
                f'<guid isPermaLink="false">{escape(SITE_URL + "/#" + ev["id"])}</guid>',
                *[f'<category domain="platform">{escape(p)}</category>' for p in ev["platforms"]],
                *[f'<category domain="search_type">{escape(t)}</category>' for t in ev["search_types"]],
                f'<category domain="category">{escape(ev["category"])}</category>',
                "</item>"]
    out += ["</channel>", "</rss>", ""]
    return "\n".join(out)


def write_csv(records: list[dict], path: pathlib.Path) -> None:
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        for r in records:
            w.writerow([";".join(r[c]) if c in LIST_COLUMNS else ("" if r[c] is None else r[c]) for c in COLUMNS])


PLATFORM_LABELS = {"google": "Google", "bing": "Bing", "gemini": "Gemini", "copilot": "Copilot",
                   "chatgpt": "ChatGPT", "perplexity": "Perplexity", "claude": "Claude"}
TYPE_LABELS = {"traditional-search": "Traditional search", "ai-search": "AI search",
               "ai-assistant": "AI assistant", "developer-api": "Developer API"}


def build_index(events: list[dict]) -> str:
    rows = []
    for ev in sorted(events, key=lambda e: (e["start"], e["id"]), reverse=True):
        when = ev["start"] if not ev["end"] or ev["end"] == ev["start"] else f"{ev['start']} to {ev['end']}"
        rows.append(
            f'<tr id="{escape(ev["id"])}" data-platforms="{" ".join(ev["platforms"])}" '
            f'data-types="{" ".join(ev["search_types"])}" data-impact="{ev["impact"]}">'
            f'<td>{escape(when)}</td>'
            f'<td>{escape(", ".join(PLATFORM_LABELS[p] for p in ev["platforms"]))}</td>'
            f'<td>{escape(", ".join(TYPE_LABELS[t] for t in ev["search_types"]))}</td>'
            f'<td>{escape(ev["category"])}</td><td>{escape(ev["impact"])}</td>'
            f'<td><a href="{escape(ev["source"]["url"])}">{escape(ev["title"])}</a>'
            f'<br><span>{escape(ev["summary"])}</span>'
            + (f'<br><small>Found via <a href="{escape(ev["found_via"]["url"])}">{escape(ev["found_via"]["name"])}</a></small>'
               if ev.get("found_via") else "")
            + '</td></tr>')
    def options(labels):
        return "".join(f'<option value="{k}">{escape(v)}</option>' for k, v in labels.items())
    feed_rows = "".join(
        f'<li><a href="feeds/{kind}-{key}.xml">{escape(label)}</a></li>'
        for kind, labels in (("platform", PLATFORM_LABELS), ("type", TYPE_LABELS)) for key, label in labels.items())
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(TITLE)}</title>
<link rel="alternate" type="application/rss+xml" href="feed.xml" title="{escape(TITLE)}">
<style>
body{{font-family:Roboto,system-ui,-apple-system,Segoe UI,sans-serif;margin:2rem auto;max-width:1200px;padding:0 1rem;color:#1a1a1a;line-height:1.45}}
table{{border-collapse:collapse;width:100%;font-size:.9rem}}th,td{{text-align:left;vertical-align:top;padding:.5rem;border-bottom:1px solid #ddd}}
th{{background:#f4f4f4;position:sticky;top:0}}td:first-child{{white-space:nowrap}}td span{{color:#444}}tr:target{{background:#fff7d6}}
.filters{{display:flex;gap:1rem;flex-wrap:wrap;margin:1rem 0}}label{{font-size:.9rem}}select{{margin-left:.3rem}}
details{{margin:1rem 0}}details ul{{columns:2}}td small{{color:#666}}h2{{margin-top:2rem;font-size:1.2rem}}
</style></head><body>
<h1>{escape(TITLE)}</h1>
<p>{escape(DESCRIPTION)}</p>
<p>Data: <a href="events.csv">CSV</a> &middot; <a href="events.json">JSON</a> &middot; <a href="events.jsonl">JSON Lines</a> &middot; RSS: <a href="feed.xml">all events</a> &middot; <a href="https://github.com/jroakes/search-ai-changepoints">Source, field list and specifications</a></p>
<details><summary>RSS feeds by platform and search type</summary><ul>{feed_rows}</ul></details>
<div class="filters">
<label>Platform<select id="f-platform"><option value="">All</option>{options(PLATFORM_LABELS)}</select></label>
<label>Search type<select id="f-type"><option value="">All</option>{options(TYPE_LABELS)}</select></label>
<label>Impact<select id="f-impact"><option value="">All</option><option value="high">High</option><option value="medium">Medium</option></select></label>
<span id="count"></span>
</div>
<table><thead><tr><th>Dates</th><th>Platform</th><th>Search type</th><th>Category</th><th>Impact</th><th>Change</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table>
<h2>Credits</h2>
<p>Each event links to its source. These sources also helped build the data, and events they pointed us to name them under "Found via":</p>
<ul class="credits">
<li><a href="https://moz.com/google-algorithm-change">Moz Google Algorithm Update History</a>: the reference list for confirmed Google updates from 2003 to early 2022.</li>
<li><a href="https://www.searchenginejournal.com/google-algorithm-history/">Search Engine Journal History of Google Algorithm Updates</a>: checked daily for confirmed Google updates.</li>
<li><a href="https://status.search.google.com/">Google Search Status Dashboard</a>: ranking, indexing and serving incidents from 2022.</li>
<li><a href="https://momenticmarketing.com/ai-updates">Momentic AI platform updates</a> and <a href="https://models.evertune.ai/">Evertune AI Model Release Tracker</a>: lead lists used during the backfill and checked daily to notice AI platform changes sooner.</li>
<li>Vendor blogs, changelogs and release notes from Google, Microsoft, OpenAI, Perplexity and Anthropic: <a href="https://github.com/jroakes/search-ai-changepoints/blob/main/specs/03-data-sources.md">full list</a>.</li>
</ul>
<script>
const rows=[...document.querySelectorAll('tbody tr')];
function apply(){{
  const p=document.getElementById('f-platform').value,t=document.getElementById('f-type').value,i=document.getElementById('f-impact').value;
  let n=0;
  rows.forEach(r=>{{const ok=(!p||r.dataset.platforms.split(' ').includes(p))&&(!t||r.dataset.types.split(' ').includes(t))&&(!i||r.dataset.impact===i);r.hidden=!ok;if(ok)n++;}});
  document.getElementById('count').textContent=n+' events';
}}
['f-platform','f-type','f-impact'].forEach(id=>document.getElementById(id).addEventListener('change',apply));
apply();
</script>
</body></html>
"""


def main() -> None:
    events = sorted((clean(e) for e in load_events()), key=lambda e: (e["start"], e["id"]))
    records = [record(e) for e in events]
    DOCS_DIR.mkdir(exist_ok=True)
    (DOCS_DIR / "schema").mkdir(exist_ok=True)
    feeds_dir = DOCS_DIR / "feeds"
    feeds_dir.mkdir(exist_ok=True)
    # JSON Feed files are no longer published.
    for old in [DOCS_DIR / "feed.json", *feeds_dir.glob("*.json")]:
        old.unlink(missing_ok=True)

    (DOCS_DIR / "events.json").write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n")
    (DOCS_DIR / "events.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    write_csv(records, DOCS_DIR / "events.csv")
    (DOCS_DIR / "feed.xml").write_text(build_rss(events))
    (DOCS_DIR / "index.html").write_text(build_index(events))
    groups = [("platform", p, [e for e in events if p in e["platforms"]]) for p in PLATFORMS] + \
             [("type", t, [e for e in events if t in e["search_types"]]) for t in SEARCH_TYPES]
    for kind, value, subset in groups:
        slug = f"feeds/{kind}-{value}"
        (DOCS_DIR / f"{slug}.xml").write_text(build_rss(subset, f"{TITLE}: {value}", slug))
    (DOCS_DIR / ".nojekyll").write_text("")
    schema = pathlib.Path(__file__).resolve().parent.parent / "schema" / "event.schema.json"
    (DOCS_DIR / "schema" / "event.schema.json").write_text(schema.read_text())
    print(f"Built feeds with {len(events)} events.")


if __name__ == "__main__":
    main()
