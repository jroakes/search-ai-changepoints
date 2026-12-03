"""Review candidates with a drafting agent and an independent checking agent.

Usage:
    python scripts/agent.py                   # review work/candidates.json
    python scripts/agent.py --observed-scan   # also run the weekly search for unannounced changes
    python scripts/agent.py --dry-run         # show what would be sent, call no API

Reads:  work/candidates.json, data/events/, specs/02-inclusion-criteria.md, config/*.yaml
Writes: data/events/*.json (accepted events), state/decisions.jsonl (every outcome),
        work/needs_review.md (items for a person), work/summary.json (run totals)

Environment:
    ANTHROPIC_API_KEY             required unless --dry-run
    CHANGEPOINTS_DRAFT_MODEL      default claude-sonnet-5-5
    CHANGEPOINTS_VERIFY_MODEL     default claude-opus-5-5
    CHANGEPOINTS_MAX_CANDIDATES   default 40
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import (ROOT, STATE_DIR, WORK_DIR, FetchError, derive_filters, fetch, load_events, load_yaml,  # noqa: E402
                    today, write_event)
from validate import check_event  # noqa: E402

DRAFT_MODEL = os.environ.get("CHANGEPOINTS_DRAFT_MODEL") or "claude-sonnet-5-5"
VERIFY_MODEL = os.environ.get("CHANGEPOINTS_VERIFY_MODEL") or "claude-opus-5-5"
MAX_CANDIDATES = int(os.environ.get("CHANGEPOINTS_MAX_CANDIDATES") or 40)
MAX_TURNS = 24
SCHEMA = json.loads((ROOT / "schema" / "event.schema.json").read_text())["properties"]

# ---------------- output formats ----------------

EVENT_FIELDS = {
    "type": "object", "additionalProperties": False,
    "required": ["title", "summary", "company", "products", "category", "start", "end", "announced",
                 "date_precision", "evidence", "impact", "regions", "source_url", "source_publisher",
                 "additional_sources"],
    "properties": {
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "company": SCHEMA["company"],
        "products": {"type": "array", "items": SCHEMA["products"]["items"]},
        "category": SCHEMA["category"],
        "start": {"type": "string", "description": "YYYY-MM-DD"},
        "end": {"type": ["string", "null"], "description": "YYYY-MM-DD or null"},
        "announced": {"type": "string", "description": "YYYY-MM-DD"},
        "date_precision": SCHEMA["date_precision"],
        "evidence": SCHEMA["evidence"],
        "impact": SCHEMA["impact"],
        "regions": {"type": "array", "items": {"type": "string"}},
        "source_url": {"type": "string"},
        "source_publisher": {"type": "string"},
        "additional_sources": {"type": "array", "items": {"type": "string"}},
    },
}

DRAFT_FORMAT = {
    "type": "json_schema",
    "schema": {
        "type": "object", "additionalProperties": False,
        "required": ["decisions"],
        "properties": {"decisions": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["decision", "reason", "event", "existing_event_id", "update"],
            "properties": {
                "decision": {"enum": ["include", "update", "skip", "needs_review"]},
                "reason": {"type": "string"},
                "event": {"anyOf": [EVENT_FIELDS, {"type": "null"}]},
                "existing_event_id": {"type": ["string", "null"]},
                "update": {"anyOf": [{
                    "type": "object", "additionalProperties": False,
                    "required": ["start", "end", "summary", "source_url"],
                    "properties": {
                        "start": {"type": ["string", "null"]},
                        "end": {"type": ["string", "null"]},
                        "summary": {"type": ["string", "null"]},
                        "source_url": {"type": ["string", "null"]},
                    }}, {"type": "null"}]},
            }}}},
    },
}

VERIFY_FORMAT = {
    "type": "json_schema",
    "schema": {
        "type": "object", "additionalProperties": False,
        "required": ["verdict", "checks", "problems"],
        "properties": {
            "verdict": {"enum": ["pass", "fail", "unsure"]},
            "checks": {
                "type": "object", "additionalProperties": False,
                "required": ["source_is_allowed", "source_supports_event", "dates_match", "meets_criteria",
                             "not_duplicate", "summary_accurate", "follows_style"],
                "properties": {k: {"type": "boolean"} for k in [
                    "source_is_allowed", "source_supports_event", "dates_match", "meets_criteria",
                    "not_duplicate", "summary_accurate", "follows_style"]},
            },
            "problems": {"type": "array", "items": {"type": "string"}},
        },
    },
}

FETCH_TOOL = {
    "name": "fetch_page",
    "description": ("Fetch a web page and return its visible text. Use this when web_fetch fails or the "
                    "site refuses automated requests. Returns at most 20,000 characters."),
    "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
}
SERVER_TOOLS = [
    {"type": "web_search_20260318", "name": "web_search", "max_uses": 5},
    {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 8},
]

# ---------------- agent loop ----------------


def run_agent(client, model: str, system: str, user: str, output_format: dict) -> dict:
    """Run one agent turn to completion, handling server tool pauses and the local fetch tool."""
    messages = [{"role": "user", "content": user}]
    for _ in range(MAX_TURNS):
        resp = client.messages.create(
            model=model, max_tokens=8000, system=system, messages=messages,
            tools=[*SERVER_TOOLS, FETCH_TOOL], output_config={"format": output_format},
        )
        if resp.stop_reason in ("pause_turn", "tool_use"):
            # A paused turn continues in the same assistant message.
            if messages[-1]["role"] == "assistant":
                messages[-1]["content"] = [*messages[-1]["content"], *resp.content]
            else:
                messages.append({"role": "assistant", "content": list(resp.content)})
        if resp.stop_reason == "pause_turn":
            continue
        if resp.stop_reason == "tool_use":
            results = []
            for block in resp.content:
                if block.type == "tool_use" and block.name == "fetch_page":
                    try:
                        _, text = fetch(block.input["url"], as_text=True)
                        content = text[:20000]
                    except FetchError as exc:
                        content = f"Could not load the page: {exc}"
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": content})
            messages.append({"role": "user", "content": results})
            continue
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        return json.loads(text)
    raise RuntimeError("agent did not finish within the turn limit")


# ---------------- helpers ----------------


def events_index(events: list[dict]) -> str:
    return "\n".join(f"{e['id']} | {e['start']} | {e['company']} | {e['category']} | {e['title']}"
                     for e in sorted(events, key=lambda e: e["start"]))


def nearby(events: list[dict], start: str, days: int = 21) -> str:
    try:
        d = dt.date.fromisoformat(start)
    except ValueError:
        return events_index(events[-60:])
    near = [e for e in events if abs((dt.date.fromisoformat(e["start"]) - d).days) <= days]
    return "\n".join(json.dumps({k: e[k] for k in ("id", "start", "end", "company", "products", "category",
                                                   "title", "summary")}) for e in near) or "(none)"


def to_event(draft: dict) -> dict:
    slug = re.sub(r"[^a-z0-9]+", "-", draft["title"].lower()).strip("-")[:60].strip("-")
    platforms, search_types = derive_filters(draft["products"])
    return {
        "id": f"{draft['start']}-{slug}",
        "title": draft["title"].strip(),
        "summary": draft["summary"].strip(),
        "company": draft["company"],
        "platforms": platforms,
        "search_types": search_types,
        "products": draft["products"],
        "category": draft["category"],
        "start": draft["start"],
        "end": draft["end"] or None,
        "announced": draft["announced"],
        "date_precision": draft["date_precision"],
        "evidence": draft["evidence"],
        "impact": draft["impact"],
        "regions": draft["regions"],
        "source": {"url": draft["source_url"], "publisher": draft["source_publisher"]},
        "additional_sources": draft["additional_sources"],
        "added": today(),
        "last_verified": today(),
    }


def log_decision(key: str, decision: str, reason: str, ids: list[str] | None = None) -> None:
    STATE_DIR.mkdir(exist_ok=True)
    with (STATE_DIR / "decisions.jsonl").open("a") as fh:
        fh.write(json.dumps({"key": key, "date": today(), "decision": decision, "reason": reason[:500],
                             "event_ids": ids or []}, ensure_ascii=False) + "\n")


def candidate_message(c: dict) -> str:
    role = {
        "lead": "This candidate comes from a third-party tracker. Use it only as a pointer; find and link the "
                "vendor's own page.",
        "curated": "This candidate comes from a human-curated Google update history. Include only updates the "
                   "history marks as confirmed by Google. Link Google's own page (Search Central blog, The Keyword, "
                   "Status Dashboard, Search Central Community or an official Google X account) when one exists; "
                   "otherwise set evidence to curated and link the history page.",
    }.get(c["role"], "This candidate comes from the vendor's own channel.")
    return (f"{role}\n\nSource: {c['source_id']} ({c['source_url']})\nTitle: {c['title']}\nLink: {c['link']}\n"
            f"Published: {c['published']}\n\nText:\n{c['text']}")


def observed_candidates(cfg: dict) -> list[dict]:
    scan = cfg.get("observed_scan", {})
    return [{"key": f"observed-scan:{today()}:{i}", "source_id": "observed-scan", "source_url": "",
             "role": "search", "company": "various", "title": f"Search for unannounced changes: {q}",
             "link": "", "published": today(), "found": today(),
             "text": (f"Search the web for changes from the last {scan.get('every_days', 7) + 7} days matching: "
                      f"\"{q}\". Propose only changes that meet the evidence rule for observed events, or "
                      "announced changes missing from the existing events.")}
            for i, q in enumerate(scan.get("queries", []))]


# ---------------- main ----------------


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--observed-scan", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = load_yaml("sources.yaml")
    rules = load_yaml("allowed_sources.yaml")
    cpath = WORK_DIR / "candidates.json"
    candidates = json.loads(cpath.read_text()) if cpath.exists() else []
    if args.observed_scan:
        candidates += observed_candidates(cfg)
    order = {"official": 0, "curated": 1, "search": 2, "lead": 3}
    candidates.sort(key=lambda c: order.get(c["role"], 3))
    deferred = candidates[MAX_CANDIDATES:]
    candidates = candidates[:MAX_CANDIDATES]

    criteria = (ROOT / "specs" / "02-inclusion-criteria.md").read_text()
    allowed = (ROOT / "config" / "allowed_sources.yaml").read_text()
    review, summary = [], {"reviewed": 0, "added": [], "updated": [], "skipped": 0, "review": 0,
                           "deferred": len(deferred)}

    if args.dry_run or not os.environ.get("ANTHROPIC_API_KEY"):
        for c in candidates + deferred:
            review.append(f"- **{c['title']}** ({c['source_id']}): {c['link']} (not reviewed: no API key)")
        print(f"Dry run: {len(candidates)} candidates would be reviewed, {len(deferred)} deferred.")
        write_outputs(review, summary)
        return 0

    import anthropic
    client = anthropic.Anthropic()

    for c in candidates:
        summary["reviewed"] += 1
        events = load_events()
        system = (ROOT / "prompts" / "draft.md").read_text().replace("{today}", today()) \
            .replace("{criteria}", criteria).replace("{allowed}", allowed) \
            .replace("{events_index}", events_index(events))
        try:
            result = run_agent(client, DRAFT_MODEL, system, candidate_message(c), DRAFT_FORMAT)
        except Exception as exc:  # noqa: BLE001 - one bad candidate must not stop the run
            review.append(f"- **{c['title']}** ({c['source_id']}): drafting failed: {exc}")
            summary["review"] += 1
            continue

        ids, outcomes = [], []
        for d in result.get("decisions", []):
            if d["decision"] == "skip":
                outcomes.append(f"skip: {d['reason']}")
                summary["skipped"] += 1
            elif d["decision"] == "needs_review":
                review.append(f"- **{c['title']}** ({c['link'] or c['source_id']}): {d['reason']}")
                outcomes.append(f"needs_review: {d['reason']}")
                summary["review"] += 1
            elif d["decision"] == "update" and d.get("existing_event_id") and d.get("update"):
                outcome = apply_update(client, d, events, rules, criteria, allowed)
                outcomes.append(outcome)
                if outcome.startswith("updated"):
                    ids.append(d["existing_event_id"]); summary["updated"].append(d["existing_event_id"])
                else:
                    review.append(f"- **{c['title']}**: proposed update to {d['existing_event_id']}: {outcome}")
                    summary["review"] += 1
            elif d["decision"] == "include" and d.get("event"):
                outcome, ev = add_event(client, d["event"], events, rules, criteria, allowed, system)
                outcomes.append(outcome)
                if ev:
                    ids.append(ev["id"]); summary["added"].append(ev["id"]); events.append(ev)
                elif outcome.startswith("unsure"):
                    review.append(f"- **{d['event']['title']}** ({d['event']['source_url']}): {outcome}")
                    summary["review"] += 1
        label = ("added" if any(o.startswith("added") for o in outcomes) else
                 "updated" if any(o.startswith("updated") for o in outcomes) else
                 "needs_review" if any(o.startswith(("needs_review", "unsure")) for o in outcomes) else "skipped")
        log_decision(c["key"], label, " | ".join(outcomes) or "no decisions returned", ids)
        print(f"{c['source_id']}: {' | '.join(outcomes)[:200]}")

    # Deferred candidates are not logged, so the next run picks them up.
    write_outputs(review, summary)
    return 0


def add_event(client, draft: dict, events, rules, criteria, allowed, draft_system) -> tuple[str, dict | None]:
    ev = to_event(draft)
    problems = check_event(ev, rules, events, check_links=False)
    if problems:
        fix = run_agent(client, DRAFT_MODEL, draft_system,
                        "Correct this event so it passes these checks, or return skip if it cannot.\n\n"
                        f"Event:\n{json.dumps(draft, indent=1)}\n\nProblems:\n- " + "\n- ".join(problems),
                        DRAFT_FORMAT)
        fixed = next((d for d in fix.get("decisions", []) if d["decision"] == "include" and d.get("event")), None)
        if not fixed:
            return f"dropped after validation: {'; '.join(problems)}", None
        ev = to_event(fixed["event"])
        problems = check_event(ev, rules, events, check_links=False)
        if problems:
            return f"dropped after validation: {'; '.join(problems)}", None

    system = (ROOT / "prompts" / "verify.md").read_text().replace("{today}", today()) \
        .replace("{criteria}", criteria).replace("{allowed}", allowed) \
        .replace("{nearby}", nearby(events, ev["start"]))
    verdict = run_agent(client, VERIFY_MODEL, system,
                        "Check this proposed event.\n\n" + json.dumps(ev, indent=1), VERIFY_FORMAT)
    if verdict["verdict"] == "pass" and all(verdict["checks"].values()):
        write_event(ev)
        return f"added {ev['id']}", ev
    label = "unsure" if verdict["verdict"] == "unsure" else "rejected by checker"
    return f"{label}: {'; '.join(verdict['problems'])}", None


def apply_update(client, d: dict, events, rules, criteria, allowed) -> str:
    ev = next((e for e in events if e["id"] == d["existing_event_id"]), None)
    if not ev:
        return f"update target {d['existing_event_id']} not found"
    new = {k: v for k, v in ev.items() if not k.startswith("_")}
    upd = d["update"]
    if upd.get("end"): new["end"] = upd["end"]
    if upd.get("summary"): new["summary"] = upd["summary"]
    if upd.get("source_url"): new["source"] = {**new["source"], "url": upd["source_url"]}
    if upd.get("start") and upd["start"] != new["start"]:
        return "start date changes need a person (the event id contains the date)"
    new["last_verified"] = today()
    others = [e for e in events if e["id"] != ev["id"]]
    problems = check_event({**new, "_path": ev["_path"]}, rules, others, check_links=False)
    if problems:
        return f"update failed validation: {'; '.join(problems)}"
    system = (ROOT / "prompts" / "verify.md").read_text().replace("{today}", today()) \
        .replace("{criteria}", criteria).replace("{allowed}", allowed) \
        .replace("{nearby}", nearby(others, new["start"]))
    verdict = run_agent(client, VERIFY_MODEL, system,
                        "Check this updated event. The update reason was: " + d["reason"] + "\n\n"
                        + json.dumps(new, indent=1), VERIFY_FORMAT)
    if verdict["verdict"] == "pass":
        write_event(new)
        return f"updated {ev['id']}"
    return f"update {verdict['verdict']}: {'; '.join(verdict['problems'])}"


def write_outputs(review: list[str], summary: dict) -> None:
    WORK_DIR.mkdir(exist_ok=True)
    failures_path = WORK_DIR / "collect_failures.json"
    failures = json.loads(failures_path.read_text()) if failures_path.exists() else []
    lines = []
    if review:
        lines += ["## Candidates for a person to review", "", *review, ""]
    if failures:
        lines += ["## Sources that failed to load", "", *[f"- {f}" for f in failures], ""]
    (WORK_DIR / "needs_review.md").write_text("\n".join(lines))
    (WORK_DIR / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    sys.exit(main())
