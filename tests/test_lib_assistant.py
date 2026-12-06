"""Library assistant (chat in the Agent library window): read tools, proposals built on the form
and checked like Save (never saved), locked-down options, the endpoint and its chat history. No
real model is called."""
import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient

from agent_flow_studio.builder import library
from agent_flow_studio.editor import chats, lib_assistant
from agent_flow_studio.editor.lib_assistant import Form, Proposals, build_options
from agent_flow_studio.editor.server import create_app

H = {"X-Flow-Editor": "1"}


def call(p: Proposals, tool_name: str, /, **args) -> tuple[bool, str]:
    t = {t.name: t for t in p.tools()}[tool_name]
    r = asyncio.run(t.handler(args))
    return not r.get("is_error"), r["content"][0]["text"]


def test_view_tools():
    library.save_local("mine", "Mine", {"description": "Mine does things."}, "P.")
    p = Proposals(Form(id="draft_one", title="Draft", agent_yaml="description: D.\n",
                       prompt="Hello", location="local", is_new=True))
    good, text = call(p, "view_library")
    assert good and "mine" in json.loads(text)
    good, text = call(p, "view_library", id="mine")
    assert good and "Mine does things." in json.loads(text)["agent_yaml"]
    assert not call(p, "view_library", id="nope")[0]
    good, text = call(p, "view_form")
    assert good and "draft_one" in text and "Hello" in text
    assert "no agent open" in call(Proposals(None), "view_form")[1]
    good, text = call(p, "view_catalog")
    assert good and "workspace.read" in json.loads(text)["tools"]
    assert call(p, "view_connections")[0]


def test_propose_from_the_form_sends_only_changes():
    p = Proposals(Form(id="x_agent", title="X", agent_yaml="description: Old.\ntools: [workspace.read]\n",
                       prompt="P.", location="local", is_new=False))
    good, text = call(p, "propose_agent", id="x_agent", title="X", description="New.")
    assert good, text
    item = p.items["x_agent"]
    assert item["agent"]["tools"] == ["workspace.read"] and item["agent"]["description"] == "New."
    assert item["prompt"] == "P."
    assert not (library.local_dir() / "x_agent").exists()  # never saved


def test_second_proposal_builds_on_the_first():
    p = Proposals(None)
    assert call(p, "propose_agent", id="a_agent", title="A", description="Does A.",
                prompt="Do A.")[0]
    good, text = call(p, "propose_agent", id="a_agent",
                      outputs={"result": {"type": "markdown"}})
    assert good, text
    item = p.items["a_agent"]
    assert item["agent"]["description"] == "Does A." and "result" in item["agent"]["outputs"]
    assert item["title"] == "A"


def test_base_library_and_none():
    library.save_local("base_one", "Base", {"description": "From the library."}, "Lib prompt.")
    p = Proposals(Form(id="other", agent_yaml="description: Form.\n", prompt="F."))
    assert call(p, "propose_agent", id="copy_one", title="Copy", base="library:base_one")[0]
    assert p.items["copy_one"]["agent"]["description"] == "From the library."
    assert p.items["copy_one"]["prompt"].strip() == "Lib prompt."
    assert not call(p, "propose_agent", id="empty_one", base="none")[0]  # no prompt
    assert not call(p, "propose_agent", id="c2", base="library:nope")[0]


def test_location_is_the_forms(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "private_terms.txt").write_text("acme\n", encoding="utf-8")
    p = Proposals(Form(id="rev", agent_yaml="", prompt="", location="public"))
    good, text = call(p, "propose_agent", id="rev_agent", title="Rev",
                      description="Reviews acme code.", prompt="P.")
    assert not good and "acme" in text
    schema = {t.name: t for t in p.tools()}["propose_agent"].input_schema
    assert "location" not in schema["properties"]
    assert "auto" not in schema["properties"]["autonomy"]["enum"]


def test_auto_and_links_are_refused():
    p = Proposals(None)
    good, text = call(p, "propose_agent", id="z_agent", title="Z", description="D.", prompt="P.",
                      autonomy="auto", inputs={"a": {"type": "text", "from": "x.y"}})
    assert not good and "auto" in text and "from" in text
    assert not p.items


def test_a_bad_form_yaml_is_an_error():
    p = Proposals(Form(id="x", agent_yaml="description: [unclosed\n", prompt="P."))
    good, text = call(p, "propose_agent", id="x_agent", description="D.")
    assert not good and "YAML" in text


def test_options_are_locked_down():
    o = build_options(Proposals(None), None, "pt")
    assert o.tools == [] and o.permission_mode == "dontAsk" and o.setting_sources == []
    assert set(o.mcp_servers) == {"library_builder"}
    assert all(t.startswith("mcp__library_builder__") for t in o.allowed_tools)
    assert {"Agent", "Task", "Bash", "Write", "Read"} <= set(o.disallowed_tools)
    assert o.hooks["PreToolUse"][0].on_failure == "block"
    assert "European Portuguese" in o.system_prompt


def test_endpoint_streams_with_the_form(tmp_path: Path, monkeypatch):
    seen: dict = {}

    async def fake_chat(message, form=None, session_id=None, lang=None, command=None, **_):
        seen.update(message=message, form=form.id if form else None, lang=lang)
        yield {"type": "done", "library": []}

    monkeypatch.setattr(lib_assistant, "chat", fake_chat)
    (tmp_path / "flows").mkdir()
    c = TestClient(create_app(tmp_path / "flows", allowed_hosts=["testserver"]))
    body = {"message": "an agent that reviews diffs", "lang": "es",
            "form": {"id": "x", "title": "", "agent_yaml": "", "prompt": "", "location": "local",
                     "is_new": True}}
    assert c.post("/api/assist/library", json=body).status_code == 403  # no header
    r = c.post("/api/assist/library", json=body, headers=H)
    assert [json.loads(x)["type"] for x in r.text.splitlines()] == ["done"]
    assert seen == {"message": "an agent that reviews diffs", "form": "x", "lang": "es"}
    r = c.post("/api/assist/library", json={"message": "hi"}, headers=H)
    assert r.status_code == 200 and seen["form"] is None


def test_library_chat_history_key(tmp_path: Path):
    assert chats.FLOW.fullmatch("@library")
    (tmp_path / "flows").mkdir()
    c = TestClient(create_app(tmp_path / "flows", allowed_hosts=["testserver"]))
    r = c.put("/api/chats/@library/abcdefgh12", headers=H,
              json={"title": "t", "session_id": None, "cost": 0, "items": []})
    assert r.status_code == 200, r.text
    assert [x["id"] for x in c.get("/api/chats/@library").json()] == ["abcdefgh12"]
