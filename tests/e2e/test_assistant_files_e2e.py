"""The assistants take attached files and read runs: a failed run's "Ask the assistant" opens the
chat with the run attached; images and text files are attached (button, paste) and sent as
content blocks; the history shows them again."""
from __future__ import annotations

import base64

import pytest

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

from agent_flow_studio.editor import assistant

pytestmark = pytest.mark.e2e

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")


@pytest.fixture
def seen(monkeypatch):
    """The flow assistant's model: records each turn (text or content blocks) and its tools."""
    got: list[dict] = []

    async def fake(*, prompt, options):
        if isinstance(prompt, str):
            got.append({"text": prompt, "blocks": None, "tools": options.allowed_tools})
        else:
            msgs = [m async for m in prompt]
            content = msgs[0]["message"]["content"]
            got.append({"text": content[-1]["text"], "blocks": [b["type"] for b in content],
                        "tools": options.allowed_tools})
        yield AssistantMessage(content=[TextBlock("I read it: the planner failed with boom.")],
                               model="m", session_id="a-1")
        yield ResultMessage(subtype="success", duration_ms=5, duration_api_ms=5, is_error=False,
                            num_turns=1, session_id="a-1", total_cost_usd=0.001)

    monkeypatch.setattr(assistant, "query", fake)
    return got


def test_ask_the_assistant_about_a_failed_run(page, model, seen):
    model.crash["planner"] = "CLINotFoundError: Claude Code not found at: C:/x/claude.exe"
    page.get_by_role("button", name="Run", exact=True).click()
    page.get_by_role("textbox", name="Topic *").fill("agents")
    page.get_by_role("button", name="▶ Run").click()
    expect(page.get_by_text("Claude Code was not found or did not start")).to_be_visible(timeout=15_000)
    ask = page.locator(".rp-actions .rp-ask")
    expect(ask).to_be_visible(timeout=15_000)
    expect(ask).to_have_text("✦ Ask the assistant")
    ask.click()
    log = page.get_by_role("log", name="Conversation with the assistant")
    expect(log).to_be_visible()
    run_chip = log.locator("a[title='Open this run and step']")
    expect(run_chip).to_contain_text("· step planner")
    assert "step=planner" in run_chip.get_attribute("href")
    expect(log.get_by_text("the planner failed with boom")).to_be_visible()
    (turn,) = seen
    assert "[Run attached:" in turn["text"] and "step planner" in turn["text"]
    assert "mcp__flow_builder__view_run" in turn["tools"]
    assert page.errors == []


def test_attach_an_image_and_a_log_then_see_them_in_the_history(page, seen, tmp_path):
    page.locator(".right-tabs").get_by_role("button", name="Assistant").click()
    (tmp_path / "shot.png").write_bytes(PNG)
    (tmp_path / "run.log").write_text("ERROR something broke\n", encoding="utf-8")
    page.locator(".chat-input input[type=file]").set_input_files(
        [str(tmp_path / "shot.png"), str(tmp_path / "run.log")])
    chips = page.locator(".chat-att")
    expect(chips.get_by_role("img", name="shot.png")).to_be_visible()
    expect(chips.get_by_text("TXT · run.log")).to_be_visible()
    chips.get_by_role("button", name="Remove run.log").click()
    expect(chips.get_by_text("TXT · run.log")).to_have_count(0)
    # a screenshot pasted into the message box
    page.get_by_role("textbox", name="Message to the assistant").evaluate("""(el, bytes) => {
        const dt = new DataTransfer();
        dt.items.add(new File([new Uint8Array(bytes)], "pasted.png", {type: "image/png"}));
        el.dispatchEvent(new ClipboardEvent("paste", {clipboardData: dt, bubbles: true, cancelable: true}));
    }""", list(PNG[:-1]) + [PNG[-1] ^ 1])  # other bytes: another file
    expect(chips.get_by_role("img")).to_have_count(2)
    page.get_by_role("textbox", name="Message to the assistant").fill("What is this?")
    page.get_by_role("button", name="Send").click()
    log = page.get_by_role("log", name="Conversation with the assistant")
    expect(log.get_by_text("the planner failed with boom")).to_be_visible()
    assert seen[-1]["blocks"] == ["image", "text", "image", "text", "text"]
    assert seen[-1]["text"].endswith("What is this?")
    expect(log.locator(".chat-msg.user img")).to_have_count(2)
    page.reload()
    page.locator(".right-tabs").get_by_role("button", name="Assistant").click()
    img = page.get_by_role("log", name="Conversation with the assistant").get_by_role("img", name="shot.png")
    expect(img).to_be_visible()
    assert img.evaluate("i => i.naturalWidth") == 1  # served again from the conversation
    assert page.errors == []
