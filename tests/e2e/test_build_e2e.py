"""A newcomer builds a first flow in a real browser: New → Blank, the Get started guide, a step
added with a click (placed under the selected one and linked), Save and run, a finished run."""
from __future__ import annotations

import re

import pytest

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

pytestmark = pytest.mark.e2e


def new_blank(page, name: str = "first-flow") -> None:
    page.get_by_role("button", name="New", exact=True).click()
    win = page.get_by_role("dialog", name="New flow")
    win.get_by_role("radio", name=re.compile("^Blank")).click()
    win.get_by_role("textbox", name=re.compile("^Name")).fill(name)
    win.get_by_role("button", name="Create").click()
    expect(page.get_by_role("combobox", name="Flow")).to_have_value(name)


def test_a_newcomer_reaches_a_first_finished_run(page, model):
    new_blank(page)
    guide = page.get_by_role("complementary", name="Get started")
    expect(guide).to_be_visible()
    expect(guide.get_by_role("button", name="Give it an output — done")).to_be_visible()  # the blank step has one
    # the first step: the guide opens its prompt
    guide.get_by_role("button", name="Say what the first step does").click()
    prompt = page.locator("aside.right [data-guide='prompt'] textarea")
    expect(prompt).to_be_focused()
    prompt.fill("Write one sentence about agents. Save it as the output `result`.")
    expect(guide.get_by_role("button", name="Say what the first step does — done")).to_be_visible()
    # a step added with a click lands under the selected one, linked: no problem appears
    page.locator(".react-flow__node[data-id='step_1']").click()
    page.locator("aside").get_by_role("button", name=re.compile("^Agent")).first.click()
    expect(page.locator(".react-flow__node[data-id='agent_1']")).to_be_visible()
    expect(page.locator(".tb-status")).to_have_attribute("data-status", re.compile("^(ok|warn)$"))
    boxes = page.evaluate("""() => ['step_1', 'agent_1'].map(id =>
      document.querySelector(`.react-flow__node[data-id="${id}"]`).getBoundingClientRect().toJSON())""")
    assert boxes[1]["top"] >= boxes[0]["bottom"]  # under it, not on top of it
    expect(page.locator(".react-flow__edge")).to_have_count(1)
    # Save and run, in one click
    page.locator("aside.right .right-tabs button", has_text="Run").first.click()
    go = page.get_by_role("button", name="▶ Save and run")
    expect(go).to_be_enabled()
    go.click()
    expect(page.locator(".tb-run")).not_to_have_class(re.compile(r"\brunning\b"), timeout=15000)
    expect(page.get_by_role("button", name="✓ Saved")).to_be_visible()
    expect(guide).to_be_hidden()  # a finished run: the guide goes away
    assert page.errors == []


def test_a_problem_shows_on_its_card_and_blocks_the_run(page):
    new_blank(page, "broken-flow")
    # a step nobody runs (dragged in, not clicked: no automatic link)
    page.locator("aside").get_by_role("button", name=re.compile("^Agent")).first.drag_to(
        page.locator(".react-flow__pane"), target_position={"x": 80, "y": 380})
    badge = page.locator(".react-flow__node[data-id='agent_1'] .node-issue")
    expect(badge).to_be_visible()
    expect(badge).to_have_attribute("aria-label", re.compile("nothing runs it"))
    page.locator("aside.right .right-tabs button", has_text="Run").first.click()
    expect(page.get_by_role("button", name="Fix 1 problem first")).to_be_visible()
    expect(page.locator(".rp-go")).to_be_disabled()
    assert page.errors == []


def test_hiding_the_guide_keeps_it_hidden_and_the_flow_menu_shows_it(page):
    new_blank(page, "quiet-flow")
    guide = page.get_by_role("complementary", name="Get started")
    guide.get_by_role("button", name="Hide").click()
    expect(guide).to_be_hidden()
    page.get_by_role("button", name="Flow actions").click()
    page.get_by_role("menuitem", name="Show the Get started guide").click()
    expect(guide).to_be_visible()
    assert page.errors == []


def test_the_start_cards_move_with_the_arrow_keys(page):
    page.get_by_role("button", name="New", exact=True).click()
    win = page.get_by_role("dialog", name="New flow")
    blank = win.get_by_role("radio", name=re.compile("^Blank"))
    blank.click()
    page.keyboard.press("ArrowRight")
    expect(blank).not_to_be_checked()
    expect(page.locator(".start-card.on")).to_be_focused()
    page.keyboard.press("Home")
    expect(win.get_by_role("radio", name=re.compile("^Describe it"))).to_be_checked()
    assert page.evaluate("[...document.querySelectorAll('.start-card')].filter(c => c.tabIndex === 0).length") == 1
    assert page.errors == []


def test_the_guide_follows_every_step_and_passes_data_on(page):
    new_blank(page, "two-steps")
    page.locator(".react-flow__node[data-id='step_1']").click()
    page.locator("aside").get_by_role("button", name=re.compile("^Agent")).first.click()
    guide = page.get_by_role("complementary", name="Get started")
    expect(guide.get_by_role("button", name=re.compile(r"^Say what each step does \(.*agent_1"))).to_be_visible()
    expect(guide.get_by_role("button", name=re.compile(r"^Give each step an output \(agent_1\)"))).to_be_visible()
    guide.get_by_role("button", name="Pass data to agent_1: an input from step_1.result").click()
    expect(page.locator(".react-flow__node[data-id='agent_1']")).to_contain_text("result")
    expect(guide.get_by_role("button", name=re.compile("^Pass data"))).to_have_count(0)
    assert page.errors == []


def test_a_click_after_a_step_goes_in_between(page):
    new_blank(page, "in-between")
    page.locator(".react-flow__node[data-id='step_1']").click()
    page.locator("aside").get_by_role("button", name=re.compile("^Agent")).first.click()   # step_1 → agent_1
    page.locator(".react-flow__node[data-id='step_1']").click()
    page.locator("aside").get_by_role("button", name=re.compile("^Agent")).first.click()   # step_1 → agent_2 → agent_1
    expect(page.locator(".react-flow__edge")).to_have_count(2)
    expect(page.locator(".tb-status")).to_have_attribute("data-status", re.compile("^(ok|warn)$"))
    assert page.errors == []


def test_the_run_inputs_card_has_no_node_menu(page):
    # the parallel test flow has typed inputs: their card sits above the start
    card = page.locator(".react-flow__node[data-id='@inputs']")
    expect(card).to_be_visible()
    card.click(button="right")
    expect(page.get_by_role("menu")).to_have_count(0)
    assert page.errors == []


def test_save_and_run_never_starts_a_flow_saved_with_problems(page, model):
    new_blank(page, "save-problems")
    # an edit the validation has not seen yet: a step dragged in, linked to nothing
    page.locator("aside").get_by_role("button", name=re.compile("^Agent")).first.drag_to(
        page.locator(".react-flow__pane"), target_position={"x": 60, "y": 420})
    page.locator("aside.right .right-tabs button", has_text="Run").first.click()
    go = page.locator(".rp-go")
    if go.is_enabled():  # the check may not have run yet: Save asks, "Save anyway" must not run it
        go.click()
        page.get_by_role("dialog").get_by_role("button", name="Save anyway").click()
    expect(page.get_by_role("button", name="Fix 1 problem first")).to_be_visible()
    assert not model.calls  # no session started
    assert page.errors == []


def test_a_stop_clicked_after_a_step_never_cuts_the_flow(page):
    new_blank(page, "stop-after")
    page.locator(".react-flow__node[data-id='step_1']").click()
    page.locator("aside").get_by_role("button", name=re.compile("^Agent")).first.click()  # step_1 → agent_1
    page.locator(".react-flow__node[data-id='step_1']").click()
    page.locator("aside").get_by_role("button", name=re.compile("^Stop")).first.click()   # a parallel end
    expect(page.locator(".react-flow__node[data-id='stop_1']")).to_be_visible()
    expect(page.locator(".react-flow__edge")).to_have_count(2)  # step_1 → agent_1 stays; step_1 → stop_1 is added
    page.keyboard.press("Control+s")
    expect(page.get_by_role("button", name="✓ Saved")).to_be_visible()
    edges = page.request.get(page.url.split("#")[0] + "api/flows/stop-after").json()["spec"]["edges"]
    assert {(e["from"], e["to"]) for e in edges} == {("step_1", "agent_1"), ("step_1", "stop_1")}
    assert page.errors == []


def test_a_placeholder_prompt_is_a_warning(page):
    new_blank(page, "placeholder")
    expect(page.locator(".tb-status")).to_have_attribute("data-status", "warn")  # not "valid"
    badge = page.locator(".react-flow__node[data-id='step_1'] .node-issue")
    expect(badge).to_have_attribute("aria-label", re.compile("placeholder prompt"))
    page.locator(".react-flow__node[data-id='step_1']").click()
    page.locator("details.insp-sec > summary", has_text="What it does").click()
    page.locator("aside.right [data-guide='prompt'] textarea").fill("Count the words of the input.")
    expect(page.locator(".tb-status")).to_have_attribute("data-status", "ok")
    assert page.errors == []
