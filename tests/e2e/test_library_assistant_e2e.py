"""The Agent library window's assistant in a real browser: describe an agent, a checked proposal
card, "Fill the form", Save; the discard question only after edits typed by hand; a proposal for
another existing agent opens it and Save replaces it."""
from __future__ import annotations

import re

import pytest

from agent_flow_studio.builder import library
from agent_flow_studio.builder.library_proposal import propose
from agent_flow_studio.editor import lib_assistant

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

pytestmark = pytest.mark.e2e

REVIEWER = {"description": "Reviews a change and lists the problems.",
            "prompt": "Review the change. Cite file:line for every problem.",
            "inputs": {"change": {"type": "text", "description": "The diff to review"}},
            "outputs": {"report": {"type": "markdown"}}}


@pytest.fixture
def replies(monkeypatch):
    """The fake assistant: each message gets the next proposal of this list (fields for
    `propose`, built on the form the window sent, as the real tool does)."""
    queue: list[tuple[str, str, dict]] = []
    seen: list = []

    async def fake_chat(message, form=None, session_id=None, lang=None, command=None, **_):
        seen.append(form)
        agent_id, title, fields = queue.pop(0)
        r = propose(agent_id, title, {}, "", fields, form.location if form else "local")
        assert r["ok"], r
        yield {"type": "text", "text": f"Here is {agent_id}."}
        yield {"type": "done", "session_id": "s-lib", "cost": 0.0, "turns": 1, "max_turns": 60,
               "is_error": False, "limit": False, "library": [r["proposal"]]}

    monkeypatch.setattr(lib_assistant, "chat", fake_chat)
    return queue, seen


def _open(page):
    page.set_viewport_size({"width": 1180, "height": 900})
    page.get_by_role("button", name="Manage").click()
    return page.get_by_role("dialog", name="Agent library")


def _ask(win, text):
    win.get_by_role("textbox", name="Message to the assistant").fill(text)
    win.get_by_role("button", name="Send").click()


def test_describe_fill_and_save(page, replies):
    queue, seen = replies
    queue.append(("change_reviewer", "Change reviewer", REVIEWER))
    win = _open(page)
    win.get_by_role("button", name="+ New agent").click()
    chat = win.get_by_role("region", name="Library assistant")
    expect(chat).to_be_visible()  # a new agent opens the assistant
    _ask(win, "An agent that reviews a change")
    expect(chat.get_by_text("Here is change_reviewer.")).to_be_visible()
    chat.get_by_role("button", name="Fill the form").click()
    expect(win.get_by_role("textbox", name="Library id")).to_have_value("change_reviewer")
    expect(win.get_by_role("textbox", name="Definition (YAML)")).to_have_value(
        re.compile("change:"))
    save = win.get_by_role("button", name="Save", exact=True)
    expect(save).to_be_enabled()
    save.click()
    expect(win.get_by_role("listitem").filter(has_text="change_reviewer · Local")).to_be_visible()
    assert library.list_agents()["change_reviewer"].spec.inputs["change"].type == "text"
    assert seen[0] is not None and seen[0].is_new  # the window sent its (new) form
    assert page.errors == []


def test_fill_asks_only_after_hand_edits(page, replies):
    queue, _ = replies
    queue += [("summary_writer", "Summary writer", {"description": "Summarises.", "prompt": "One."}),
              ("summary_writer", "Summary writer", {"description": "Summarises.", "prompt": "Two."}),
              ("summary_writer", "Summary writer", {"description": "Summarises.", "prompt": "Three."})]
    win = _open(page)
    win.get_by_role("button", name="Assistant").click()
    chat = win.get_by_role("region", name="Library assistant")
    prompt = win.get_by_role("textbox", name="Prompt", exact=True)
    for n, text in enumerate(["One.", "Two."]):
        _ask(win, f"message {n}")
        chat.get_by_role("button", name="Fill the form").nth(n).click()
        expect(prompt).to_have_value(text)  # refining by talking: no question
    expect(page.get_by_role("dialog", name="Discard your changes?")).to_have_count(0)
    prompt.fill("Typed by hand.")
    _ask(win, "message 2")
    chat.get_by_role("button", name="Fill the form").nth(2).click()
    question = page.get_by_role("dialog", name="Discard your changes?")
    expect(question).to_be_visible()
    question.get_by_role("button", name="Cancel").click()
    expect(prompt).to_have_value("Typed by hand.")  # kept
    assert page.errors == []


def test_a_proposal_for_another_agent_opens_it_and_save_replaces_it(page, replies):
    library.save_local("old_helper", "Old helper", {"description": "Helps."}, "Old prompt.")
    library.save_local("other_one", "Other", {"description": "Other."}, "Other prompt.")
    queue, _ = replies
    queue.append(("old_helper", "Old helper", {"description": "Helps better.", "prompt": "New."}))
    page.reload()
    win = _open(page)
    win.get_by_role("listitem").filter(has_text="other_one").click()
    win.get_by_role("button", name="Assistant").click()
    chat = win.get_by_role("region", name="Library assistant")
    _ask(win, "Improve old_helper")
    expect(chat.get_by_text("Replaces old_helper")).to_be_visible()
    chat.get_by_role("button", name="Fill the form").click()
    expect(win.get_by_role("textbox", name="Library id")).to_have_value("old_helper")
    win.get_by_role("button", name="Save", exact=True).click()
    expect(win.get_by_role("status")).to_have_text("Saved to the library as old_helper.")
    assert library.list_agents()["old_helper"].prompt.strip() == "New."
    assert page.errors == []


def test_leaving_an_agent_with_hand_edits_asks_first(page, replies):
    library.save_local("agent_a", "Agent A", {"description": "A."}, "Prompt A.")
    library.save_local("agent_b", "Agent B", {"description": "B."}, "Prompt B.")
    queue, _ = replies
    queue.append(("agent_b", "Agent B", {"description": "B better.", "prompt": "New B."}))
    page.reload()
    win = _open(page)
    win.get_by_role("listitem").filter(has_text="agent_a").click()
    prompt = win.get_by_role("textbox", name="Prompt", exact=True)
    prompt.fill("Typed in A.")
    win.get_by_role("button", name="Assistant").click()
    _ask(win, "Improve agent_b")
    win.get_by_role("region", name="Library assistant").get_by_role(
        "button", name="Fill the form").click()
    question = page.get_by_role("dialog", name="Discard your changes?")
    expect(question).to_be_visible()
    question.get_by_role("button", name="Cancel").click()
    expect(win.get_by_role("textbox", name="Library id")).to_have_value("agent_a")
    expect(prompt).to_have_value("Typed in A.")
    assert page.errors == []


def test_icon_names_draw_an_icon_never_the_word(page):
    """An unknown icon name (an agent saved before the check) shows the default icon."""
    library.save_local("visual_critic", "Visual critic", {"description": "Looks.", "icon": "eye"},
                       "P.")
    old = library.local_dir() / "old_icon"
    old.mkdir(parents=True)
    (old / "agent.yaml").write_text("title: Old icon\ndescription: Old.\nicon: telescope\n",
                                    encoding="utf-8")
    (old / "prompt.md").write_text("P.\n", encoding="utf-8")
    page.reload()
    for name in ("Visual critic", "Old icon"):
        entry = page.locator(".pal.lib").filter(has_text=name)
        expect(entry.locator("svg")).to_have_count(1)
        expect(entry).not_to_contain_text("eye")
        expect(entry).not_to_contain_text("telescope")
    assert page.errors == []


def test_the_window_waits_for_the_library_list(page):
    """Manage while the page still loads the library: the window opens on the loaded list (an
    agent selected, the assistant closed), never on the empty-library view."""
    held = []
    page.route("**/api/agents", lambda route: held.append(route))  # held until let go
    page.reload()
    page.get_by_role("button", name="Manage").click()
    page.wait_for_timeout(300)
    for route in held:
        route.continue_()
    page.unroute("**/api/agents")
    win = page.get_by_role("dialog", name="Agent library")
    expect(win.get_by_role("textbox", name="Library id")).to_have_value(re.compile(r"\w"))
    expect(win.get_by_role("region", name="Library assistant")).to_have_count(0)
    assert page.errors == []
