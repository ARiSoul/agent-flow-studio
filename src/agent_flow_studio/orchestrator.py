"""Runs a flow (flows/<name>/flow.yaml) compiled for the Claude Agent SDK."""
from collections.abc import AsyncIterator

from claude_agent_sdk import ClaudeAgentOptions, Message

from .builder import load_flow
from .sdk_session import query


def build_options(flow: str, resume: str | None = None) -> ClaudeAgentOptions:
    return load_flow(flow, resume=resume).options


async def run_flow(flow: str, run_input: str, resume: str | None = None) -> AsyncIterator[Message]:
    compiled = load_flow(flow, resume=resume)
    async for message in query(prompt=compiled.task(run_input), options=compiled.options):
        yield message
