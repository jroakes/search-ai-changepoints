"""Review candidates with a drafting agent and an independent checking agent.

Usage:
    python scripts/agent.py                   # review work/candidates.json
    python scripts/agent.py --observed-scan   # also run the weekly search for unannounced changes
    python scripts/agent.py --dry-run         # show what would be sent, call no API

Reads:  work/candidates.json, data/events/, specs/02-inclusion-criteria.md, config/*.yaml
Writes: data/events/*.json (accepted events), state/decisions.jsonl (every outcome),
        work/needs_review.md (items for a person), work/summary.json (run totals)

Environment:
    CHANGEPOINTS_AGENT_BACKEND    copilot (default) or anthropic; see scripts/llm.py
    CHANGEPOINTS_DRAFT_MODEL      model for the drafting agent
    CHANGEPOINTS_VERIFY_MODEL     model for the checking agent (use a different model)
    CHANGEPOINTS_MAX_CANDIDATES   default 40
    SCRAPINGBEE_API_KEY           web search and pages that refuse direct requests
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
from common import (ROOT, STATE_DIR, WORK_DIR, derive_filters, load_events, load_yaml,  # noqa: E402
                    today, write_event)
from validate import check_event  # noqa: E402
from common import borrowed_wording  # noqa: E402

# A drafted title and summary may not reuse a third-party lead's wording. Short runs such as
# model names are expected; long shared runs or a high share of shared phrases are not.
LEAD_MAX_SHARE = 0.25
LEAD_MAX_RUN = 10
import llm  # noqa: E402

MAX_CANDIDATES = int(os.environ.get("CHANGEPOINTS_MAX_CANDIDATES") or 40)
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

DRAFT_SCHEMA = {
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
}

VERIFY_SCHEMA = {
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
}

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
    # Trackers and histories that point us to an event are credited on it (found_via).
    credits = {src["id"]: {"name": src["credit_name"], "url": src["credit_url"]}
               for src in cfg.get("sources", []) if src.get("credit_url")}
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

    if args.dry_run or not llm.available():
        reason = "dry run" if args.dry_run else f"the {llm.BACKEND} agent backend is not available"
        for c in candidates + deferred:
            review.append(f"- **{c['title']}** ({c['source_id']}): {c['link']} (not reviewed: {reason})")
        print(f"Dry run: {len(candidates)} candidates would be reviewed, {len(deferred)} deferred.")
        write_outputs(review, summary)
        return 0

    for c in candidates:
        summary["reviewed"] += 1
        events = load_events()
        system = (ROOT / "prompts" / "draft.md").read_text().replace("{today}", today()) \
            .replace("{criteria}", criteria).replace("{allowed}", allowed) \
            .replace("{events_index}", events_index(events))
        try:
            result = llm.run_json("draft", system, candidate_message(c), DRAFT_SCHEMA)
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
                outcome = apply_update(d, events, rules, criteria, allowed,
                                       lead_text=c["text"] if c["role"] == "lead" else "")
                outcomes.append(outcome)
                if outcome.startswith("updated"):
                    ids.append(d["existing_event_id"]); summary["updated"].append(d["existing_event_id"])
                else:
                    review.append(f"- **{c['title']}**: proposed update to {d['existing_event_id']}: {outcome}")
                    summary["review"] += 1
            elif d["decision"] == "include" and d.get("event"):
                outcome, ev = add_event(d["event"], events, rules, criteria, allowed, system,
                                        lead_text=c["text"] if c["role"] == "lead" else "",
                                        credit=credits.get(c["source_id"]))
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


def lead_problems(ev: dict, lead_text: str) -> list[str]:
    if not lead_text:
        return []
    share, run = borrowed_wording(f"{ev['title']}. {ev['summary']}", lead_text)
    if share > LEAD_MAX_SHARE or len(run.split()) >= LEAD_MAX_RUN:
        return [f"the title or summary repeats wording from the third-party lead ({share:.0%} of phrases shared, "
                f"longest shared run: \"{run}\"). Rewrite both in new words from the vendor's own page."]
    return []


def with_credit(ev: dict, credit: dict | None) -> dict:
    if credit and not ev["source"]["url"].startswith(credit["url"]):
        ev["found_via"] = dict(credit)
    return ev


def add_event(draft: dict, events, rules, criteria, allowed, draft_system,
              lead_text: str = "", credit: dict | None = None) -> tuple[str, dict | None]:
    ev = with_credit(to_event(draft), credit)
    problems = check_event(ev, rules, events, check_links=False) + lead_problems(ev, lead_text)
    if problems:
        fix = llm.run_json("draft", draft_system,
                        "Correct this event so it passes these checks, or return skip if it cannot.\n\n"
                        f"Event:\n{json.dumps(draft, indent=1)}\n\nProblems:\n- " + "\n- ".join(problems),
                           DRAFT_SCHEMA)
        fixed = next((d for d in fix.get("decisions", []) if d["decision"] == "include" and d.get("event")), None)
        if not fixed:
            return f"dropped after validation: {'; '.join(problems)}", None
        ev = with_credit(to_event(fixed["event"]), credit)
        problems = check_event(ev, rules, events, check_links=False) + lead_problems(ev, lead_text)
        if problems:
            return f"dropped after validation: {'; '.join(problems)}", None

    system = (ROOT / "prompts" / "verify.md").read_text().replace("{today}", today()) \
        .replace("{criteria}", criteria).replace("{allowed}", allowed) \
        .replace("{nearby}", nearby(events, ev["start"]))
    verdict = llm.run_json("verify", system, "Check this proposed event.\n\n" + json.dumps(ev, indent=1),
                           VERIFY_SCHEMA)
    if verdict["verdict"] == "pass" and all(verdict["checks"].values()):
        write_event(ev)
        return f"added {ev['id']}", ev
    label = "unsure" if verdict["verdict"] == "unsure" else "rejected by checker"
    return f"{label}: {'; '.join(verdict['problems'])}", None


def apply_update(d: dict, events, rules, criteria, allowed, lead_text: str = "") -> str:
    ev = next((e for e in events if e["id"] == d["existing_event_id"]), None)
    if not ev:
        return f"update target {d['existing_event_id']} not found"
    new = {k: v for k, v in ev.items() if not k.startswith("_")}
    upd = d["update"]
    if upd.get("end"): new["end"] = upd["end"]
    if upd.get("summary"):
        new["summary"] = upd["summary"]
        borrowed = lead_problems(new, lead_text)
        if borrowed:
            return borrowed[0]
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
    verdict = llm.run_json("verify", system, "Check this updated event. The update reason was: "
                           + d["reason"] + "\n\n" + json.dumps(new, indent=1), VERIFY_SCHEMA)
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
