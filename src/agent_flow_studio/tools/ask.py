"""An agent asks a person, or says what it decided by itself (MCP server `io`).

- `ask_person(question, options?, why?)`: only for what only a person knows (a goal, a
  preference, an approval, a fact no file or record has). The guard hook waits for the answer in
  the Run panel, like a write approval (a tool call has a time limit, a hook wait has none), and
  gives it to this tool as `answer`. Nobody watching (the CLI, a run with the studio closed): the
  answer says so, and the agent decides and records it.
- `note_assumption(decision, evidence)`: a decision the agent made itself, with what it checked.
  The hook shows it in the Run panel (the step and Results); it is kept in
  `runs/<id>/io/_assumptions.jsonl`.
"""
from __future__ import annotations

import json
import time
from typing import Any

from claude_agent_sdk import tool

from .common import err, ok
from .io import IO_DIR, run_dir

ASSUMPTIONS_FILE = "_assumptions.jsonl"
# the answer when nobody watches the run (the CLI, a run with the studio closed)
NOBODY = ("Nobody can answer now: no person is watching this run. Check the facts with your "
          "tools (code, files, records), decide yourself, and record the decision with "
          "io.note_assumption, with its evidence.")
# the person chose "let the agent decide"
DECIDE = ("The person lets you decide. Check the facts with your tools, decide, and record the "
          "decision with io.note_assumption, with its evidence.")


@tool("ask_person", "Asks the person who runs the flow, and waits for the answer. Only for what "
      "only a person can know: a goal, a preference, an approval, a fact no file or record has. "
      "Anything you can settle from the code, files or records, decide yourself and record it "
      "with note_assumption. `options`: up to 8 short answers to pick from; `why`: one line on "
      "why you need it. Leave `answer` out: the studio fills it in.",
      {"type": "object", "properties": {
          "run_id": {"type": "string"}, "agent": {"type": "string"},
          "question": {"type": "string"}, "options": {"type": "array", "items": {"type": "string"}},
          "why": {"type": "string"}, "answer": {"type": "string"}},
       "required": ["run_id", "agent", "question"]})
async def ask_person(args: dict[str, Any]) -> dict[str, Any]:
    if not str(args.get("question") or "").strip():
        return err("the question is empty")
    return ok({"answer": str(args.get("answer") or NOBODY)})


@tool("note_assumption", "Records a decision you made yourself instead of asking (the person "
      "sees it with the results): the decision, and the evidence you checked (file:line, a "
      "record, a command's output).",
      {"type": "object", "properties": {
          "run_id": {"type": "string"}, "agent": {"type": "string"},
          "decision": {"type": "string"}, "evidence": {"type": "string"}},
       "required": ["run_id", "agent", "decision", "evidence"]})
async def note_assumption(args: dict[str, Any]) -> dict[str, Any]:
    decision = str(args.get("decision") or "").strip()[:2000]
    if not decision:
        return err("the decision is empty")
    try:
        f = run_dir(str(args["run_id"])) / IO_DIR / ASSUMPTIONS_FILE
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a", encoding="utf-8") as out:
            out.write(json.dumps({"ts": time.time(), "agent": args.get("agent"),
                                  "decision": decision,
                                  "evidence": str(args.get("evidence") or "")[:2000]},
                                 ensure_ascii=False) + "\n")
    except (OSError, ValueError) as e:
        return err(str(e))
    return ok({"noted": True})


def assumptions(run_id: str) -> list[dict[str, Any]]:
    """The assumptions recorded in a run (oldest first)."""
    try:
        lines = (run_dir(run_id) / IO_DIR / ASSUMPTIONS_FILE).read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out
