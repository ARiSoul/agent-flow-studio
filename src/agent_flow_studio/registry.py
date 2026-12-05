"""Builds the in-process MCP servers (core + extensions) and the list of tools."""
from claude_agent_sdk import create_sdk_mcp_server

from .extensions import LOADED
from .tools import artifacts, ask, connections, git, io, preview
from .tools import context as context_tools

_GROUPS = {
    "artifacts": [artifacts.save_artifact, artifacts.read_artifact],
    "connections": [connections.http_get, connections.http_write, connections.run_action],
    # typed inputs/outputs of the agents, and the files of the run
    "io": [io.get_inputs, io.set_output, io.read_file, io.view_image, io.view_video,
           ask.ask_person, ask.note_assumption],
    "workspace": [git.git],  # read-only git; the other workspace.* tools are native (catalog.py)
    # a look at the workspace's web app (preview.url): a screenshot and its console errors
    "preview": [preview.screenshot],
    # the workspace context on demand (the prompt has its index only)
    "context": [context_tools.read, context_tools.search, context_tools.skill,
                context_tools.skill_search, context_tools.source],
    **LOADED.tool_groups,
}

MCP_SERVERS = {
    name: create_sdk_mcp_server(name=name, version="0.1.0", tools=tools)
    for name, tools in _GROUPS.items()
}


def t(server: str, tool_name: str) -> str:
    """Full tool name, as the SDK exposes it."""
    return f"mcp__{server}__{tool_name}"


ALL_TOOLS = [t(s, x.name) for s, tools in _GROUPS.items() for x in tools]
