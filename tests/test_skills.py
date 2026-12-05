"""Skills of the machine (the person's Claude Code skills, CLI plugins, desktop-app plugins) with
the workspace's, their on/off levels (studio or workspace → flow → agent), the prompt's list, the
skill tools and the API. A fake ~/.claude and app folder (AFS_CLAUDE_HOME, AFS_CLAUDE_APP_DATA)."""
import asyncio
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent_flow_studio import skills, studio_settings, workspaces
from agent_flow_studio.builder.compile import _skills_allowed, agent_skills, compile_agent
from agent_flow_studio.builder.spec import FlowSpec
from agent_flow_studio.editor.server import create_app
from agent_flow_studio.editor.validation import _validate
from agent_flow_studio.tools import context as ctx_tool

H = {"X-Flow-Editor": "1"}
FLOW = {"version": 1, "name": "fix", "title": "Fix", "task": "Fix {input}.", "execution": "graph",
        "start": "coder", "agents": {"coder": {"description": "Fixes.", "prompt": "Fix."}}}


def _skill(folder: Path, name: str, desc: str, body: str = "Steps.") -> Path:
    d = folder / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\n---\n{body}\n",
                                encoding="utf-8")
    return d


@pytest.fixture
def machine():
    """~/.claude with a personal skill, an enabled and a disabled CLI plugin; the desktop app
    with two copies of one plugin (the newest is read)."""
    home = Path(os.environ["AFS_CLAUDE_HOME"])
    _skill(home / "skills", "notes", "How I write notes.")
    on, off = home / "plugins" / "cache" / "tools" / "1", home / "plugins" / "cache" / "other" / "1"
    _skill(on / "skills", "debug", "Find the cause of a bug before fixing it. " + "x" * 300)
    _skill(off / "skills", "hidden", "Never listed.")
    (home / "settings.json").write_text(json.dumps(
        {"enabledPlugins": {"tools@mkt": True, "other@mkt": False}}), encoding="utf-8")
    (home / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {
        "tools@mkt": [{"installPath": str(on)}], "other@mkt": [{"installPath": str(off)}]}}),
        encoding="utf-8")
    app = Path(os.environ["AFS_CLAUDE_APP_DATA"])
    for i, (ver, desc) in enumerate((("old", "Old copy."), ("new", "Plan before you build."))):
        p = app / "acct" / "rpm" / ver / f"plugin_{i}"
        (p / ".claude-plugin").mkdir(parents=True)
        (p / ".claude-plugin" / "plugin.json").write_text('{"name": "powers"}', encoding="utf-8")
        _skill(p / "skills", "plan", desc)
        os.utime(p / ".claude-plugin" / "plugin.json", (1000 + i, 1000 + i))
    return home


def _names(items):
    return [s["name"] for s in items]


def test_the_machine_skills_are_found_once(machine):
    got = skills.machine()
    assert _names(got["skills"]) == ["~/notes", "tools:debug", "powers:plan"]
    assert got["skills"][2]["description"] == "Plan before you build."  # the newest copy
    assert all(s["found"] for s in got["sources"])
    assert skills.cache_file().exists()


def test_refresh_says_what_is_new_gone_and_missing(machine):
    skills.machine()
    _skill(machine / "skills", "review", "Review a change.")
    import shutil
    shutil.rmtree(Path(os.environ["AFS_CLAUDE_APP_DATA"]))  # the app moved its folder
    r = skills.refresh()
    assert r["added"] == ["~/review"] and r["removed"] == ["powers:plan"]
    assert [s["kind"] for s in r["missing_sources"]] == ["app"]


def test_off_levels_are_inherited_down(machine, tmp_path):
    ws = workspaces.create("shop", "local")
    _skill(ws.folder / "skills", "release", "Cut a release.")
    spec = FlowSpec.model_validate(FLOW)
    with workspaces.using(ws):
        assert _names(agent_skills(spec, "coder")) == ["release", "~/notes", "tools:debug",
                                                       "powers:plan"]
        ws.spec = ws.spec.model_copy(update={"skills_off": ["tools:debug"]})
        workspaces.save(ws)
    ws = workspaces.get("shop")
    with workspaces.using(ws):
        spec = FlowSpec.model_validate({**FLOW, "skills_off": ["release"], "agents": {"coder": {
            **FLOW["agents"]["coder"], "skills_off": ["~/notes"]}}})
        assert _names(agent_skills(spec, "coder")) == ["powers:plan"]
    # the studio's list is for its own workspace only
    studio_settings.save(studio_settings.StudioSettings(skills_off=["powers:plan"]))
    with workspaces.using(ws):
        assert "powers:plan" in _names(agent_skills(FlowSpec.model_validate(FLOW), "coder"))
    with workspaces.using(workspaces.STUDIO_WS):
        assert _names(agent_skills(FlowSpec.model_validate(FLOW), "coder")) == ["~/notes",
                                                                               "tools:debug"]


def test_the_prompt_lists_names_and_a_short_description(machine, tmp_path):
    spec = FlowSpec.model_validate(FLOW)
    with workspaces.using(workspaces.STUDIO_WS):
        opts = compile_agent(spec, tmp_path, "coder")
    p = opts.system_prompt
    assert "## Skills" in p and "`tools:debug`: Find the cause" in p and "x" * 200 not in p
    assert "Steps." not in p  # never the text
    assert "io.ask_person" in p and "never permission" in p
    assert {"mcp__context__skill", "mcp__context__skill_search"} <= set(opts.allowed_tools)


def _call(fn, **args):
    out = asyncio.run(fn.handler(args))
    text = out["content"][0]["text"]
    return out.get("is_error", False), (json.loads(text) if text.startswith(("{", "[")) else text)


def test_the_skill_tools_read_and_find_only_the_agents_skills(machine):
    spec = FlowSpec.model_validate({**FLOW, "skills_off": ["~/notes"]})
    with workspaces.using(workspaces.STUDIO_WS):
        ctx_tool.configure_skills("r", _skills_allowed(spec))
    try:
        bad, part = _call(ctx_tool.skill, run_id="r", agent="coder", name="powers:plan")
        assert not bad and "Plan before you build." in part["text"]
        bad, text = _call(ctx_tool.skill, run_id="r", agent="coder", name="~/notes")
        assert bad and "no skill" in text  # turned off by the flow
        bad, text = _call(ctx_tool.skill, run_id="r", agent="coder", name="tools:debug",
                          file="../../hidden/SKILL.md")
        assert bad and "its files: SKILL.md" in text
        bad, found = _call(ctx_tool.skill_search, run_id="r", agent="coder", query="bug cause")
        assert not bad and _names(found["skills"]) == ["tools:debug"]
        bad, text = _call(ctx_tool.skill, run_id="r", agent="other", name="powers:plan")
        assert bad and "no skills for you" in text
    finally:
        ctx_tool.release_run("r")


def test_the_old_skills_field_is_a_warning(machine, tmp_path):
    raw = {**FLOW, "agents": {"coder": {**FLOW["agents"]["coder"], "skills": ["x"]}}}
    with workspaces.using(workspaces.STUDIO_WS):
        out = _validate(raw, {})
    assert out["ok"] and any(w.get("code") == "validate.skills_old" for w in out["warnings"])


def test_the_api_lists_refreshes_and_saves_the_top_level(machine, tmp_path):
    c = TestClient(create_app(tmp_path, allowed_hosts=["testserver"]))
    got = c.get("/api/skills").json()
    assert got["top"] == {"level": "studio", "name": "studio", "off": []}
    assert _names(got["skills"]) == ["~/notes", "tools:debug", "powers:plan"]
    assert len(got["skills"][1]["description"]) <= 300 and "folder" not in got["skills"][1]
    assert c.post("/api/skills/refresh").status_code == 403  # no editor header
    r = c.post("/api/skills/refresh", headers=H).json()
    assert r["refresh"]["count"] == 3 and r["refresh"]["missing_sources"] == []
    c.put("/api/studio-settings", json={"skills_off": ["tools:debug"]}, headers=H)
    assert c.get("/api/skills").json()["top"]["off"] == ["tools:debug"]
    ws = workspaces.create("shop", "local")
    c.cookies.set("afs_ws", ws.name)
    assert c.put("/api/workspaces/shop", json={"skills_off": ["~/notes"]}, headers=H).status_code == 200
    assert c.get("/api/skills").json()["top"] == {"level": "workspace", "name": "shop",
                                                  "off": ["~/notes"]}


def test_a_skill_header_is_read_as_yaml():
    """Folded (`>`) and quoted descriptions, as in plugin skills; a broken header still gives
    its plain lines; aliases are refused."""
    from agent_flow_studio.claude_sessions import _frontmatter
    folded = "---\nname: guide\ndescription: >\n  Stop and check\n  this skill.\n---\nbody"
    assert _frontmatter(folded)["description"] == "Stop and check this skill."
    quoted = "---\nname: a\ndescription: 'Shape output: lead with the action.'\n---\n"
    assert _frontmatter(quoted)["description"] == "Shape output: lead with the action."
    broken = "---\nname: a\ndescription: x: y: [\n---\n"
    assert _frontmatter(broken)["name"] == "a"
    bomb = "---\na: &x [1, 2]\nb: *x\nname: n\n---\n"
    assert _frontmatter(bomb) == {"a": "&x [1, 2]", "b": "*x", "name": "n"}  # never expanded


def test_a_plugin_has_only_the_skills_it_declares(tmp_path):
    """Plugins of a marketplace repository share one `skills/` folder; each declares its own
    folders in marketplace.json (or plugin.json), as the CLI reads them. Paths out are ignored."""
    repo = tmp_path / "repo"
    for n in ("academy", "pdf", "docx"):
        _skill(repo / "skills", n, f"The {n} skill.")
    (repo / ".claude-plugin").mkdir()
    (repo / ".claude-plugin" / "marketplace.json").write_text(json.dumps({"plugins": [
        {"name": "academy-guide", "skills": ["./skills/academy"]},
        {"name": "documents", "skills": ["./skills/pdf", "./skills/docx", "../../outside"]},
    ]}), encoding="utf-8")
    assert _names(skills._plugin_skills(repo, "academy-guide", "plugin")) == ["academy-guide:academy"]
    assert _names(skills._plugin_skills(repo, "documents", "plugin")) == ["documents:docx",
                                                                         "documents:pdf"]
    assert len(skills._plugin_skills(repo, "not-listed", "plugin")) == 3  # no list: all of skills/
    (repo / ".claude-plugin" / "plugin.json").write_text('{"name": "x", "skills": "./skills/pdf"}',
                                                         encoding="utf-8")
    assert _names(skills._plugin_skills(repo, "academy-guide", "plugin")) == ["academy-guide:pdf"]
