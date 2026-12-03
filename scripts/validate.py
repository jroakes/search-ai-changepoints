"""Check every event file against the schema and the feed rules.

Usage:
    python scripts/validate.py                 # all events
    python scripts/validate.py --check-links   # also request every source URL
    python scripts/validate.py data/events/x.json [...]

Exits with status 1 if any event fails. The same checks run in CI on every push
and inside the update job before anything is committed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import sys

import jsonschema

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import ROOT, classify_domain, derive_filters, fetch, FetchError, load_events, load_yaml  # noqa: E402

SCHEMA = json.loads((ROOT / "schema" / "event.schema.json").read_text())
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker())

# Writing rules for titles and summaries. See specs/inclusion-criteria.md.
STYLE_RULES = [
    (re.compile("—"), "contains an em dash"),
    (re.compile(r"\bhonest(ly)?\b", re.I), "uses the word 'honest'"),
    (re.compile(r"\b(revolutionary|game-?changing|cutting-edge|groundbreaking|unprecedented)\b", re.I),
     "uses promotional wording"),
    (re.compile(r"[\U0001F300-\U0001FAFF]"), "contains an emoji"),
    (re.compile(r"(?<![\w/'])(I|we|our|us)(?![\w/'])"), "is written in the first person"),
]


def title_overlap(a: str, b: str) -> float:
    """Share of words two titles have in common (Jaccard), ignoring case."""
    wa, wb = set(re.findall(r"[a-z0-9.]+", a.lower())), set(re.findall(r"[a-z0-9.]+", b.lower()))
    return len(wa & wb) / max(1, len(wa | wb))


def check_event(ev: dict, rules: dict, all_events: list[dict], check_links: bool) -> list[str]:
    problems = []
    clean = {k: v for k, v in ev.items() if not k.startswith("_")}
    for err in VALIDATOR.iter_errors(clean):
        problems.append(f"schema: {'/'.join(map(str, err.path)) or '(root)'}: {err.message}")
    if problems:
        return problems

    plats, types = derive_filters(ev["products"])
    if ev["platforms"] != plats or ev["search_types"] != types:
        problems.append(f"platforms and search_types must be {plats} and {types} for these products")

    path = ev.get("_path")
    if path and path.stem != ev["id"]:
        problems.append(f"file name {path.name} does not match id")
    if not ev["id"].startswith(ev["start"]):
        problems.append("id must begin with the start date")

    start = dt.date.fromisoformat(ev["start"])
    if ev["end"] and dt.date.fromisoformat(ev["end"]) < start:
        problems.append("end is before start")
    if dt.date.fromisoformat(ev["announced"]) > start + dt.timedelta(days=31):
        problems.append("announced date is more than a month after the start date")
    if start > dt.date.today() + dt.timedelta(days=1):
        problems.append("start date is in the future")

    urls = [ev["source"]["url"], *ev["additional_sources"]]
    for url in urls:
        kind = classify_domain(url, rules)
        if kind == "blocked":
            problems.append(f"links a blocked domain: {url}")
        elif kind == "unknown":
            problems.append(f"links a domain that is not on the allowed list: {url}")
        elif kind == "observed_only" and ev["evidence"] != "observed":
            problems.append(f"news or research source is allowed only for observed events: {url}")
        elif kind == "curated" and (ev["evidence"] != "curated" or ev["company"] != "Google"
                                    or ev["category"] not in ("ranking-update", "outage", "search-feature")):
            problems.append(f"curated update histories are allowed only for curated Google ranking events: {url}")
    if ev["evidence"] == "announced" and classify_domain(ev["source"]["url"], rules) not in ("official", "primary_record"):
        problems.append("announced events must use the vendor's own page as the main source")
    if ev["evidence"] == "curated" and classify_domain(ev["source"]["url"], rules) != "curated":
        problems.append("curated events must link a curated update history listed in allowed_sources.yaml")

    for field in ("title", "summary"):
        for pattern, message in STYLE_RULES:
            if pattern.search(ev[field]):
                problems.append(f"{field} {message}")

    for other in all_events:
        if other is ev or other["id"] == ev["id"]:
            continue
        if abs((dt.date.fromisoformat(other["start"]) - start).days) <= 3 and \
                title_overlap(other["title"], ev["title"]) >= 0.8:
            problems.append(f"looks like a duplicate of {other['id']}")

    if check_links:
        for url in urls:
            try:
                fetch(url, timeout=20)
            except FetchError as exc:
                # Paywalled news sites and some vendor pages refuse automated requests.
                # 401/403 counts as reachable; anything else is a broken link.
                if not re.search(r"direct (401|403)\b", str(exc)):
                    problems.append(f"link did not load: {exc}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--check-links", action="store_true")
    args = ap.parse_args()

    rules = load_yaml("allowed_sources.yaml")
    events = load_events()
    ids = [e["id"] for e in events]
    failures = 0
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        print(f"duplicate id: {dup}")
        failures += 1

    targets = events
    if args.files:
        wanted = {pathlib.Path(f).resolve() for f in args.files}
        targets = [e for e in events if e["_path"].resolve() in wanted]

    for ev in targets:
        problems = check_event(ev, rules, events, args.check_links)
        if problems:
            failures += 1
            print(f"\n{ev['_path'].relative_to(ROOT)}")
            for p in problems:
                print(f"  - {p}")
    print(f"\nChecked {len(targets)} events, {failures} with problems.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
