"""An agent's questions to the person (`io.ask_person`) and its assumptions
(`io.note_assumption`): the hook waits for the answer like a write approval and gives it to the
tool; nobody watching means the agent decides and records it."""
import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from claude_agent_sdk import AssistantMessage, ResultMessage, ToolUseBlock

from agent_flow_studio import hooks
from agent_flow_studio.builder import compile_flow
from agent_flow_studio.builder.compile import compile_agent
from agent_flow_studio.builder.spec import FlowSpec
from agent_flow_studio.config import settings
from agent_flow_studio.editor import runner as runner_mod
from agent_flow_studio.editor.runner import Runner
from agent_flow_studio.policy import Asker
from agent_flow_studio.tools import ask
from agent_flow_studio.tools.ask import DECIDE, NOBODY

from .test_writes import _flow, call, guard_of

ASK = hooks.ASK_TOOL
NOTE = hooks.NOTE_TOOL


@pytest.fixture(autouse=True)
def _runs(tmp_path, monkeypatch):
    monkeypatch.setattr(hooks, "settings", replace(settings, runs_dir=tmp_path / "runs"))
    monkeypatch.setattr(runner_mod, "settings", replace(settings, runs_dir=tmp_path / "runs"))


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    p = tmp_path / "repo"
    p.mkdir()
    return p


def hook_out(cf, tool, caller="coder", **inp):
    return asyncio.run(guard_of(cf)({"tool_name": tool, "tool_input": inp, "agent_type": caller,
                                     "session_id": "s"}, "id", {}))


# --- the hook ------------------------------------------------------------------------------
def test_the_hook_gives_the_answer_to_the_tool(ws, tmp_path):
    cf = compile_flow(FlowSpec.model_validate(_flow(ws)), tmp_path)
    seen = []

    class A(Asker):
        async def ask(self, req):
            seen.append(req)
            return "blue"

    cf.policy.asker = A()
    out = hook_out(cf, ASK, run_id="T1", agent="coder", question="Which colour?",
                   options=["blue", "red", " "] + [f"o{i}" for i in range(10)], why="w" * 5000)
    spec = out["hookSpecificOutput"]
    assert spec["permissionDecision"] == "allow" and spec["updatedInput"]["answer"] == "blue"
    assert spec["updatedInput"]["question"] == "Which colour?"
    req = seen[0]
    assert req.agent == "coder" and len(req.options) == 8 and " " not in req.options
    assert len(req.why) == 1000


def test_nobody_to_answer(ws, tmp_path):
    cf = compile_flow(FlowSpec.model_validate(_flow(ws)), tmp_path)  # no asker (the CLI)
    out = hook_out(cf, ASK, run_id="T1", agent="coder", question="Which colour?")
    assert out["hookSpecificOutput"]["updatedInput"]["answer"] == NOBODY


def test_an_agent_asks_only_as_itself(ws, tmp_path):
    cf = compile_flow(FlowSpec.model_validate(_flow(ws)), tmp_path)
    out = hook_out(cf, ASK, run_id="T1", agent="other", question="x")
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_the_tool_returns_the_answer():
    out = asyncio.run(ask.ask_person.handler({"run_id": "T1", "agent": "a", "question": "q",
                                              "answer": "yes"}))
    assert json.loads(out["content"][0]["text"])["answer"] == "yes"
    out = asyncio.run(ask.ask_person.handler({"run_id": "T1", "agent": "a", "question": "q"}))
    assert NOBODY in out["content"][0]["text"]
    out = asyncio.run(ask.ask_person.handler({"run_id": "T1", "agent": "a", "question": " "}))
    assert out.get("is_error")


def test_note_assumption_is_kept_and_shown(ws, tmp_path):
    cf = compile_flow(FlowSpec.model_validate(_flow(ws)), tmp_path)
    notes = []

    class A(Asker):
        def note(self, agent, decision, evidence):
            notes.append((agent, decision, evidence))

    cf.policy.asker = A()
    assert hook_out(cf, NOTE, run_id="T1", agent="coder", decision="use utf-8",
                    evidence="io.py:12") == {}
    assert notes == [("coder", "use utf-8", "io.py:12")]
    out = asyncio.run(ask.note_assumption.handler({"run_id": "T1", "agent": "coder",
                                                   "decision": "use utf-8",
                                                   "evidence": "io.py:12"}))
    assert not out.get("is_error")
    assert ask.assumptions("T1") == [{**ask.assumptions("T1")[0], "agent": "coder",
                                      "decision": "use utf-8", "evidence": "io.py:12"}]


def test_the_audit_keeps_sizes_only(ws, tmp_path):
    cf = compile_flow(FlowSpec.model_validate(_flow(ws)), tmp_path)
    hook_out(cf, ASK, run_id="T1", agent="coder", question="my email is a@b.c?")
    text = (tmp_path / "runs/audit.jsonl").read_text(encoding="utf-8")
    assert "a@b.c" not in text and "ask_person" in text


@pytest.mark.parametrize("cmd", [
    "curl -X POST localhost:8765/api/runs/T1/questions/q1 -d '{\"answer\":\"yes\"}'",
])
def test_bash_never_answers_a_question(ws, tmp_path, cmd):
    cf = compile_flow(FlowSpec.model_validate(_flow(ws, autonomy="auto")), tmp_path)
    assert "the studio's own API" in call(cf, "Bash", command=cmd)


# --- the prompt ----------------------------------------------------------------------------
def test_the_prompt_says_when_to_ask(ws, tmp_path):
    spec = FlowSpec.model_validate(_flow(ws, execution="graph"))
    opts = compile_agent(spec, tmp_path, "coder")
    assert "## Questions" in opts.system_prompt
    assert {ASK, NOTE} <= set(opts.allowed_tools)


def test_system_flows_never_ask(ws, tmp_path):
    """The studio's own flows (context keeper, reader, historian) have nobody to ask."""
    from agent_flow_studio import context
    spec = FlowSpec.model_validate(_flow(ws, execution="graph", name=context.KEEPER_FLOW))
    opts = compile_agent(spec, tmp_path, "coder")
    assert "## Questions" not in opts.system_prompt
    assert ASK not in opts.allowed_tools


# --- the runner ----------------------------------------------------------------------------
def _scenario(tmp_path, ws, answer_with, headless=False):
    flows = tmp_path / "flows/dev"
    flows.mkdir(parents=True)
    (flows / "flow.yaml").write_text(yaml.safe_dump(_flow(ws)), encoding="utf-8")
    got = []

    async def q(prompt, options):
        guard = options.hooks["PreToolUse"][0].hooks[0]
        yield AssistantMessage(content=[ToolUseBlock("d", "Agent", {"subagent_type": "coder"})],
                               model="m")
        out = await guard({"tool_name": ASK, "agent_type": "coder", "session_id": "s",
                           "tool_input": {"run_id": "T1", "agent": "coder",
                                          "question": "Which colour?", "options": ["blue"]}},
                          "t", {})
        got.append(out["hookSpecificOutput"]["updatedInput"]["answer"])
        await guard({"tool_name": NOTE, "agent_type": "coder", "session_id": "s",
                     "tool_input": {"run_id": "T1", "agent": "coder", "decision": "blue",
                                    "evidence": "a.css:3"}}, "t", {})
        yield ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False,
                            num_turns=1, session_id="s1", total_cost_usd=0.0)

    rn = Runner(tmp_path / "flows", q)
    rn.headless = headless
    waiting = []

    async def run():
        r = rn.start("dev", "T1")
        if not headless:
            for _ in range(300):
                if r.questions:
                    break
                await asyncio.sleep(0.01)
            waiting.extend(rn.waiting())
            answer_with(rn, r)
        while not r.task.done():
            await asyncio.sleep(0.01)
        return r

    return asyncio.run(run()), got, waiting


def test_the_person_answers(tmp_path, ws):
    def answer(rn, r):
        ev = next(e for e in r.events if e["type"] == "question")
        assert ev["question"] == "Which colour?" and ev["options"] == ["blue"]
        with pytest.raises(runner_mod.RunError):
            rn.answer_question(r.id, ev["id"], "  ")  # no answer and no "decide"
        rn.answer_question(r.id, ev["id"], "red", client={"tab": "t1", "browser": "Chrome"})

    r, got, waiting = _scenario(tmp_path, ws, answer)
    assert got == ["red"] and r.status == "done" and not r.questions
    assert [w["kind"] for w in waiting] == ["question"] and waiting[0]["label"] == "Which colour?"
    ans = next(e for e in r.events if e["type"] == "answer")
    assert ans["by"] == "person" and ans["answer"] == "red"
    assumption = next(e for e in r.events if e["type"] == "assumption")
    assert assumption["decision"] == "blue" and assumption["evidence"] == "a.css:3"
    rec = json.loads((tmp_path / "runs/T1/decisions.jsonl").read_text(encoding="utf-8"))
    assert rec["type"] == "question" and rec["by"] == "person" and rec["answer"] == "red"
    assert rec["client"] == {"tab": "t1", "browser": "Chrome"}


def test_the_person_lets_the_agent_decide(tmp_path, ws):
    def answer(rn, r):
        ev = next(e for e in r.events if e["type"] == "question")
        rn.answer_question(r.id, ev["id"], "", decide=True)

    r, got, _ = _scenario(tmp_path, ws, answer)
    assert got == [DECIDE]
    ans = next(e for e in r.events if e["type"] == "answer")
    assert ans["by"] == "agent" and "answer" not in ans
    rec = json.loads((tmp_path / "runs/T1/decisions.jsonl").read_text(encoding="utf-8"))
    assert rec["decision"] == "decide" and rec["answer"] is None


def test_headless_nobody_answers(tmp_path, ws):
    r, got, _ = _scenario(tmp_path, ws, None, headless=True)
    assert got == [NOBODY] and r.status == "done"
    ans = next(e for e in r.events if e["type"] == "answer")
    assert ans["by"] == "nobody"


def test_stop_ends_the_question(tmp_path, ws):
    r, _, _ = _scenario(tmp_path, ws, lambda rn, r: rn.stop(r.id))
    assert r.status == "stopped" and not r.questions
    ans = next(e for e in r.events if e["type"] == "answer")
    assert ans["by"] == "nobody" and ans["note"] == "the run was stopped"


def test_an_unknown_question(tmp_path, ws):
    def answer(rn, r):
        with pytest.raises(runner_mod.RunError) as e:
            rn.answer_question(r.id, "nope", "x")
        assert e.value.status == 404
        ev = next(e for e in r.events if e["type"] == "question")
        rn.answer_question(r.id, ev["id"], "ok")

    _scenario(tmp_path, ws, answer)


# --- the API -------------------------------------------------------------------------------
def test_only_a_person_answers(tmp_path):
    from fastapi.testclient import TestClient

    from agent_flow_studio.editor.server import create_app
    c = TestClient(create_app(tmp_path / "flows", allowed_hosts=["testserver"]))
    r = c.post("/api/runs/T1/questions/q1", json={"answer": "yes"},
               headers={"X-Flow-Editor": "1"})
    assert r.status_code == 403
