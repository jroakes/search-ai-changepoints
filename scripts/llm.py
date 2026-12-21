"""Run one agent task and return a JSON object that matches a schema.

Two backends, chosen with CHANGEPOINTS_AGENT_BACKEND:

    copilot (default)  GitHub Copilot CLI (`copilot -p ...`). In GitHub Actions it signs in with the
                       workflow's GITHUB_TOKEN when the job has the `copilot-requests: write`
                       permission, so no model key is needed. Usage counts against the repository
                       owner's Copilot plan. The agent searches and reads pages by running
                       scripts/tools.py and may also use the CLI's own web_fetch tool.
    anthropic          Claude API with server-side web search and web fetch. Needs ANTHROPIC_API_KEY.

Models: CHANGEPOINTS_TRIAGE_MODEL, CHANGEPOINTS_DRAFT_MODEL and CHANGEPOINTS_VERIFY_MODEL. Use different models for the two
roles so the checking agent does not share the drafting model's blind spots. If the Copilot CLI
rejects a model name, the run is repeated with the CLI's default model and a warning is printed.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

import jsonschema

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import ROOT, FetchError, fetch  # noqa: E402

BACKEND = (os.environ.get("CHANGEPOINTS_AGENT_BACKEND") or "copilot").lower()
DEFAULT_MODELS = {
    # Empty means the Copilot plan's default model. Copilot Free does not include premium models, so
    # name models only through CHANGEPOINTS_DRAFT_MODEL / CHANGEPOINTS_VERIFY_MODEL on a paid plan.
    "copilot": {"triage": "", "draft": "", "verify": ""},
    "anthropic": {"triage": "claude-haiku-5-5", "draft": "claude-sonnet-5-5", "verify": "claude-opus-5-5"},
}
COPILOT_TIMEOUT = 20 * 60


def model_for(role: str) -> str:
    env = os.environ.get(f"CHANGEPOINTS_{role.upper()}_MODEL")
    return env or DEFAULT_MODELS.get(BACKEND, {}).get(role, "")


def available() -> bool:
    if BACKEND == "anthropic":
        return bool(os.environ.get("ANTHROPIC_API_KEY"))
    return shutil.which("copilot") is not None


def run_json(role: str, system: str, user: str, schema: dict) -> dict:
    if BACKEND == "anthropic":
        return _run_anthropic(model_for(role), system, user, schema)
    return _run_copilot(model_for(role), system, user, schema)


# ---------------- Copilot CLI ----------------

TOOL_NOTE = """
## Tools

Run these commands in the shell to research. They are the only commands you may run.

- `python scripts/tools.py search "QUERY"` searches Google. Add `--news` for news results and
  `--range past_week` (or past_day, past_month, past_year) to limit by date. Google operators such as
  site: work.
- `python scripts/tools.py fetch URL` returns the visible text of a page. Use it when web_fetch fails.

You may also use the web_fetch tool. Do not create or edit files.
"""

OUTPUT_NOTE = """
## Output

Reply with one JSON object and nothing else: no explanation, no Markdown fences. It must match this
JSON Schema exactly:

{schema}
"""


def _extract_json(text: str) -> dict:
    fenced = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    candidates = fenced[::-1] if fenced else []
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    for c in candidates:
        try:
            return json.loads(c)
        except json.JSONDecodeError:
            continue
    raise ValueError("no JSON object in the response")


def _copilot_once(model: str, prompt: str) -> subprocess.CompletedProcess:
    cmd = ["copilot", "-p", prompt, "-s", "--no-ask-user",
           "--allow-tool=shell(python scripts/tools.py:*)", "--allow-tool=web_fetch",
           "--allow-all-urls", "--deny-tool=write"]
    if model:
        cmd.append(f"--model={model}")
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=COPILOT_TIMEOUT)


# Set when Copilot fails to answer twice in a row, which is what an exhausted monthly allowance, an
# outage or a sign-in problem looks like. The run then stops and keeps its candidates for the next run.
agent_down = False
_failures_in_a_row = 0


def _note_copilot_result(answered: bool) -> None:
    global agent_down, _failures_in_a_row
    _failures_in_a_row = 0 if answered else _failures_in_a_row + 1
    if _failures_in_a_row >= 2:
        agent_down = True


def _run_copilot(model: str, system: str, user: str, schema: dict) -> dict:
    prompt = (system + "\n" + TOOL_NOTE + OUTPUT_NOTE.replace("{schema}", json.dumps(schema, indent=1))
              + "\n## Task\n\n" + user)
    last_error = ""
    for attempt in range(2):
        full = prompt if not last_error else (
            prompt + f"\n\nYour previous reply could not be used: {last_error}. Reply with only the JSON object.")
        proc = _copilot_once(model, full)
        if proc.returncode != 0 and model and re.search(r"model", proc.stderr, re.I):
            reason = " ".join(proc.stderr.split())[-300:]
            print(f"warning: Copilot CLI rejected model {model!r} ({reason}); using its default model",
                  file=sys.stderr)
            model = ""
            proc = _copilot_once(model, full)
        if proc.returncode != 0:
            _note_copilot_result(False)
            raise RuntimeError(f"copilot exited {proc.returncode}: {proc.stderr[-500:]}")
        _note_copilot_result(True)
        try:
            data = _extract_json(proc.stdout)
            jsonschema.validate(data, schema)
            return data
        except (ValueError, jsonschema.ValidationError) as exc:
            last_error = str(exc).split("\n")[0][:300]
    raise RuntimeError(f"agent did not return valid JSON: {last_error}")


# ---------------- Claude API ----------------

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


def _run_anthropic(model: str, system: str, user: str, schema: dict, client=None) -> dict:
    """Run one agent turn to completion, handling server tool pauses and the local fetch tool."""
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    output_format = {"type": "json_schema", "schema": schema}
    messages = [{"role": "user", "content": user}]
    for _ in range(24):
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
