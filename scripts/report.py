"""Write the report for one update run.

Run after `git add data state docs` and before the commit. Reads the staged changes to data/events,
work/summary.json (from agent.py) and work/needs_review.md, and writes:

    work/report.md        the issue body and job summary
    work/report_title.txt the issue title and commit message

It also sets GitHub Actions outputs:
    notify  true when the run added, changed or removed events, has items for a person, or is the
            weekly check-in (Mondays), so a quiet week still produces one message
    close   true when nothing needs a person, so the issue can be closed after it is created
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import ROOT, SITE_URL, WORK_DIR  # noqa: E402

IGNORED_FIELDS = {"last_verified"}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False).stdout


def staged_event_changes() -> dict[str, list[str]]:
    changes: dict[str, list[str]] = {"A": [], "M": [], "D": []}
    for line in git("diff", "--cached", "--name-status", "--", "data/events").splitlines():
        status, path = line.split("\t")[0][0], line.split("\t")[-1]
        changes.setdefault(status, []).append(path)
    return changes


def changed_fields(path: str) -> list[str]:
    try:
        old = json.loads(git("show", f"HEAD:{path}"))
        new = json.loads((ROOT / path).read_text())
    except (json.JSONDecodeError, FileNotFoundError):
        return []
    return [k for k in new if k not in IGNORED_FIELDS and old.get(k) != new.get(k)]


def event_line(ev: dict) -> str:
    when = ev["start"] if not ev.get("end") else f"{ev['start']} to {ev['end']}"
    return (f"- {when}: [{ev['title']}]({ev['source']['url']}) ({', '.join(ev['platforms'])}; "
            f"{ev['category']}; {ev['impact']} impact). [Feed entry]({SITE_URL}/#{ev['id']})")


def main() -> int:
    today = dt.datetime.now(dt.timezone.utc).date()
    summary_path = WORK_DIR / "summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    review_path = WORK_DIR / "needs_review.md"
    review_md = review_path.read_text().strip() if review_path.exists() else ""
    review_count = sum(1 for line in review_md.splitlines() if line.startswith("- "))

    changes = staged_event_changes()
    added = [json.loads((ROOT / p).read_text()) for p in changes["A"]]
    updated = [(json.loads((ROOT / p).read_text()), changed_fields(p)) for p in changes["M"]]
    removed = [pathlib.Path(p).stem for p in changes["D"]]

    title = f"Feed update {today}: {len(added)} added, {len(updated)} updated"
    if removed:
        title += f", {len(removed)} removed"
    if review_count:
        title += f", {review_count} to review"

    run_url = ""
    if os.environ.get("GITHUB_RUN_ID"):
        run_url = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/"
                   f"{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}")

    lines = [f"# {title}", ""]
    lines.append(f"Candidates reviewed: {summary.get('reviewed', 0)}. Skipped as out of scope or duplicate: "
                 f"{summary.get('skipped', 0)}. Left for the next run: {summary.get('deferred', 0)}.")
    if run_url:
        lines.append(f"Job log: {run_url}")
    lines.append("")
    if added:
        lines += ["## Added", "", *[event_line(e) for e in added], ""]
    if updated:
        lines += ["## Updated", ""]
        lines += [f"{event_line(e)}. Changed: {', '.join(f) or 'formatting only'}." for e, f in updated]
        lines.append("")
    if removed:
        lines += ["## Removed", "", *[f"- {i}" for i in removed], ""]
    if review_md:
        lines += [review_md, ""]
    if not (added or updated or removed or review_md):
        lines += ["No events were added or changed in this run.", ""]
    lines.append("Every decision, including skipped candidates and the reason, is logged in "
                 "`state/decisions.jsonl`.")

    report = "\n".join(lines) + "\n"
    WORK_DIR.mkdir(exist_ok=True)
    (WORK_DIR / "report.md").write_text(report)
    (WORK_DIR / "report_title.txt").write_text(title + "\n")

    weekly = today.isoweekday() == 1
    notify = bool(added or updated or removed or review_md or weekly)
    close = notify and not review_md
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
            fh.write(f"notify={str(notify).lower()}\nclose={str(close).lower()}\n")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fh:
            fh.write(report)
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
