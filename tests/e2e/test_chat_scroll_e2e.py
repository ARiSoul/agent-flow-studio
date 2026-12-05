"""A long assistant conversation in a real browser: the tab opens at its end (also when it was
loaded while the tab was hidden), a person who scrolled up keeps their place and gets
"Go to the end"."""
from __future__ import annotations

import time

import pytest

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

pytestmark = pytest.mark.e2e

GAP = "l => l.scrollHeight - l.scrollTop - l.clientHeight"


def _at_end(log) -> bool:
    """The log reaches its end within a second (its height settles after the tab shows)."""
    for _ in range(20):
        if log.evaluate(GAP) < 2:
            return True
        time.sleep(0.05)
    return False


def _long_chat(page) -> None:
    items = []
    for i in range(30):
        items += [{"kind": "user", "text": f"Question {i}"},
                  {"kind": "assistant", "text": f"Answer {i}\n\n" + "A long line of text. " * 30}]
    status = page.evaluate("""async (items) => (await fetch('/api/chats/parallel/abcdef012345', {
        method: 'PUT', headers: {'Content-Type': 'application/json', 'X-Flow-Editor': '1'},
        body: JSON.stringify({title: 'Long', session_id: null, cost: 0, items})})).status""", items)
    assert status == 200


def test_a_long_conversation_opens_at_its_end_and_keeps_a_place_read_above(page, studio):
    _long_chat(page)
    page.reload()  # the conversation loads while the Assistant tab is hidden
    page.locator(".react-flow__node[data-id='planner']").wait_for()
    tab = page.locator(".right-tabs").get_by_role("button", name="Assistant")
    tab.click()
    log = page.get_by_role("log", name="Conversation with the assistant")
    expect(log.get_by_text("Answer 29")).to_be_attached()
    assert _at_end(log)
    jump = page.get_by_role("button", name="Go to the end")
    expect(jump).to_have_count(0)

    log.evaluate("l => { l.scrollTop = 200; }")  # the person reads above
    expect(jump).to_be_visible()
    page.locator(".right-tabs").get_by_role("button", name="Properties").click()
    tab.click()
    assert log.evaluate("l => l.scrollTop") == 200  # the same place, not the end, not the top
    expect(jump).to_be_visible()

    jump.click()
    assert _at_end(log)
    expect(jump).to_have_count(0)
    assert not page.errors
