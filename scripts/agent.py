"""Review candidates with a drafting agent and an independent checking agent.

Every candidate ends in a decision the job makes itself: added, updated or skipped. Nothing is
left for a person. A candidate that cannot be settled in this run (the agent call failed, or the
checking agent could not load the source) is kept in state/pending.json and tried again in the next
run, up to MAX_ATTEMPTS runs, after which it is skipped with the reason.

Usage:
    python scripts/agent.py                   # review work/candidates.json and state/pending.json
    python scripts/agent.py --observed-scan   # also run the weekly search for unannounced changes
    python scripts/agent.py --dry-run         # show what would be sent, call no API

Reads:  work/candidates.json, state/pending.json, state/decisions.jsonl, data/events/,
        specs/02-inclusion-criteria.md, config/*.yaml
Writes: data/events/*.json (accepted events), state/decisions.jsonl (every outcome),
        state/pending.json (candidates to try again), work/notes.md (run notes), work/summary.json

Environment:
    CHANGEPOINTS_AGENT_BACKEND    copilot (default) or anthropic; see scripts/llm.py
    CHANGEPOINTS_TRIAGE_MODEL     model for the first pass that sets aside clearly unrelated candidates
    CHANGEPOINTS_DRAFT_MODEL      model for the drafting agent
    CHANGEPOINTS_VERIFY_MODEL     model for the checking agent (use a different model)
    CHANGEPOINTS_MAX_CANDIDATES   most candidates drafted in one run; default 40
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
MAX_ATTEMPTS = 3          # runs a candidate may be retried before it is skipped
TRIAGE_BATCH = 40         # candidates per first-pass call
TRIAGE_ROLES = {"official", "lead"}   # curated histories and searches always get a full review
PENDING_PATH = STATE_DIR / "pending.json"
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
                "decision": {"enum": ["include", "update", "skip"]},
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

TRIAGE_SCHEMA = {
        "type": "object", "additionalProperties": False,
        "required": ["items"],
        "properties": {"items": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["index", "review", "reason"],
            "properties": {
                "index": {"type": "integer"},
                "review": {"type": "boolean"},
                "reason": {"type": "string"},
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


def load_decisions() -> list[dict]:
    p = STATE_DIR / "decisions.jsonl"
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def precedent(decisions: list[dict], source_id: str | None = None, recent: int = 40, same: int = 30) -> str:
    """Earlier decisions the agents should stay consistent with: every addition or update, the
    latest decisions from the same source, and the latest decisions overall."""
    picked = [r for r in decisions if r["decision"] in ("added", "updated")]
    if source_id:
        picked += [r for r in decisions if r["key"].split(":")[0] == source_id][-same:]
    picked += decisions[-recent:]
    seen, lines = set(), []
    for r in sorted(picked, key=lambda r: r["date"]):
        if id(r) in seen:
            continue
        seen.add(id(r))
        ids = f" -> {', '.join(r['event_ids'])}" if r.get("event_ids") else ""
        lines.append(f"{r['date']} | {r['decision']} | {r['key'].split(':')[0]}{ids} | {r['reason'][:280]}")
    return "\n".join(lines) or "(none yet)"


def load_pending() -> dict[str, dict]:
    if PENDING_PATH.exists():
        return {p["candidate"]["key"]: p for p in json.loads(PENDING_PATH.read_text())}
    return {}


def save_pending(pending: dict[str, dict]) -> None:
    STATE_DIR.mkdir(exist_ok=True)
    PENDING_PATH.write_text(json.dumps(list(pending.values()), indent=1, ensure_ascii=False) + "\n")


def triage(candidates: list[dict], criteria: str, decisions: list[dict]) -> dict[str, str]:
    """First pass over many candidates in one call. Returns {key: reason} for candidates that are
    clearly outside the criteria, so the drafting agent is not called for them."""
    pool = [c for c in candidates if c["role"] in TRIAGE_ROLES]
    if not pool:
        return {}
    system = (ROOT / "prompts" / "triage.md").read_text().replace("{today}", today()) \
        .replace("{criteria}", criteria).replace("{precedent}", precedent(decisions, recent=80))
    out: dict[str, str] = {}
    for start in range(0, len(pool), TRIAGE_BATCH):
        batch = pool[start:start + TRIAGE_BATCH]
        listing = "\n\n".join(
            f"[{i}] Source: {c['source_id']} ({c['role']})\nTitle: {c['title']}\nLink: {c['link']}\n"
            f"Published: {c['published']}\nText: {c['text'][:900]}" for i, c in enumerate(batch))
        try:
            result = llm.run_json("triage", system, "Candidates:\n\n" + listing, TRIAGE_SCHEMA)
        except Exception as exc:  # noqa: BLE001 - without a first pass, every candidate gets a full review
            print(f"triage failed, reviewing this batch in full: {exc}", file=sys.stderr)
            continue
        for item in result.get("items", []):
            if not item["review"] and 0 <= item["index"] < len(batch):
                out[batch[item["index"]]["key"]] = item["reason"]
    return out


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
    decisions = load_decisions()
    decided = {r["key"] for r in decisions}

    # Candidates carried over from earlier runs come first, then this run's new ones.
    pending = {k: v for k, v in load_pending().items() if k not in decided}
    cpath = WORK_DIR / "candidates.json"
    fresh = json.loads(cpath.read_text()) if cpath.exists() else []
    if args.observed_scan:
        fresh += observed_candidates(cfg)
    for c in fresh:
        if c["key"] not in decided and c["key"] not in pending:
            pending[c["key"]] = {"candidate": c, "attempts": 0, "last_reason": ""}

    criteria = (ROOT / "specs" / "02-inclusion-criteria.md").read_text()
    allowed = (ROOT / "config" / "allowed_sources.yaml").read_text()
    summary = {"reviewed": 0, "triaged_out": 0, "added": [], "updated": [], "skipped": 0,
               "retry": 0, "gave_up": 0, "deferred": 0}
    retry_notes: list[str] = []

    if args.dry_run or not llm.available():
        reason = "dry run" if args.dry_run else f"the {llm.BACKEND} agent backend is not available"
        print(f"{reason}: {len(pending)} candidates kept for the next run.")
        if not args.dry_run:
            save_pending(pending)
        retry_notes = [f"- {p['candidate']['title']} ({p['candidate']['source_id']}): not reviewed, {reason}"
                       for p in pending.values()]
        write_outputs(retry_notes, summary)
        return 0

    # First pass: set aside candidates that clearly fall outside the criteria, in a few calls.
    out_of_scope = triage([p["candidate"] for p in pending.values()], criteria, decisions)
    for key, why in out_of_scope.items():
        log_decision(key, "skipped", f"first pass: {why}")
        summary["triaged_out"] += 1
        pending.pop(key, None)

    order = {"official": 0, "curated": 1, "search": 2, "lead": 3}
    queue = sorted(pending.values(), key=lambda p: (order.get(p["candidate"]["role"], 3), -p["attempts"]))
    summary["deferred"] = max(0, len(queue) - MAX_CANDIDATES)

    for item in queue[:MAX_CANDIDATES]:
        if llm.agent_down:
            break
        c = item["candidate"]
        summary["reviewed"] += 1
        events = load_events()
        system = (ROOT / "prompts" / "draft.md").read_text().replace("{today}", today()) \
            .replace("{criteria}", criteria).replace("{allowed}", allowed) \
            .replace("{events_index}", events_index(events)) \
            .replace("{precedent}", precedent(load_decisions(), c["source_id"]))
        try:
            result = llm.run_json("draft", system, candidate_message(c), DRAFT_SCHEMA)
        except Exception as exc:  # noqa: BLE001 - one bad candidate must not stop the run
            settle_retry(item, pending, summary, retry_notes, f"drafting failed: {exc}")
            continue

        ids, outcomes, retry = [], [], []
        for d in result.get("decisions", []):
            if d["decision"] == "skip":
                outcomes.append(f"skip: {d['reason']}")
            elif d["decision"] == "update" and d.get("existing_event_id") and d.get("update"):
                outcome, new_id = apply_update(d, events, rules, criteria, allowed,
                                               lead_text=c["text"] if c["role"] == "lead" else "")
                outcomes.append(outcome)
                if new_id:
                    ids.append(new_id); summary["updated"].append(new_id)
                elif outcome.startswith("retry"):
                    retry.append(outcome)
            elif d["decision"] == "include" and d.get("event"):
                try:
                    outcome, ev = add_event(d["event"], events, rules, criteria, allowed, system,
                                            lead_text=c["text"] if c["role"] == "lead" else "",
                                            credit=credits.get(c["source_id"]))
                except Exception as exc:  # noqa: BLE001
                    outcome, ev = f"retry: checking failed: {exc}", None
                outcomes.append(outcome)
                if ev:
                    ids.append(ev["id"]); summary["added"].append(ev["id"]); events.append(ev)
                elif outcome.startswith("retry"):
                    retry.append(outcome)
        print(f"{c['source_id']}: {' | '.join(outcomes)[:200]}")

        # Retry only when nothing was settled, so an addition from this candidate is not drafted twice.
        if retry and not ids:
            settle_retry(item, pending, summary, retry_notes, " | ".join(retry))
            continue
        label = "added" if any(o.startswith("added") for o in outcomes) else \
                "updated" if any(o.startswith("updated") for o in outcomes) else "skipped"
        if label == "skipped":
            summary["skipped"] += 1
        log_decision(c["key"], label, " | ".join(outcomes) or "no decisions returned", ids)
        pending.pop(c["key"], None)

    if llm.agent_down:
        retry_notes.append(f"- The agent stopped answering (for example, the monthly allowance ran out). "
                           f"{len(pending)} candidates wait for the next run and lose no attempts.")
    # Candidates past the per-run limit stay in pending.json without counting an attempt.
    save_pending(pending)
    write_outputs(retry_notes, summary)
    return 0


def settle_retry(item: dict, pending: dict, summary: dict, notes: list[str], reason: str) -> None:
    """Keep a candidate for the next run, or skip it for good once it has used its attempts."""
    c = item["candidate"]
    if llm.agent_down:  # the agent is unavailable, so this is not a failed attempt on the candidate
        pending[c["key"]] = item
        return
    item["attempts"] += 1
    item["last_reason"] = reason[:500]
    if item["attempts"] >= MAX_ATTEMPTS:
        log_decision(c["key"], "skipped", f"could not be settled in {MAX_ATTEMPTS} runs: {reason}")
        pending.pop(c["key"], None)
        summary["gave_up"] += 1
        notes.append(f"- {c['title']} ({c['source_id']}): skipped after {MAX_ATTEMPTS} runs: {reason[:300]}")
    else:
        pending[c["key"]] = item
        summary["retry"] += 1
        notes.append(f"- {c['title']} ({c['source_id']}): will try again next run "
                     f"(attempt {item['attempts']} of {MAX_ATTEMPTS}): {reason[:300]}")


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


def verify(ev: dict, others: list[dict], criteria: str, allowed: str, note: str = "") -> dict:
    system = (ROOT / "prompts" / "verify.md").read_text().replace("{today}", today()) \
        .replace("{criteria}", criteria).replace("{allowed}", allowed) \
        .replace("{nearby}", nearby(others, ev["start"]))
    return llm.run_json("verify", system, note + json.dumps(ev, indent=1), VERIFY_SCHEMA)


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

    verdict = verify(ev, events, criteria, allowed, "Check this proposed event.\n\n")
    if verdict["verdict"] == "pass" and all(verdict["checks"].values()):
        write_event(ev)
        return f"added {ev['id']}", ev
    if verdict["verdict"] == "unsure":
        return f"retry: the checker could not confirm the source: {'; '.join(verdict['problems'])}", None
    return f"rejected by checker: {'; '.join(verdict['problems'])}", None


def apply_update(d: dict, events, rules, criteria, allowed, lead_text: str = "") -> tuple[str, str | None]:
    """Apply a change to an existing event. Returns (outcome, event id when written)."""
    ev = next((e for e in events if e["id"] == d["existing_event_id"]), None)
    if not ev:
        return f"update target {d['existing_event_id']} not found", None
    new = {k: v for k, v in ev.items() if not k.startswith("_")}
    upd = d["update"]
    if upd.get("end"):
        new["end"] = upd["end"]
    if upd.get("summary"):
        new["summary"] = upd["summary"]
        borrowed = lead_problems(new, lead_text)
        if borrowed:
            return f"update dropped: {borrowed[0]}", None
    if upd.get("source_url"):
        new["source"] = {**new["source"], "url": upd["source_url"]}
    if upd.get("start") and upd["start"] != new["start"]:
        # The id begins with the start date, so a corrected start date gives the event a new id and file.
        new["start"] = upd["start"]
        new["id"] = upd["start"] + ev["id"][len(ev["start"]):]
    new["last_verified"] = today()
    others = [e for e in events if e["id"] != ev["id"]]
    problems = check_event(new, rules, others, check_links=False)
    if problems:
        return f"update dropped after validation: {'; '.join(problems)}", None
    verdict = verify(new, others, criteria, allowed,
                     "Check this updated event. The update reason was: " + d["reason"] + "\n\n")
    if verdict["verdict"] == "pass":
        write_event(new)
        if new["id"] != ev["id"]:
            ev["_path"].unlink(missing_ok=True)
            return f"updated {ev['id']} (now {new['id']})", new["id"]
        return f"updated {ev['id']}", new["id"]
    if verdict["verdict"] == "unsure":
        return f"retry: the checker could not confirm the update: {'; '.join(verdict['problems'])}", None
    return f"update rejected by checker: {'; '.join(verdict['problems'])}", None


def write_outputs(retry_notes: list[str], summary: dict) -> None:
    WORK_DIR.mkdir(exist_ok=True)
    failures_path = WORK_DIR / "collect_failures.json"
    failures = json.loads(failures_path.read_text()) if failures_path.exists() else []
    lines = []
    if retry_notes:
        lines += ["## Candidates carried to the next run or given up", "", *retry_notes, ""]
    if failures:
        lines += ["## Sources that failed to load", "", *[f"- {f}" for f in failures], ""]
    (WORK_DIR / "notes.md").write_text("\n".join(lines))
    (WORK_DIR / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    sys.exit(main())
