"""The model chain: agent → flow → workspace → studio (this machine) → AFS_MODEL → the CLI's
default, with where each model comes from (the editor shows it). No real model is called."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from agent_flow_studio import studio_settings, workspaces
from agent_flow_studio.builder import compile as compile_mod
from agent_flow_studio.builder.compile import CompiledGraph, model_ref
from agent_flow_studio.builder.spec import FlowSpec
from agent_flow_studio.editor.server import create_app
from agent_flow_studio.policy import WritePolicy

H = {"X-Flow-Editor": "1"}


def _spec(flow_model=None, agent_model=None) -> FlowSpec:
    return FlowSpec.model_validate({
        "version": 1, "name": "hello", "title": "Hello", "execution": "graph", "model": flow_model,
        "task": "Say {input}.", "start": "writer",
        "agents": {"writer": {"description": "Writes.", "prompt": "Write.",
                              "model": agent_model}}})


@pytest.fixture
def shop():
    ws = workspaces.create("shop", "local", title="Shop")
    assert ws.spec is not None
    return ws


def _ws_model(ws, model):
    ws.spec = ws.spec.model_copy(update={"model": model})
    workspaces.save(ws)


def test_each_level_wins_over_the_ones_above(shop, monkeypatch):
    a = lambda s: s.agents["writer"]
    with workspaces.using(shop):
        assert model_ref(_spec(), a(_spec())) == (None, None)  # the Claude CLI's default
        monkeypatch.setattr(compile_mod, "settings", replace(compile_mod.settings, model="haiku"))
        assert model_ref(_spec(), a(_spec())) == ("haiku", "env")
        studio_settings.save(studio_settings.StudioSettings(model="sonnet"))
        assert model_ref(_spec(), a(_spec())) == ("sonnet", "studio")
        _ws_model(shop, "opus")
        assert model_ref(_spec(), a(_spec())) == ("opus", "workspace")
        assert model_ref(None) == ("opus", "workspace")  # the workspace level itself
        s = _spec(flow_model="haiku")
        assert model_ref(s, a(s)) == ("haiku", "flow")
        s = _spec(flow_model="haiku", agent_model="sonnet")
        assert model_ref(s, a(s)) == ("sonnet", "agent")
        s = _spec(agent_model="inherit")
        assert model_ref(s, a(s)) == ("opus", "workspace")
        s = _spec(flow_model="inherit", agent_model="inherit")  # never sent to the CLI as a name
        assert model_ref(s, a(s)) == ("opus", "workspace")
    # the studio's own workspace has no workspace level
    with workspaces.using(workspaces.STUDIO_WS):
        assert model_ref(_spec(), a(_spec())) == ("sonnet", "studio")


def test_a_changed_parent_model_changes_an_inheriting_node(shop, tmp_path):
    def fp(spec):
        g = CompiledGraph(spec=spec, flow_dir=tmp_path, policy=WritePolicy(), workspace=None)
        return g.fingerprint("writer")
    with workspaces.using(shop):
        before = fp(_spec())
        _ws_model(shop, "opus")
        assert fp(_spec()) != before  # inherited: the workspace change reaches the node
        own = fp(_spec(agent_model="haiku"))
        _ws_model(shop, "sonnet")
        assert fp(_spec(agent_model="haiku")) == own  # its own model: nothing above matters


def test_the_api_saves_the_studio_and_workspace_models(shop, tmp_path):
    c = TestClient(create_app(tmp_path, allowed_hosts=["testserver"]))
    r = c.put("/api/studio-settings", json={"model": "sonnet"}, headers=H)
    assert r.status_code == 200 and r.json()["settings"]["model"] == "sonnet"
    assert r.json()["default"] == {"model": "sonnet", "from": "studio"}
    assert c.put("/api/studio-settings", json={"model": "nowhere/x"},
                 headers=H).status_code == 422  # an unknown provider
    assert c.put("/api/studio-settings", json={"model": "x"}).status_code == 403  # no header
    cat = c.get("/api/catalog").json()
    assert (cat["default_model"], cat["default_from"]) == ("sonnet", "studio")
    assert c.put("/api/workspaces/shop", json={"model": "nowhere/x"}, headers=H).status_code == 422
    assert c.put("/api/workspaces/shop", json={"model": "opus"}, headers=H).status_code == 200
    c.cookies.set("afs_ws", "shop")
    cat = c.get("/api/catalog").json()
    assert (cat["default_model"], cat["default_from"]) == ("opus", "workspace")
    assert cat["models"][:5] == ["inherit", "fable", "opus", "sonnet", "haiku"]  # the CLI's aliases
    assert workspaces.get("shop").spec.model == "opus"
