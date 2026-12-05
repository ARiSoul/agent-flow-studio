"""The settings panels in sections, in a real browser: every section starts closed, the search on
top shows only the sections and fields with its words and opens them for the time of the search,
and "Open all" is remembered."""
from __future__ import annotations

import pytest

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

pytestmark = pytest.mark.e2e


def flow_panel(page):
    page.get_by_role("button", name="Properties", exact=True).click()
    panel = page.locator("aside.right .right-body:not([hidden])")
    expect(panel.locator("details.insp-sec").first).to_be_visible()
    return panel


def test_the_search_shows_only_what_has_its_words(page):
    panel = flow_panel(page)
    sections = panel.locator("details.insp-sec")
    expect(sections.first).not_to_have_attribute("open", "")
    assert panel.locator("details.insp-sec[open]").count() == 0  # all closed the first time
    total = sections.count()

    search = panel.get_by_role("searchbox", name="Search the settings of this panel")
    search.fill("autonomy")
    expect(panel.get_by_role("status")).to_contain_text("Found in 1 section")
    writing = panel.locator("details.insp-sec", has_text="Writes")
    expect(writing).to_have_attribute("open", "")
    expect(panel.get_by_role("combobox", name="Autonomy")).to_be_visible()
    expect(panel.locator("details.insp-sec:visible")).to_have_count(1)

    search.fill("zzz nothing")
    expect(panel.get_by_role("status")).to_contain_text("Nothing found for “zzz nothing”.")
    expect(panel.locator("details.insp-sec:visible")).to_have_count(0)

    search.press("Escape")  # back as it was: every section, all closed (the search never saved one)
    expect(search).to_have_value("")
    expect(panel.locator("details.insp-sec:visible")).to_have_count(total)
    expect(writing).not_to_have_attribute("open", "")
    assert page.errors == []


def test_open_all_is_remembered(page):
    panel = flow_panel(page)
    panel.get_by_role("button", name="Open all").click()
    expect(panel.locator("details.insp-sec:not([open])")).to_have_count(0)
    expect(panel.get_by_role("button", name="Close all")).to_be_visible()
    page.reload()
    panel = flow_panel(page)
    expect(panel.locator("details.insp-sec:not([open])")).to_have_count(0)
    panel.get_by_role("button", name="Close all").click()
    expect(panel.locator("details.insp-sec[open]")).to_have_count(0)
    assert page.errors == []


def test_a_closed_section_says_it_has_a_problem(page):
    page.locator(".react-flow__node[data-id='planner']").click()
    panel = page.locator("aside.right .right-body:not([hidden])")
    model = panel.locator("details.insp-sec", has=page.locator("summary", has_text="Model"))
    model.locator("summary").click()
    panel.get_by_role("spinbutton", name="Max model turns").fill("1")  # below 3: an error under the field
    model.locator("summary").click()  # closed again
    expect(model).not_to_have_attribute("open", "")
    expect(model.locator("summary")).to_contain_text("has a problem")  # read by a screen reader
    expect(model).to_have_class("insp-sec has-problem")
    assert page.errors == []
