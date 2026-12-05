"""The models of this machine's Claude Code: asked once when the editor starts (no model call),
kept without the account, and shown to every model field (the real model of the default and of
each alias). No real CLI: the SDK client is replaced."""
import asyncio
import json

from fastapi.testclient import TestClient

from agent_flow_studio import cli_models
from agent_flow_studio.editor.server import create_app

INFO = {
    "account": {"email": "someone@example.invalid", "organization": "Org", "subscriptionType": "max"},
    "models": [
        {"value": "default", "resolvedModel": "claude-opus-5-5", "displayName": "Default (recommended)",
         "description": "Opus 5.5 · Best for everyday, complex tasks"},
        {"value": "opus", "resolvedModel": "claude-opus-5-5", "displayName": "Opus 5.5"},
        {"value": "sonnet", "resolvedModel": "claude-sonnet-5-5", "displayName": "Sonnet 5.5"},
        {"value": "claude-opus-4-8", "resolvedModel": "claude-opus-4-8", "displayName": "Opus 4.8"},
        {"bad": "entry"},
    ],
}


class FakeClient:
    def __init__(self, options):
        assert options.setting_sources == [] and options.tools == []  # as the studio's sessions

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def get_server_info(self):
        return INFO


def _probe(monkeypatch, client=FakeClient):
    import claude_agent_sdk
    monkeypatch.setattr(claude_agent_sdk, "ClaudeSDKClient", client)
    monkeypatch.delenv("AFS_CLI_MODELS_OFF", raising=False)
    return asyncio.run(cli_models.probe())


def test_the_probe_keeps_the_models_and_never_the_account(monkeypatch):
    assert _probe(monkeypatch)
    raw = cli_models.cache_file().read_text(encoding="utf-8")
    assert "example.invalid" not in raw and "account" not in raw and "Org" not in raw
    s = cli_models.summary()
    assert s["default"] == "claude-opus-5-5"
    assert s["resolve"] == {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5",
                            "claude-opus-4-8": "claude-opus-4-8"}
    assert s["names"]["claude-opus-5-5"] == "Opus 5.5"  # not "Default (recommended)"
    # every exact id, also the ones the aliases stand for: by family, newest first
    assert s["extra"] == ["claude-opus-5-5", "claude-opus-4-8", "claude-sonnet-5-5"]
    assert cli_models.with_extra(["inherit", "opus"]) == [
        "inherit", "opus", "claude-opus-5-5", "claude-opus-4-8", "claude-sonnet-5-5"]


def test_the_order_is_by_family_and_newest_first():
    ms = [{"value": v, "resolved": v, "name": ""} for v in (
        "claude-haiku-4-5-20251001", "claude-fable-5", "claude-opus-4-8", "claude-fable-5-2",
        "claude-sonnet-5", "claude-fable-5-1", "other-model")]
    assert cli_models.fixed_ids(ms) == [
        "claude-fable-5-2", "claude-fable-5-1", "claude-fable-5", "claude-opus-4-8",
        "claude-sonnet-5", "claude-haiku-4-5-20251001", "other-model"]


def test_off_or_failing_keeps_the_last_list(monkeypatch):
    assert _probe(monkeypatch)

    class Broken(FakeClient):
        async def get_server_info(self):
            raise RuntimeError("not signed in")

    assert _probe(monkeypatch, Broken) is None
    assert cli_models.summary()["default"] == "claude-opus-5-5"
    monkeypatch.setenv("AFS_CLI_MODELS_OFF", "1")
    assert asyncio.run(cli_models.probe()) is None


def test_nothing_known_yet():
    assert cli_models.summary() == {"default": None, "resolve": {}, "names": {}, "extra": [],
                                    "checked": None}
    cli_models.cache_file().write_text("{not json", encoding="utf-8")
    assert cli_models.load() is None


def test_the_catalog_and_studio_settings_carry_them(monkeypatch, tmp_path):
    _probe(monkeypatch)
    monkeypatch.setenv("AFS_CLI_MODELS_OFF", "1")  # the app's start does not ask again
    c = TestClient(create_app(tmp_path / "flows", allowed_hosts=["testserver"]))
    cat = c.get("/api/catalog").json()
    assert cat["cli_models"]["default"] == "claude-opus-5-5"
    assert "claude-opus-4-8" in cat["models"] and cat["models"].count("opus") == 1
    st = c.get("/api/studio-settings").json()
    assert st["cli_models"]["resolve"]["sonnet"] == "claude-sonnet-5-5"
    assert "example.invalid" not in json.dumps(cat) + json.dumps(st)
