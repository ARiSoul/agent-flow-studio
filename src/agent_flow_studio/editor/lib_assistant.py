"""Library assistant (chat in the Agent library window).

The person describes a reusable agent; the model asks a few questions, reads what the studio has
(tools, contracts, models, connectors, library agents) and **proposes** the agent. It never
writes: each proposal is checked like Save (`library_proposal.propose`) and returned in the done
event; the window's "Fill the form" puts it in the form and the person saves it. The location is
the form's (the model cannot change it). Same safety net as the other assistants: no built-in
tools, `dontAsk`, `setting_sources=[]` and a hook with a closed list.
"""
from __future__ import annotations

import copy
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import yaml
from claude_agent_sdk import ClaudeAgentOptions, create_sdk_mcp_server, tool
from pydantic import BaseModel, Field

from ..builder.compile import DISALLOWED
from ..builder.library import (
    MAX_PROMPT,
    LibraryAgent,
    LibraryError,
    agent_data,
    agent_yaml,
    list_agents,
    load_definition,
)
from ..builder.library_proposal import propose
from ..config import settings
from ..hooks import DELEGATION_TOOLS, make_guard, make_hooks
from ..publish import PUBLIC
from ..tools.common import err, ok
from .assistant import (
    _AGENT_INPUTS,
    _ICON,
    _IOMAP,
    _STR,
    _STRS,
    _WRITES,
    LANGS,
    _connections_info,
    _schema,
    catalog_info,
    normalize_lang,
    stream,
    with_command,
)
from .chat_files import user_turn
from .ws_files import file_tools

SERVER = "library_builder"
PROMPT = (Path(__file__).parent / "lib_assistant.md").read_text(encoding="utf-8")
CHAT_KEY = "@library"  # the conversation history of the library assistant (chats.py)
MAX_TURNS = 60  # model turns per message; at the limit the chat offers to continue


def _where(a: LibraryAgent) -> str:
    """Where a library agent is kept, in the window's words (public = the built-in library)."""
    return PUBLIC if a.source == "core" else a.source


class Form(BaseModel):
    """The library window's form as it is now (unsaved edits included)."""
    id: str = Field(default="", max_length=40)
    title: str = Field(default="", max_length=80)
    agent_yaml: str = Field(default="", max_length=50_000)
    prompt: str = Field(default="", max_length=MAX_PROMPT)
    location: str = Field(default="local", max_length=40)
    is_new: bool = True


class Proposals:
    """The proposals of one chat message (id → proposal; the last one per id wins)."""

    def __init__(self, form: Form | None):
        self.form = form
        self.items: dict[str, dict[str, Any]] = {}
        self.last: dict[str, Any] | None = None

    @property
    def location(self) -> str:
        return self.form.location if self.form else "local"

    def _base(self, which: str) -> tuple[dict[str, Any], str, str]:
        """(agent raw dict, prompt, title) to start from; raises ValueError with the reason."""
        if which == "none":
            return {}, "", ""
        if which.startswith("library:"):
            la = list_agents().get(which.removeprefix("library:"))
            if la is None:
                raise ValueError(f"library agent {which.removeprefix('library:')!r} does not "
                                 "exist; see view_library")
            return ({k: v for k, v in agent_data(la).items() if k != "prompt"}, la.prompt,
                    la.title)
        if which != "form":
            raise ValueError("base: 'form', 'library:<id>' or 'none'")
        if self.last is not None:  # a refinement in this message builds on the last proposal
            return copy.deepcopy(self.last["agent"]), self.last["prompt"], self.last["title"]
        if self.form is None:
            return {}, "", ""
        try:
            raw = load_definition(self.form.agent_yaml or "") or {}
        except yaml.YAMLError as e:
            raise ValueError(f"the form's definition is not valid YAML: "
                             f"{str(e).splitlines()[0]}") from e
        if not isinstance(raw, dict):
            raise ValueError("the form's definition is not a mapping")  # noqa: TRY004 — a reason
        return raw, self.form.prompt, self.form.title

    def tools(self) -> list[Any]:
        p = self

        @tool("view_catalog", "Built-in tools, contracts (with fields), models and providers.",
              _schema({}))
        async def view_catalog(_: dict) -> dict:
            return ok(catalog_info())

        @tool("view_connections", "The connectors of this machine and workspace: kind, access, "
              "instructions and named actions (no secrets). Use one only when the person asks.",
              _schema({}))
        async def view_connections(_: dict) -> dict:
            return ok(_connections_info())

        @tool("view_library",
              "The agent library. Without 'id': each agent's title, description and location. "
              "With 'id': that agent in full (definition as YAML, prompt).",
              _schema({"id": _STR}))
        async def view_library(a: dict) -> dict:
            try:
                lib = list_agents()
            except LibraryError as e:
                return err(str(e))
            if a.get("id"):
                la = lib.get(a["id"])
                if la is None:
                    return err(f"library agent {a['id']!r} does not exist; see view_library")
                return ok({"id": la.id, "title": la.title, "location": _where(la),
                           "agent_yaml": agent_yaml(la), "prompt": la.prompt})
            return ok({x.id: {"title": x.title, "location": _where(x),
                              "description": " ".join(x.spec.description.split())}
                       for x in lib.values()})

        @tool("view_form", "The agent open in the window's form now, with the person's unsaved "
              "edits (id, title, location, definition as YAML, prompt).", _schema({}))
        async def view_form(_: dict) -> dict:
            if p.form is None:
                return ok("no agent open in the form (a proposal opens a new one)")
            return ok(p.form.model_dump())

        @tool("propose_agent",
              "Proposes a library agent: new, or a change to the one in the form. Starts from "
              "`base` ('form' = the form, or your last proposal in this message; "
              "'library:<id>'; 'none') and changes only the fields you give, so a refinement "
              "sends only what changes. Nothing is saved: the person fills the form from the "
              "chat and saves. The location is the form's. Library inputs have no 'from'.",
              _schema({"id": _STR, "title": _STR, "base": _STR, "description": _STR,
                       "prompt": _STR, "tools": _STRS, "model": _STR,
                       "max_turns": {"type": "integer"}, "writes": _WRITES,
                       "inputs": _AGENT_INPUTS, "outputs": _IOMAP, "icon": _ICON,
                       "autonomy": {"type": "string", "enum": ["approve", "approve_prod"]}},
                      ["id"]))
        async def propose_agent(a: dict) -> dict:
            try:
                base, prompt, title = p._base(str(a.get("base") or "form"))
            except (ValueError, LibraryError) as e:
                return err(str(e))
            r = propose(str(a["id"]), a.get("title") or title, base, prompt, a, p.location)
            if not r["ok"]:
                return err("Not valid, fix all of these: " + "; ".join(r["problems"]))
            c = r["proposal"]
            p.items[c["id"]] = c
            p.last = c
            what = (f"replaces the existing agent {c['id']!r} when saved" if c["exists"]
                    else "a new library agent")
            notes = f" Notes: {'; '.join(c['notes'])}." if c["notes"] else ""
            return ok(f"Proposal {c['id']!r} ready ({what}). The person fills the form with the "
                      f"button in the chat and saves; it is not saved yet.{notes}")

        return [view_catalog, view_connections, view_library, view_form, propose_agent, *file_tools()]


READ_ONLY_TOOLS = {"view_catalog", "view_connections", "view_library", "view_form"}


def system_prompt(lang: str | None = None) -> str:
    name = LANGS[normalize_lang(lang)]
    return (f"{PROMPT.rstrip()}\n\n## Language\nReply to the person in {name}. The agent you "
            "write (description, prompt, input and output texts) follows what the person asks; "
            "if they do not say, write it in English, the library's language.\n")


def build_options(props: Proposals, session_id: str | None,
                  lang: str | None = None) -> ClaudeAgentOptions:
    tools = props.tools()
    allowed = [f"mcp__{SERVER}__{t.name}" for t in tools]
    return ClaudeAgentOptions(
        system_prompt=system_prompt(lang),
        tools=[],  # no built-in tools (no delegation either)
        mcp_servers={SERVER: create_sdk_mcp_server(name=SERVER, version="0.1.0", tools=tools)},
        allowed_tools=allowed,
        disallowed_tools=[*DISALLOWED, *DELEGATION_TOOLS],
        permission_mode="dontAsk",
        setting_sources=[],
        hooks=make_hooks(make_guard(allowed)),
        max_turns=MAX_TURNS,
        model=settings.model,
        resume=session_id,
    )


async def chat(message: str, form: Form | None = None, session_id: str | None = None,
               lang: str | None = None, command: Any = None,
               files: list[dict[str, Any]] | None = None) -> AsyncIterator[dict[str, Any]]:
    """Events: text, tool, turn, done (with `library`: the proposals) or error. `files`: the
    person's attachments (chat_files.blocks)."""
    props = Proposals(form)
    header = (f"[Agent library window: editing {form.id or '(new agent, no id yet)'} "
              f"({form.location})]" if form else "[Agent library window: no agent open]")
    async for ev in stream(user_turn(with_command(header, message, command), files),
                           build_options(props, session_id, lang), SERVER, READ_ONLY_TOOLS,
                           lambda _: {"library": list(props.items.values())}):
        yield ev
