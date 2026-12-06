"""End-to-end tests: the real editor (the built React app) served by the real API, driven in a
headless browser with Playwright. The model is a fake SDK (no session, no cost, no secrets) and
every folder is temporary (the safety nets of tests/conftest.py apply here too).

They need Playwright (`pip install -e ".[web]"`), a Chromium browser (an installed Chrome or Edge,
or `python -m playwright install chromium`) and the built editor (`cd editor && npm run build`);
without them they are skipped — or fail, with `AFS_E2E_REQUIRED=1` (CI). Run only these:
`pytest tests/e2e`.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

from agent_flow_studio.editor.api import common as api_common
from agent_flow_studio.tools import io as io_tool

FIX = Path(__file__).parents[1] / "fixtures" / "flows"
AGENT = re.compile(r"agent `([a-z][a-z0-9_]*)`")
RUN_ID = re.compile(r"[Rr]un[ _]id(?: is)?:? `([^`]+)`")
# what each agent of the `parallel` test flow saves (as `set_output` would)
OUTPUTS: dict[str, dict[str, Any]] = {
    "planner": {"question_a": "What is A?", "question_b": "What is B?", "size": 2},
    "researcher_a": {"answer": "**A** is the first answer.", "confidence": 0.9},
    "researcher_b": {"answer": "**B** is the second answer.", "confidence": 0.8},
    "writer": {"report": "# Report\n\n| part | answer |\n|---|---|\n| A | first |\n| B | second |"},
    "coder": {"summary": "Wrote the file."},
}
# the flows whose agents save exactly OUTPUTS; the agents of other flows save a plain value by type
OWN_FLOWS = {"parallel", "dev", "big", "legacy"}
# the value an agent saves for an output the test does not name, by its type
PLAIN: dict[str, Any] = {"number": 1, "integer": 1, "boolean": True, "json": {"ok": True}}


def legacy_flow() -> dict[str, Any]:
    """An orchestrator flow of 4 agents with no typed IO (longer than the orchestrator is for)."""
    agents = {f"a{i}": {"description": f"Step {i}.", "prompt": f"Do step {i}."} for i in range(1, 5)}
    return {"version": 1, "name": "legacy", "title": "Legacy (tests)", "task": "Work on {input}.",
            "start": "a1", "agents": agents,
            "edges": [{"from": f"a{i}", "to": f"a{i + 1}", "when": "finished"} for i in range(1, 4)]}


def dev_flow(workspace: Path) -> dict[str, Any]:
    """A graph flow whose `coder` writes in a workspace, with autonomy `approve` (every write
    waits for the person)."""
    return {
        "version": 1, "name": "dev", "title": "Dev (tests)", "execution": "graph",
        "autonomy": "approve", "workspace": {"path": str(workspace), "environment": "dev"},
        "inputs": {"task": {"type": "text", "label": "Task"}},
        "start": "coder",
        "agents": {"coder": {
            "description": "Writes code in the workspace.", "prompt": "Write the code.",
            "tools": ["workspace.read", "workspace.write"],
            "inputs": {"task": {"from": "input.task"}},
            "outputs": {"summary": {"type": "text"}}}},
        "edges": [],
    }

pytestmark = pytest.mark.e2e
STATE: dict[str, Any] = {}  # the running studio's own objects (set by the `studio` fixture)


def missing(reason: str) -> None:
    """Skips the test, or fails it where the E2E tests must run (AFS_E2E_REQUIRED=1, in CI)."""
    if os.getenv("AFS_E2E_REQUIRED") == "1":
        pytest.fail(f"E2E required but not possible: {reason}")
    pytest.skip(reason)


class FakeModel:
    """The SDK's `query`: one session per call, the agent and run id found in the prompt. An
    agent listed in `slow` works that many seconds first (a pause or stop can cut it there)."""

    def __init__(self) -> None:
        self.slow: dict[str, float] = {}
        self.calls: list[dict[str, Any]] = []
        # agent -> (path, content): the agent writes that file with the Write tool. The studio's
        # real guard hook decides (allow, ask the person, deny); the file is written only when
        # the hook lets the call through, as the CLI would.
        self.writes: dict[str, tuple[str, str]] = {}
        self.decisions: list[dict[str, Any]] = []
        # agent -> how many of its first sessions end in a temporary API error (overloaded):
        # the engine retries it by itself after a wait (the flow's `retry`)
        self.fail: dict[str, int] = {}
        # agent -> how many extra lines it says before it works (a log long enough to scroll)
        self.chatter: dict[str, int] = {}
        # agent -> (question, options): the agent asks the person (io.ask_person) through the real
        # guard hook, which waits for the answer in the Run panel; the answer lands in `answers`,
        # and the agent records what it decided with io.note_assumption
        self.asks: dict[str, tuple[str, list[str]]] = {}
        self.answers: list[str] = []
        # agent -> an error its session raises at once (a failed step, never retried)
        self.crash: dict[str, str] = {}
        # agent -> the outputs it saves, as set_output would (files as {filename, content}),
        # instead of the plain values of its flow's types
        self.values: dict[str, dict[str, Any]] = {}

    async def __call__(self, prompt: str, options: Any):
        found = AGENT.search(prompt)
        agent = found.group(1) if found else "planner"
        rid = RUN_ID.search(prompt).group(1)
        self.calls.append({"agent": agent, "resume": options.resume})
        sid = options.resume or f"s-{agent}-{len(self.calls)}"
        if agent in self.crash:
            raise RuntimeError(self.crash[agent])
        yield AssistantMessage(content=[TextBlock(f"{agent} is working")], model="m",
                               session_id=sid)
        for n in range(self.chatter.get(agent, 0)):
            yield AssistantMessage(content=[TextBlock(f"{agent} looks at part {n + 1}")], model="m",
                                   session_id=sid)
        if self.fail.get(agent):
            self.fail[agent] -= 1
            yield ResultMessage(subtype="error_during_execution", duration_ms=5, duration_api_ms=5,
                                is_error=True, num_turns=1, session_id=sid, total_cost_usd=0.0,
                                result='API Error: 529 {"type":"error","error":{"type":"overloaded_error"}}')
            return
        if self.slow.get(agent) and not options.resume:
            await asyncio.sleep(self.slow[agent])
        if agent in self.asks:
            question, picks = self.asks[agent]
            guard = options.hooks["PreToolUse"][0].hooks[0]
            out = await guard({"tool_name": "mcp__io__ask_person", "agent_type": agent,
                               "session_id": sid, "tool_input": {
                                   "run_id": rid, "agent": agent, "question": question,
                                   "options": picks}}, "q1", {})
            answer = out["hookSpecificOutput"]["updatedInput"]["answer"]
            self.answers.append(answer)
            await guard({"tool_name": "mcp__io__note_assumption", "agent_type": agent,
                         "session_id": sid, "tool_input": {
                             "run_id": rid, "agent": agent, "decision": "the report is for engineers",
                             "evidence": "README.md:1"}}, "n1", {})
        if agent in self.writes:
            path, content = self.writes[agent]
            guard = options.hooks["PreToolUse"][0].hooks[0]
            out = await guard({"tool_name": "Write", "agent_type": agent, "session_id": sid,
                               "tool_input": {"file_path": path, "content": content}}, "w1", {})
            self.decisions.append(out)
            if out.get("hookSpecificOutput", {}).get("permissionDecision") != "deny":
                (Path(options.cwd) / path).write_text(content, encoding="utf-8")
        spec = io_tool.spec_for(rid)
        given = OUTPUTS.get(agent, {})
        declared = spec.agents[agent].outputs if spec and agent in spec.agents else {}
        if agent in self.values:
            for k, v in self.values[agent].items():
                io_tool.store_output(spec, rid, agent, k, v)
        elif spec is None or spec.name in OWN_FLOWS:  # the values above, strictly (a renamed output fails)
            for k, v in given.items():
                io_tool.store_output(spec, rid, agent, k, v)
        else:  # an agent of another flow (the game workspace): a plain value for each output
            for k, out in declared.items():
                io_tool.store_output(spec, rid, agent, k, PLAIN.get(out.type, "done"))
        yield ResultMessage(subtype="success", duration_ms=5, duration_api_ms=5, is_error=False,
                            num_turns=1, session_id=sid, total_cost_usd=0.01)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: Any) -> Iterator[None]:
    """Keeps each phase's result on the test, so the page fixture knows when the test failed."""
    outcome = yield
    setattr(item, f"rep_{call.when}", outcome.get_result())


@pytest.fixture
def model() -> FakeModel:
    return FakeModel()


@pytest.fixture
def studio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, model: FakeModel) -> Iterator[str]:
    """The editor on a free local port, with the `parallel` test flow; yields its URL."""
    try:
        import uvicorn
    except ImportError:
        missing("uvicorn is not installed")
    if not (api_common.STATIC / "index.html").is_file():
        missing("the editor is not built (cd editor && npm run build)")
    from agent_flow_studio.editor import server as server_mod
    from agent_flow_studio.editor.runner import Runner

    flows = tmp_path / "flows"
    shutil.copytree(FIX / "parallel", flows / "parallel")
    (tmp_path / "repo").mkdir()
    (flows / "dev").mkdir()
    (flows / "dev" / "flow.yaml").write_text(
        yaml.safe_dump(dev_flow(tmp_path / "repo"), sort_keys=False), encoding="utf-8")
    (flows / "legacy").mkdir()
    (flows / "legacy" / "flow.yaml").write_text(
        yaml.safe_dump(legacy_flow(), sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("PROVIDERS_FILE", str(tmp_path / "providers.yaml"))
    monkeypatch.setattr(server_mod, "Runner", lambda base, **k: Runner(base, query_fn=model))
    app = server_mod.create_app(flows, allowed_hosts=["127.0.0.1", "localhost"])
    STATE["runner"] = app.state.runner  # tests that drive the runner itself (its clock)
    # requests that took long, and those still open: printed when a test fails (CI evidence)
    slow: list[str] = []
    going: dict[int, tuple[str, float]] = {}
    STATE["slow"], STATE["going"] = slow, going

    async def timed(scope: dict, receive: Any, send: Any) -> None:
        start, path = time.monotonic(), str(scope.get("path", ""))
        stream = path.endswith("/events") or path.startswith("/api/assist")  # open on purpose
        if scope.get("type") == "http" and not stream:
            going[id(scope)] = (f"{scope.get('method')} {path}", start)
        try:
            await app(scope, receive, send)
        finally:
            going.pop(id(scope), None)
            took = time.monotonic() - start
            if scope.get("type") == "http" and took > 1.0 and not stream:
                slow.append(f"{scope.get('method')} {path} took {took:.1f} s")
    server = uvicorn.Server(uvicorn.Config(timed, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    else:
        pytest.fail("the editor did not start")
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="module")  # not session: Playwright keeps an event loop open while it runs
def browser() -> Iterator[Any]:
    try:
        from playwright import sync_api
    except ImportError:
        missing("Playwright is not installed (pip install -e \".[web]\")")
    with sync_api.sync_playwright() as pw:
        tried = []
        for channel in (None, "chrome", "msedge"):  # Playwright's Chromium, then the installed
            try:
                b = pw.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
                break
            except Exception as e:  # noqa: BLE001 — try the next one
                tried.append(f"{channel or 'chromium'}: {str(e).splitlines()[0][:80]}")
        else:
            missing("no Chromium browser for Playwright: " + "; ".join(tried))
        yield b
        b.close()


@pytest.fixture
def page(browser: Any, studio: str, request: pytest.FixtureRequest) -> Iterator[Any]:
    """A fresh page on the editor, in English and the light theme. When the test fails, a
    screenshot goes to `AFS_E2E_SHOTS` (CI keeps that folder as an artifact)."""
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    ctx.add_init_script("localStorage.setItem('afs.lang', 'en');"
                        "localStorage.setItem('afs.theme', 'light');")
    ctx.set_default_timeout(10_000)
    p = ctx.new_page()
    errors: list[str] = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.goto(studio + "/#flow=parallel")
    # every test starts on a loaded flow (a click before that would act on nothing, or on
    # another flow that the editor opens first)
    p.locator(".react-flow__node[data-id='planner']").wait_for()
    p.locator(".tb-status:is([data-status='ok'], [data-status='warn'])").wait_for()  # validated, no errors
    p.errors = errors  # checked by the tests: no script error on the page
    yield p
    shots = os.getenv("AFS_E2E_SHOTS")
    rep = getattr(request.node, "rep_call", None)
    if rep is not None and rep.failed:  # in the test's output: what the server was slow at
        now = time.monotonic()
        print("slow requests:", STATE.get("slow") or "none over 1 s")
        print("still open:", [f"{w} for {now - t:.1f} s" for w, t in
                              (STATE.get("going") or {}).values()] or "none")
    if shots and rep is not None and rep.failed:
        Path(shots).mkdir(parents=True, exist_ok=True)
        p.screenshot(path=str(Path(shots) / f"{request.node.name}.png"), full_page=True)
    ctx.close()


# --- a realistic project workspace for the Board ----------------------------------------------------
def game_flows() -> dict[str, dict[str, Any]]:
    """Four flows of a game project: a plan feeds the implementation (a hand-off hint), the
    implementation runs the review as a subflow, and a short orchestrator flow writes notes."""
    ag = lambda d, **k: {"description": d, "prompt": d, **k}
    return {
        "plan-feature": {"version": 1, "name": "plan-feature", "title": "Plan a feature", "execution": "graph",
                         "description": "Turns an idea into a plan and a task list.",
                         "inputs": {"idea": {"type": "text", "label": "Idea"}}, "start": "planner",
                         "agents": {"planner": ag("Writes the plan.", inputs={"idea": {"from": "input.idea"}},
                                                  outputs={"plan": {"type": "markdown"}, "tasks": {"type": "json"}})},
                         "edges": []},
        "code-review": {"version": 1, "name": "code-review", "title": "Code review", "execution": "graph",
                        "inputs": {"diff": {"type": "text", "label": "Changes"}}, "start": "reviewer",
                        "agents": {"reviewer": ag("Reviews the changes.", inputs={"diff": {"from": "input.diff"}},
                                                  outputs={"report": {"type": "markdown"}, "score": {"type": "integer"}})},
                        "edges": []},
        "implement": {"version": 1, "name": "implement", "title": "Implement the feature", "execution": "graph",
                      "description": "Codes the plan, then reviews it.",
                      "inputs": {"plan": {"type": "markdown", "label": "Plan",
                                          "source": {"flow": "plan-feature", "output": "planner.plan"}}},
                      "start": "coder",
                      "agents": {"coder": ag("Writes the code.", inputs={"plan": {"from": "input.plan"}},
                                             outputs={"summary": {"type": "markdown"}}),
                                 "review": {"description": "Runs the code review.",
                                            "inputs": {"summary": {"from": "coder.summary"}},
                                            "subflow": {"flow": "code-review", "inputs": {"diff": "{coder.summary}"},
                                                        "outputs": {"report": {"from": "reviewer.report"}}},
                                            "outputs": {"report": {"type": "markdown"}}}},
                      "edges": [{"from": "coder", "to": "review"}]},
        "release-notes": {"version": 1, "name": "release-notes", "title": "Release notes",
                          "task": "Write the notes for {input}.", "start": "writer",
                          "agents": {"writer": ag("Writes the notes.")}, "edges": []},
    }


@pytest.fixture
def game(page: Any, studio: str, tmp_path: Path) -> str:
    """The open workspace is "game" (roots, vars, dev and prod, a preview, four linked flows);
    the page shows it. Returns the workspace's name."""
    h = {"X-Flow-Editor": "1"}
    r = page.request.post(studio + "/api/workspaces", headers=h, data={"name": "game", "title": "Bug Garden", "where": "local"})
    assert r.ok, r.text()
    folder = tmp_path / "workspaces" / "game"
    (tmp_path / "game-repo").mkdir()
    spec = yaml.safe_load((folder / "workspace.yaml").read_text(encoding="utf-8"))
    spec.update({
        "description": "A web game: bugs live in a garden.",
        "roots": {"app": {"path": str(tmp_path / "game-repo"), "description": "The game (three.js)"}},
        "vars": {"engine": "three.js", "branch": "main"},
        "environments": {"dev": {"kind": "dev"}, "prod": {"kind": "prod", "vars": {"url": "https://example.invalid"}}},
        "default_environment": "dev",
        "preview": {"url": "http://localhost:5173", "start": "npm run dev"},
    })
    (folder / "workspace.yaml").write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    for name, flow in game_flows().items():
        (folder / "flows" / name).mkdir(parents=True, exist_ok=True)
        (folder / "flows" / name / "flow.yaml").write_text(yaml.safe_dump(flow, sort_keys=False), encoding="utf-8")
    page.context.add_cookies([{"name": "afs_ws", "value": "game", "url": studio},
                              {"name": "afs_env", "value": "dev", "url": studio}])
    page.goto(studio + "/")
    page.locator("header.topbar").wait_for()
    return "game"
