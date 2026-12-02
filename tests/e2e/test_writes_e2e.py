"""Writes with autonomy in a real browser: the agent's Write goes through the studio's real guard
hook (see FakeModel.writes); the person approves or rejects it on the write card, and a change of
autonomy saved in the editor reaches the waiting write."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

pytestmark = pytest.mark.e2e


def open_section(page, name: str) -> None:
    """Opens a folded part of the properties panel (it may be open already)."""
    closed = page.locator("details.insp-sec:not([open]) > summary", has_text=name)
    if closed.count():
        closed.first.click()

CONTENT = "def hello():\n    return 'hi'\n"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return tmp_path / "repo"  # the workspace of the `dev` flow (made by the studio fixture)


def start_dev_run(page, model) -> None:
    model.writes["coder"] = ("hello.py", CONTENT)
    page.get_by_role("combobox", name="Flow").select_option("dev")
    expect(page.get_by_role("combobox", name="Flow")).to_have_value("dev")
    page.get_by_role("button", name="Run", exact=True).click()
    page.get_by_role("textbox", name="Task *").fill("add a hello function")
    page.get_by_role("button", name="▶ Run").click()


def write_card(page):
    return page.get_by_role("group", name="Write requested by coder · dev")


def test_a_write_waits_for_the_person_and_is_written_when_approved(page, model, repo):
    start_dev_run(page, model)
    card = write_card(page)
    expect(card).to_be_visible()
    expect(card).to_contain_text("hello.py")  # what and where, before anything is written
    expect(card).to_contain_text("def hello():")
    assert not (repo / "hello.py").exists()
    card.get_by_role("button", name="Approve write").click()
    expect(card).to_be_hidden()
    expect(page.get_by_role("list", name="Steps").get_by_role("button", name="coder")
           ).to_contain_text("done")
    assert (repo / "hello.py").read_text(encoding="utf-8") == CONTENT
    steps = page.get_by_role("list", name="Steps")
    steps.get_by_role("button", name="coder").click()
    time_row = page.locator(".rp-step-time")  # where the step's time went
    expect(time_row).to_contain_text("Time:")
    expect(time_row).to_contain_text("waiting for you")
    expect(time_row).to_contain_text("(1 approval)")
    # the results have their own view: a button at the end of the steps and of the log opens it
    page.get_by_role("radio", name="Log").click()
    overlap = page.evaluate("""() => [...document.querySelectorAll('.rp-view:not([hidden]) .rp-lines > .ev')]
      .some((li) => { const t = li.querySelector('.rp-t'), x = li.querySelector('.rp-txt');
        return t && x && t.scrollWidth > t.clientWidth + 1; })""")
    assert not overlap, "a time is wider than its column (it covers the text)"
    page.get_by_role("button", name=re.compile(r"See the results")).click()
    expect(page.get_by_role("radio", name=re.compile("Results"))).to_have_attribute("aria-checked", "true")
    expect(page.get_by_role("region", name="Results")).to_contain_text("final result")
    assert page.errors == []


def test_a_rejected_write_is_never_written(page, model, repo):
    start_dev_run(page, model)
    card = write_card(page)
    expect(card).to_be_visible()
    card.get_by_role("textbox", name="Comment (optional; if you reject, explain why)"
                     ).fill("not in this file")
    card.get_by_role("button", name="Reject").click()
    page.get_by_role("dialog").get_by_role("button", name="Reject").click()  # it asks first
    expect(card).to_be_hidden()
    expect(page.get_by_role("list", name="Steps").get_by_role("button", name="coder")
           ).to_contain_text("done")
    assert not (repo / "hello.py").exists()
    denied = model.decisions[-1]["hookSpecificOutput"]
    assert denied["permissionDecision"] == "deny" and "not in this file" in str(denied)
    assert page.errors == []


def test_autonomy_saved_while_a_write_waits_lets_it_through(page, model, repo):
    start_dev_run(page, model)
    expect(write_card(page)).to_be_visible()
    page.get_by_role("button", name="Properties", exact=True).click()
    open_section(page, "Advanced")
    page.get_by_role("combobox", name="Autonomy").select_option("auto")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".tb-toast")).to_contain_text("Saved to flows/dev/flow.yaml")  # the visible toast
    page.get_by_role("button", name="Run", exact=True).click()
    expect(write_card(page)).to_have_count(0)  # approved by the new autonomy, no click
    expect(page.get_by_role("list", name="Steps").get_by_role("button", name="coder")
           ).to_contain_text("done")
    assert (repo / "hello.py").read_text(encoding="utf-8") == CONTENT
    assert page.errors == []


def test_the_write_card_appears_where_you_read_the_log(page, model, repo):
    """Following the run at the bottom of the log, the write to approve shows up there, after
    the log (not at the top, out of sight)."""
    page.set_viewport_size({"width": 1280, "height": 560})
    model.slow["coder"] = 2.5  # time to scroll down before it asks
    model.chatter["coder"] = 30  # a log long enough to scroll
    start_dev_run(page, model)
    page.get_by_role("radio", name="Log").click()
    body = page.locator(".rp-view:not([hidden]) .rp-body")
    expect(body).to_be_visible()
    page.wait_for_function("() => { const b = document.querySelector('.rp-view:not([hidden]) .rp-body');"
                           " return b && b.scrollHeight > b.clientHeight + 200; }", timeout=3000)
    card = write_card(page)
    expect(card).to_have_count(0)  # the log scrolls by itself, before the write is asked
    body.evaluate("b => b.scrollTo({ top: b.scrollHeight })")
    expect(card).to_be_visible(timeout=10000)
    after_log = page.evaluate("""() => {
      const sw = document.querySelector('.rp-view:not([hidden]) .rp-switch');
      const card = [...document.querySelectorAll('[role=group]')].find((g) => (g.getAttribute('aria-label') || '').startsWith('Write requested by coder'));
      return !!(sw && card && (sw.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING));
    }""")
    assert after_log, "the card should follow the log when you were reading down there"
    card.get_by_role("button", name="Approve write").click()
    expect(card).to_be_hidden()
    assert page.errors == []


WHOLE = """() => { const b = document.querySelector('.rp-view:not([hidden]) .rp-body');
  const c = [...document.querySelectorAll('[role=group]')].find((g) => (g.getAttribute('aria-label') || '').startsWith('Write requested'));
  const br = b.getBoundingClientRect(), cr = c.getBoundingClientRect();
  return cr.top >= br.top - 1 && cr.bottom <= br.bottom + 1; }"""


@pytest.mark.parametrize("view", ["Log", "Steps"])
def test_the_write_card_shows_whole_while_the_log_grows(page, model, repo, view):
    """Following a long log, or on the steps, the write to approve is in view from its title
    (it was cut off by the log jumping to its end)."""
    page.set_viewport_size({"width": 1280, "height": 800})
    model.chatter["coder"] = 30
    model.slow["coder"] = 1.5
    start_dev_run(page, model)
    page.get_by_role("radio", name=view).click()
    expect(write_card(page)).to_be_visible()
    page.wait_for_function(WHOLE, timeout=3000)
    page.wait_for_timeout(600)  # it stays whole: nothing scrolls it away
    assert page.evaluate(WHOLE)
    assert page.errors == []


def test_a_long_step_shows_its_last_lines_and_the_approval(page, model, repo):
    """A step with many lines stays a summary: its last lines and the approval; "Show all"
    unfolds them here, "Open in Log" shows the log filtered to the step."""
    model.chatter["coder"] = 30
    start_dev_run(page, model)
    write_card(page).get_by_role("button", name="Approve write").click()
    steps = page.get_by_role("list", name="Steps")
    expect(steps.get_by_role("button", name="coder")).to_contain_text("done")
    steps.get_by_role("button", name="coder").click()
    lines = page.get_by_role("list", name="What it did")
    expect(lines).to_contain_text("asks for approval")  # outside the last lines, still shown
    expect(lines).not_to_contain_text("looks at part 1\n")
    assert lines.get_by_role("listitem").count() < 15
    page.get_by_role("button", name=re.compile(r"Show all \d+ lines")).click()
    expect(lines).to_contain_text("looks at part 1")
    assert lines.get_by_role("listitem").count() > 30
    assert page.errors == []


def test_open_in_log_filters_the_log_to_the_step(page, model, repo):
    model.chatter["coder"] = 30
    start_dev_run(page, model)
    write_card(page).get_by_role("button", name="Approve write").click()
    steps = page.get_by_role("list", name="Steps")
    expect(steps.get_by_role("button", name="coder")).to_contain_text("done")
    steps.get_by_role("button", name="coder").click()
    page.get_by_role("button", name="Open in Log").click()
    expect(page.get_by_role("radio", name="Log")).to_have_attribute("aria-checked", "true")
    chips = page.get_by_role("group", name="Filters on")
    expect(chips).to_contain_text("Step: coder")  # the filter that is on, in sight
    expect(page.get_by_role("button", name="Filters (1) ▾")).to_be_visible()
    assert page.errors == []


def test_the_log_filters_sit_in_one_row_and_show_as_chips(page, model, repo):
    """Search · Filters ▾ · ⋯ in one row; the filters in a panel; each filter that is on is a chip
    with its own ×."""
    model.chatter["coder"] = 5
    start_dev_run(page, model)
    write_card(page).get_by_role("button", name="Approve write").click()
    expect(page.get_by_role("list", name="Steps").get_by_role("button", name="coder")).to_contain_text("done")
    page.get_by_role("radio", name="Log").click()
    tops = page.evaluate("""() => [...document.querySelectorAll('.rp-view:not([hidden]) .rp-log-tools > *')]
      .map((el) => Math.round(el.getBoundingClientRect().top))""")
    assert len(tops) == 3 and max(tops) - min(tops) < 8, tops  # one row
    log = page.get_by_role("log", name="Log")
    expect(log).to_contain_text("looks at part 3")
    page.get_by_role("button", name="Filters ▾").click()
    panel = page.get_by_role("group", name="Filters", exact=True)
    panel.get_by_role("combobox", name="Show").select_option("tools")
    expect(page.get_by_role("group", name="Filters on")).to_contain_text("Show: Tools")
    expect(log).not_to_contain_text("looks at part 3")
    panel.get_by_role("checkbox", name="Agent messages").uncheck()
    expect(page.get_by_role("button", name="Filters (2) ▾")).to_be_visible()
    panel.get_by_role("combobox", name="Step").focus()  # Escape works from a list too
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)  # Escape closes the panel; the chips stay
    page.get_by_role("button", name="Remove the filter Show: Tools").click()
    expect(page.get_by_role("group", name="Filters on")).to_contain_text("Agent messages hidden")
    page.get_by_role("button", name="Filters (1) ▾").click()
    panel.get_by_role("combobox", name="Show").select_option("errors")  # nothing matches
    expect(log).to_contain_text("No lines match these filters.")
    log.get_by_role("button", name="Clear filters").click()  # one click: the whole log again
    expect(page.get_by_role("group", name="Filters on")).to_have_count(0)
    expect(log).to_contain_text("looks at part 3")
    assert page.errors == []
