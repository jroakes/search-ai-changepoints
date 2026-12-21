"""Check every source in config/sources.yaml and write new candidates to work/candidates.json.

Usage:
    python scripts/collect.py              # normal run
    python scripts/collect.py --bootstrap  # record what exists now without making candidates

What counts as new:
    feed            entries whose id or link has not been seen before
    page            lines of text that were not on the page at the last check
    google-status   incidents not yet in the feed; end dates of rollouts already in the feed
                    are filled in here directly, without the agent, when Google closes the incident
    evertune        tracker entries not seen before (lead only)

State is kept in state/sources/<source id>.json and committed with the data, so each run
only looks at what changed since the last run.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import sys
from zoneinfo import ZoneInfo

import feedparser

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import (STATE_DIR, WORK_DIR, FetchError, fetch, load_events, load_yaml,  # noqa: E402
                    today, write_event)

MAX_PAGE_CHARS = 8000
MIN_NEW_CHARS = 60


def state_path(source_id: str) -> pathlib.Path:
    return STATE_DIR / "sources" / f"{source_id}.json"


def load_state(source_id: str) -> dict:
    p = state_path(source_id)
    return json.loads(p.read_text()) if p.exists() else {}


def save_state(source_id: str, state: dict) -> None:
    p = state_path(source_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def decided_keys() -> set[str]:
    p = STATE_DIR / "decisions.jsonl"
    if not p.exists():
        return set()
    return {json.loads(line)["key"] for line in p.read_text().splitlines() if line.strip()}


def key_for(source_id: str, value: str) -> str:
    return f"{source_id}:{hashlib.sha1(value.encode()).hexdigest()[:16]}"


def candidate(src: dict, key: str, title: str, link: str, published: str, text: str) -> dict:
    return {"key": key, "source_id": src["id"], "source_url": src["url"], "role": src["role"],
            "company": src["company"], "title": title, "link": link, "published": published,
            "text": text[:MAX_PAGE_CHARS], "found": today()}


# ---------------- source kinds ----------------

def collect_feed(src: dict, state: dict) -> list[dict]:
    _, body = fetch(src["url"])
    entries = []
    if body.lstrip().startswith("{"):
        data = json.loads(body)
        for it in data.get("items", []):
            entries.append((it.get("id") or it.get("url"), it.get("title", ""), it.get("url", ""),
                            it.get("date_published", ""), it.get("content_text") or it.get("summary", "")))
    else:
        parsed = feedparser.parse(body)
        for e in parsed.entries:
            text = e.get("summary", "")
            entries.append((e.get("id") or e.get("link"), e.get("title", ""), e.get("link", ""),
                            e.get("published", "") or e.get("updated", ""), text))
    seen = set(state.get("seen", []))
    out = []
    for ident, title, link, published, text in entries:
        if not ident or ident in seen:
            continue
        seen.add(ident)
        out.append(candidate(src, key_for(src["id"], ident), title, link, published, text))
    state["seen"] = sorted(seen)[-2000:]
    return out


def collect_page(src: dict, state: dict) -> list[dict]:
    _, text = fetch(src["url"], as_text=True)
    old_lines = set(state.get("lines", []))
    lines = [ln for ln in text.split("\n") if len(ln) > 2]
    new = [ln for ln in lines if ln not in old_lines]
    state["lines"] = lines[:5000]
    state["sha1"] = hashlib.sha1(text.encode()).hexdigest()
    added = "\n".join(new)
    if not old_lines or len(added) < MIN_NEW_CHARS:
        return []
    return [candidate(src, key_for(src["id"], state["sha1"]), f"New text on {src['url']}",
                      src["url"], today(), added)]


def dashboard_date(stamp: str | None) -> str:
    """Calendar date of a dashboard timestamp in US/Pacific, the time zone the dashboard itself uses."""
    if not stamp:
        return ""
    try:
        when = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return stamp[:10]
    return when.astimezone(ZoneInfo("America/Los_Angeles")).date().isoformat()


def collect_google_status(src: dict, state: dict) -> list[dict]:
    _, body = fetch(src["url"])
    incidents = json.loads(body)
    events = {e["source"]["url"]: e for e in load_events()}
    out = []
    for inc in incidents:
        url = f"https://status.search.google.com/incidents/{inc['id']}"
        ev = events.get(url)
        if ev:
            end = dashboard_date(inc.get("end"))
            if end and ev.get("end") != end:
                ev["end"] = end
                ev["last_verified"] = today()
                write_event(ev)
                print(f"  updated end date for {ev['id']} -> {end}")
            continue
        begin = dashboard_date(inc.get("begin"))
        updates = "\n".join(f"{u.get('when', '')[:16]} {u.get('text', '')}" for u in inc.get("updates", []))
        if begin and begin > today():
            continue
        if "preannounce" in updates.lower() and not inc.get("end") and len(inc.get("updates", [])) < 2:
            continue  # announced ahead of time; becomes a candidate once Google reports the rollout start
        ident = f"{inc['id']}:{inc.get('modified', '')}"
        if ident in state.get("seen", []):
            continue
        state.setdefault("seen", []).append(ident)
        text = (f"Title: {inc.get('external_desc')}\nIncident URL: {url}\nBegin: {inc.get('begin')}\n"
                f"End: {inc.get('end')}\nProducts: {', '.join(p.get('title', '') for p in inc.get('affected_products', []))}\n"
                f"Updates:\n{updates}")
        out.append(candidate(src, key_for(src["id"], ident), inc.get("external_desc", ""), url, begin, text))
    return out


def collect_evertune(src: dict, state: dict) -> list[dict]:
    _, body = fetch(src["url"])
    seen = set(state.get("seen", []))
    out = []
    for m in json.loads(body).get("models", []):
        if m["id"] in seen:
            continue
        seen.add(m["id"])
        out.append(candidate(src, key_for(src["id"], m["id"]), f"{m.get('provider')}: {m.get('model')}",
                             m.get("link", ""), m.get("releaseDate", ""), m.get("notes", "")))
    state["seen"] = sorted(seen)
    return out


KINDS = {"feed": collect_feed, "page": collect_page, "google-status": collect_google_status,
         "evertune": collect_evertune}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bootstrap", action="store_true", help="record current state, make no candidates")
    ap.add_argument("--only", help="comma-separated source ids")
    args = ap.parse_args()

    cfg = load_yaml("sources.yaml")
    decided = decided_keys()
    candidates, failures = [], []
    for src in cfg["sources"]:
        if args.only and src["id"] not in args.only.split(","):
            continue
        state = load_state(src["id"])
        try:
            found = KINDS[src["kind"]](src, state)
        except (FetchError, ValueError, KeyError) as exc:
            failures.append(f"{src['id']}: {exc}")
            print(f"! {src['id']}: {exc}")
            continue
        state["checked"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        save_state(src["id"], state)
        found = [c for c in found if c["key"] not in decided]
        print(f"{src['id']}: {len(found)} new")
        if not args.bootstrap:
            candidates.extend(found)

    WORK_DIR.mkdir(exist_ok=True)
    (WORK_DIR / "candidates.json").write_text(json.dumps(candidates, indent=1, ensure_ascii=False))
    (WORK_DIR / "collect_failures.json").write_text(json.dumps(failures, indent=1))
    print(f"\n{len(candidates)} candidates, {len(failures)} sources failed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
