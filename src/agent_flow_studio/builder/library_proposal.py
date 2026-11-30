"""Library agent proposals: what an assistant proposes for the library, checked like Save
(`library.check`) but never saved, with every problem listed at once so the model can fix them in
one go. Used by the flow chat (`propose_library_agent`) and the library window's assistant
(`propose_agent`); the person saves the proposal."""
from __future__ import annotations

import copy
import json
from typing import Any

from ..publish import PUBLIC, PrivateTermsError, check_public
from .library import _TITLE, AGENT_ID, MAX_PROMPT, LibraryError, check, spec_yaml
from .spec import SLUG

# the agent fields an assistant may give (the prompt goes apart)
FIELDS = ("description", "tools", "model", "max_turns", "skills", "writes", "inputs", "outputs",
          "icon", "autonomy")


def _given_problems(fields: dict[str, Any]) -> list[str]:
    """What the model asked for that the library never keeps (a base copied from a flow loses
    these quietly; asked for, they are refused so the model knows)."""
    out: list[str] = []
    if fields.get("autonomy") == "auto":
        out.append("autonomy 'auto' is not allowed in the library (use approve or approve_prod; "
                   "each flow chooses its own)")
    inputs = fields.get("inputs")
    if isinstance(inputs, dict):
        linked = sorted(n for n, i in inputs.items() if isinstance(i, dict) and "from" in i)
        if linked:
            out.append(f"inputs {', '.join(linked)}: library inputs have no 'from' (each flow "
                       "links them)")
    return out


def propose(agent_id: str, title: str, base: dict[str, Any], prompt: str,
            fields: dict[str, Any], location: str = "local") -> dict[str, Any]:
    """`base` (an agent as raw dict, without its prompt) changed by `fields` (agent fields and
    `prompt`). Returns `{"ok": True, "proposal": {...}}` or `{"ok": False, "problems": [...]}`."""
    raw = copy.deepcopy(base)
    raw.pop("prompt", None)
    raw.pop("prompt_file", None)
    for k in FIELDS:
        if k in fields:
            raw[k] = fields[k]
    if "prompt" in fields:
        prompt = fields["prompt"] or ""
    title = (title or "").strip() or agent_id

    problems = _given_problems(fields)
    id_ok = bool(AGENT_ID.fullmatch(agent_id or ""))
    if not id_ok:
        problems.append(f"invalid library agent id {agent_id!r} (use {SLUG})")
    if not _TITLE.fullmatch(title):
        problems.append("title: one line, up to 80 characters")
    if len(prompt) > MAX_PROMPT:
        problems.append("prompt too long")
    c = None
    if id_ok:  # the agent itself, and an id taken by a built-in or extension agent
        try:
            c = check(agent_id, title if _TITLE.fullmatch(title) else agent_id, raw, prompt,
                      location)
        except LibraryError as e:
            if str(e) not in problems:
                problems.append(str(e))
    if location == PUBLIC:  # git publishes it: no private words in it
        try:
            check_public("\n".join([agent_id or "", title, json.dumps(raw, ensure_ascii=False),
                                    prompt]))
        except PrivateTermsError as e:
            problems.append(f"the built-in library is public, and {e}")
    if problems or c is None:
        return {"ok": False, "problems": problems or ["the agent could not be checked"]}
    return {"ok": True, "proposal": {
        "id": c.id, "title": c.title, "exists": c.exists, "notes": c.notes, "agent": c.data,
        "agent_yaml": spec_yaml(c.spec), "prompt": c.prompt, "location": location}}
