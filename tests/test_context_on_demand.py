"""The workspace context on demand: an index in the prompt (the default), the parts read with the
`context` tools, scoped to the agent's roots, capped and masked; the choice per flow and agent;
the order of the prompt; and what a run measures. No real model is called."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

from agent_flow_studio import context, workspaces
from agent_flow_studio.builder.compile import (
    compile_agent,
    compile_flow,
    context_scope,
    prompt_parts,
)
from agent_flow_studio.builder.spec import FlowSpec
from agent_flow_studio.hooks import _audit_input
from agent_flow_studio.messages import MsgError
from agent_flow_studio.tools import context as ctx_tool

sys.path.insert(0, str(Path(__file__).parent))
import test_context
from test_context import FLOW


@pytest.fixture
def ws(tmp_path):
    """The workspace of test_context (a repo with the roots app and docs)."""
    return test_context.ws.__wrapped__(test_context.repo.__wrapped__(tmp_path))

APP = ("The game engine is in src/engine.\n\n### Build\nRun make in the root. " + "More detail. " * 60 + "\n\n"
       "### Tests\nRun pytest in tests/; the slow ones need --slow.\n")
DOCS = "### Style\nShort sentences.\n"


def _filled(ws):
    context.set_section(ws, "app", APP)
    context.set_section(ws, "docs", DOCS)
    context.set_section(ws, context.NOTES, "Use the dev branch.")
    context.set_section(ws, context.history_of("app"), "### Lesson: flaky test\nRetry test_net once.")


def _call(fn, **args):
    out = asyncio.run(fn.handler(args))
    text = out["content"][0]["text"]
    return out.get("is_error", False), (json.loads(text) if text.startswith(("{", "[")) else text)


def test_the_index_says_what_is_there_without_the_text(ws, tmp_path):
    _filled(ws)
    text = context.index_text(ws)
    assert "`app`" in text and "Build; Tests" in text and "`docs`" in text and "`notes`" in text
    assert "`app.history`" in text and "Lesson: flaky test" in text
    assert "Run make" not in text and "--slow" not in text  # never the text itself
    assert len(text) < context.MAX_INDEX
    assert "`docs`" not in context.index_text(ws, only=["app"])


def test_modes_per_flow_and_agent(ws, tmp_path):
    _filled(ws)
    with workspaces.using(ws):
        index = compile_agent(FlowSpec.model_validate(FLOW), tmp_path, "coder").system_prompt
        full = compile_agent(FlowSpec.model_validate({**FLOW, "context": "full"}), tmp_path, "coder").system_prompt
        none = compile_agent(FlowSpec.model_validate({**FLOW, "context": "none"}), tmp_path, "coder").system_prompt
        agent_full = FlowSpec.model_validate({**FLOW, "agents": {"coder": {**FLOW["agents"]["coder"],
                                                                           "context": "full"}}})
        mine = compile_agent(agent_full, tmp_path, "coder").system_prompt
    assert "Run make" not in index and "context.read" in index
    assert "Run make" in full and "context.read" not in full
    assert "Workspace context" not in none
    assert "Run make" in mine  # the agent's own choice wins
    assert len(index) < len(full)


def test_an_agent_sees_only_its_roots(ws, tmp_path):
    _filled(ws)
    one = FlowSpec.model_validate({**FLOW, "context": "full", "workspace": {"root": "app"}})
    assert context_scope(one, "coder") == ("full", ["app"])
    with workspaces.using(ws):
        p = compile_agent(one, tmp_path, "coder").system_prompt
        assert "Run make" in p and "Short sentences" not in p
        bad = FlowSpec.model_validate({**FLOW, "agents": {"coder": {**FLOW["agents"]["coder"],
                                                                     "context_roots": ["nope"]}}})
        with pytest.raises(MsgError, match="context_roots: nope is not a root"):
            from agent_flow_studio.builder.compile import compile_graph
            compile_graph(bad, tmp_path)


def test_the_prompt_order_and_the_measure(ws, tmp_path):
    _filled(ws)
    spec = FlowSpec.model_validate(FLOW)
    with workspaces.using(ws):
        parts = prompt_parts(spec, tmp_path, "coder", {}, None)
        names = [k for k, _ in parts]
        assert names[0] == "context" and names[-1] == "rules"
        assert compile_agent(spec, tmp_path, "coder").system_prompt == "".join(v for _, v in parts)


def test_read_and_search_are_scoped_capped_and_masked(ws):
    _filled(ws)
    ctx_tool.configure(ws, {"coder": ["notes", "app", "app.history"], "writer": ["notes", "docs", "docs.history"]})
    try:
        bad, part = _call(ctx_tool.read, run_id="r1", agent="coder", section="app", heading="tests")
        assert not bad and part["text"].startswith("### Tests") and "--slow" in part["text"]
        bad, msg = _call(ctx_tool.read, run_id="r1", agent="coder", section="docs")
        assert bad and "not yours" in msg  # another agent's root
        bad, msg = _call(ctx_tool.read, run_id="r1", agent="coder", section="app", heading="nope")
        assert bad and "Build" in msg  # it says which headings there are
        bad, hits = _call(ctx_tool.search, run_id="r1", agent="coder", words=["pytest", "slow"])
        assert not bad and hits["hits"][0]["section"] == "app" and hits["hits"][0]["heading"] == "Tests"
        bad, hits = _call(ctx_tool.search, run_id="r1", agent="writer", words=["make"])
        assert hits["hits"] == []  # the writer's roots do not have it
        took = ctx_tool.taken("r1", "coder")
        assert took["calls"] == 2 and took["chars"] > 0  # what the Run panel shows
        assert ctx_tool.taken("r1", "coder") == {"calls": 0, "chars": 0}  # taken once
    finally:
        ctx_tool.configure(None, None)
    bad, msg = _call(ctx_tool.read, run_id="r1", agent="coder", section="app")
    assert bad and "no workspace context" in msg


def test_long_parts_come_in_pieces(ws):
    context.set_section(ws, "app", "### Big\n" + "x" * 9000)
    ctx_tool.configure(ws, {"coder": ["app"]})
    try:
        _, first = _call(ctx_tool.read, run_id="r", agent="coder", section="app")
        assert len(first["text"]) == 6000 and first["more"] and first["next_offset"] == 6000
        _, rest = _call(ctx_tool.read, run_id="r", agent="coder", section="app", offset=6000)
        assert not rest["more"] and rest["next_offset"] is None
        assert ctx_tool.taken("r", "coder")["calls"] == 2
    finally:
        ctx_tool.configure(None, None)


def test_the_audit_never_keeps_the_words():
    assert _audit_input("mcp__context__search", {"run_id": "r", "agent": "a", "words": ["secret", "plan"]}) \
        == {"run_id": "r", "agent": "a", "words": 2}


def test_orchestrator_mode(ws, tmp_path):
    _filled(ws)
    spec = FlowSpec.model_validate({**FLOW, "execution": "orchestrator"})
    with workspaces.using(ws):
        flow = compile_flow(spec, tmp_path, configure_artifacts=False)
    assert "context.read" not in flow.options.system_prompt and "`app`" in flow.options.system_prompt
    sub = flow.options.agents["coder"]
    assert "mcp__context__read" in sub.tools and "context.read" in sub.prompt


def test_the_studio_workspace_gives_no_context_tools(tmp_path):
    spec = FlowSpec.model_validate(FLOW)
    opts = compile_agent(spec, tmp_path, "coder")
    assert "mcp__context__read" not in opts.allowed_tools and "context" not in opts.mcp_servers


def test_the_context_tools_read_the_workspace_the_flow_was_compiled_in(ws, tmp_path):
    from agent_flow_studio.builder.compile import compile_graph
    _filled(ws)
    spec = FlowSpec.model_validate(FLOW)
    with workspaces.using(ws):
        graph = compile_graph(spec, tmp_path)
    other = workspaces.create("other", "local")
    with workspaces.using(other):  # the person switched workspaces; an Ask or a queued run goes on
        graph.activate()
    try:
        bad, part = _call(ctx_tool.read, run_id="x", agent="coder", section="app", heading="Build")
        assert not bad and "Run make" in part["text"]
    finally:
        ctx_tool.configure(None, None)


def test_every_section_keeps_its_line_in_the_index(ws):
    context.set_section(ws, "app", "".join(f"### Part {i} with a long name\nx\n" for i in range(80)))
    context.set_section(ws, "docs", DOCS)
    text = context.index_text(ws, limit=600)
    assert "`app`" in text and "`docs`" in text and len(text) <= 700
