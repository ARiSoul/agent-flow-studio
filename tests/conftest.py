"""Core tests use the generic flow tests/fixtures/flows/pipeline (no extensions)."""
import os
import tempfile
from dataclasses import replace
from pathlib import Path

import pytest

from agent_flow_studio import context_sources, engine, hooks, scheduled, sdk_session
from agent_flow_studio.config import settings
from agent_flow_studio.editor import chats, run_reader, uploads
from agent_flow_studio.editor import runner as runner_mod
from agent_flow_studio.editor import server as server_mod
from agent_flow_studio.editor.api import common as api_common
from agent_flow_studio.editor.runs import (
    control,
    events,
    history,
    queue,
    scheduling,
    workspace_context,
)
from agent_flow_studio.tools import artifacts
from agent_flow_studio.tools import io as io_tool

PIPELINE = Path(__file__).parent / "fixtures" / "flows" / "pipeline"

# Never start the real Claude Code to ask for its models (also for the E2E server, which starts
# before the per-test settings below); a test that needs the list writes its own file.
os.environ["AFS_CLI_MODELS_OFF"] = "1"
os.environ["AFS_CLI_MODELS_FILE"] = str(Path(tempfile.mkdtemp(prefix="afs-cli-")) / "cli_models.json")


@pytest.fixture(autouse=True)
def _flows_dir(monkeypatch):
    monkeypatch.setenv("FLOWS_DIR", str(PIPELINE.parent))


@pytest.fixture(autouse=True)
def _runs_dir(tmp_path, monkeypatch):
    """Safety net: no test writes in the real runs/ folder. Fixtures that need the folder use
    the same path (tmp_path / "runs")."""
    s = replace(settings, runs_dir=tmp_path / "runs")
    for mod in (hooks, engine, runner_mod, scheduled, artifacts, io_tool, chats, server_mod, uploads,
                control, events, history, queue, scheduling, workspace_context,  # the runner's parts
                api_common, context_sources,  # the API helpers and the context sources
                sdk_session, run_reader):  # long prompts in files; the assistants' run tools
        monkeypatch.setattr(mod, "settings", s)


@pytest.fixture(autouse=True)
def _agents_dir(tmp_path, monkeypatch):
    """Safety net: the local agent library of the tests is a temporary folder."""
    monkeypatch.setenv("AFS_AGENTS_DIR", str(tmp_path / "agents"))


@pytest.fixture(autouse=True)
def _commands_file(tmp_path, monkeypatch):
    """Safety net: the saved assistant commands of the tests are a temporary file."""
    monkeypatch.setenv("AFS_COMMANDS_FILE", str(tmp_path / "assistant_commands.yaml"))


@pytest.fixture(autouse=True)
def _workspaces(tmp_path, monkeypatch):
    """Safety net: the workspace registry, the studio's workspaces/ folder and the browser
    profiles of the tests are temporary."""
    monkeypatch.setenv("AFS_WORKSPACES_FILE", str(tmp_path / "workspaces.json"))
    monkeypatch.setenv("AFS_WORKSPACES_DIR", str(tmp_path / "workspaces"))
    monkeypatch.setenv("AFS_BROWSER_DIR", str(tmp_path / "browser"))


@pytest.fixture(autouse=True)
def _connection_files(tmp_path, monkeypatch):
    """Safety net: the local and public connectors and the model providers of the tests are
    temporary files (a test that saves a connector never writes the machine's connections.yaml
    or the repository's connections.public.yaml)."""
    monkeypatch.setenv("CONNECTIONS_FILE", str(tmp_path / "connections.yaml"))
    monkeypatch.setenv("PROVIDERS_FILE", str(tmp_path / "providers.yaml"))
    monkeypatch.setenv("AFS_SCHEDULES_DIR", str(tmp_path / "schedules"))
    monkeypatch.setenv("AFS_NOTIFY_OFF", "1")  # no desktop notification from a test
    monkeypatch.setenv("AFS_SYSTEM_TASKS_OFF", "1")  # never a real Task Scheduler task
    monkeypatch.setenv("AFS_STUDIO_FILE", str(tmp_path / "studio.json"))
    monkeypatch.setenv("AFS_SETTINGS_FILE", str(tmp_path / "settings.yaml"))
    monkeypatch.setenv("AFS_SKILLS_CACHE", str(tmp_path / "skills.json"))
    monkeypatch.setenv("AFS_CLI_MODELS_FILE", str(tmp_path / "cli_models.json"))
    monkeypatch.setenv("AFS_CLAUDE_HOME", str(tmp_path / "claude-home"))
    monkeypatch.setenv("AFS_CLAUDE_APP_DATA", str(tmp_path / "claude-app"))
    monkeypatch.setenv("AFS_PUBLIC_CONNECTIONS_FILE", str(tmp_path / "connections.public.yaml"))


@pytest.fixture(autouse=True)
def _memory_keyring(monkeypatch):
    """Safety net: secrets and sign-in tokens saved by a test go to a dictionary, never to the
    machine's keyring (a test may still put its own fake in place)."""
    from agent_flow_studio import providers
    from agent_flow_studio.connections import store
    vault: dict = {}

    class Memory:
        set_password = staticmethod(lambda s, u, v: vault.__setitem__((s, u), v))
        get_password = staticmethod(lambda s, u: vault.get((s, u)))

        @staticmethod
        def delete_password(s, u):
            if (s, u) not in vault:
                import keyring.errors
                raise keyring.errors.PasswordDeleteError(u)
            vault.pop((s, u))

    monkeypatch.setattr(store, "_keyring", lambda: Memory)
    if hasattr(providers, "_keyring"):
        monkeypatch.setattr(providers, "_keyring", lambda: Memory)


@pytest.fixture(autouse=True)
def _claude_config(tmp_path, monkeypatch):
    """Safety net: Claude Code sessions and memory notes of the tests are a temporary folder."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
