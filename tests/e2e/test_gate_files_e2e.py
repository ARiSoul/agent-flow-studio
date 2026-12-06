"""A gate's card shows what to act on first: the questions, the mockups as a gallery (SVG too),
then the text; data outputs are folded. A file's name in a text opens it."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

pytestmark = pytest.mark.e2e

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">'
       '<rect width="200" height="100" fill="#{c}"/><script>window.ran=1</script></svg>')
FLOW = {
    "version": 1, "name": "mockups", "title": "Mockups (tests)", "execution": "graph",
    "inputs": {"brief": {"type": "text", "label": "Brief"}}, "start": "designer",
    "agents": {"designer": {
        "description": "Draws the mockups.", "prompt": "Draw the mockups.",
        "inputs": {"brief": {"from": "input.brief"}},
        "outputs": {
            "status": {"type": "choice", "options": ["ready", "needs_answers"],
                       "description": "Where the work stands"},
            "guide": {"type": "markdown", "description": "The guide in words"},
            "data": {"type": "json", "description": "The guide as data for the next step"},
            "mockups": {"type": "file", "multiple": True, "description": "The sheets to look at"},
            "questions": {"type": "markdown", "description": "What the designer asks you"},
        }}},
    "gates": {"check": {"kind": "human", "label": "Check the mockups"}},
    "edges": [{"from": "designer", "to": "check"}],
}


def test_the_gate_shows_the_mockups_and_opens_them(page, model, studio, tmp_path: Path):
    (tmp_path / "flows" / "mockups").mkdir()
    (tmp_path / "flows" / "mockups" / "flow.yaml").write_text(yaml.safe_dump(FLOW, sort_keys=False),
                                                             encoding="utf-8")
    model.values["designer"] = {
        "status": "needs_answers", "guide": "# Guide\nThe shapes.", "data": {"classes": [1, 2]},
        "mockups": [{"filename": "lineup.svg", "content": SVG.format(c="c33")},
                    {"filename": "sheet.svg", "content": SVG.format(c="3c3")}],
        "questions": "# Questions\n\nSee `lineup.svg` first.\n\n1. Which shape do you want?\n",
    }
    page.goto(studio + "/#flow=mockups")
    page.reload()  # the flow list is read when the page loads
    page.locator(".react-flow__node[data-id='designer']").wait_for()
    page.get_by_role("button", name="Run", exact=True).click()
    page.get_by_role("textbox", name="Brief *").fill("bugs")
    page.get_by_role("button", name="▶ Run").click()
    gate = page.get_by_role("group", name="Human approval: Check the mockups")
    expect(gate).to_be_visible()

    # what you act on first; the data folded, each output with what it is for
    names = gate.locator(".rp-gate-out-head b")
    expect(names).to_have_text(["questions", "mockups", "guide", "status", "data"])
    expect(gate.get_by_text("The sheets to look at")).to_be_visible()
    expect(gate.get_by_text("Other outputs (2)")).to_be_visible()
    expect(gate.get_by_text("Where the work stands")).to_be_hidden()
    # a question is open: answering is the main action, Approve says what it skips
    expect(gate.get_by_role("button", name="Answer 1 question →")).to_be_visible()
    approve = gate.get_by_role("button", name="Approve", exact=True)
    expect(approve).not_to_have_class("primary small")
    expect(approve).to_have_attribute("title", "1 question is still open: approving goes on "
                                               "without your answer")

    # the gallery: SVG thumbnails; a click opens the viewer, the arrows move through the files
    thumb = gate.get_by_role("button", name="sheet.svg", exact=True)
    expect(thumb.locator("img")).to_have_js_property("complete", True)
    assert thumb.locator("img").evaluate("i => i.naturalWidth") == 200
    thumb.click()
    viewer = page.get_by_role("dialog", name="sheet.svg")
    expect(viewer.get_by_text("2 of 2")).to_be_visible()
    page.keyboard.press("ArrowRight")
    viewer = page.get_by_role("dialog", name="lineup.svg")
    expect(viewer).to_be_visible()
    viewer.get_by_role("button", name="Zoom in").click()
    viewer.get_by_role("button", name="100%").click()
    assert viewer.locator("img").evaluate("i => i.clientWidth") == 200
    page.keyboard.press("Escape")
    expect(viewer).to_be_hidden()

    # a file's name in the questions opens that file
    gate.get_by_role("button", name="lineup.svg", exact=True).first.click()
    expect(page.get_by_role("dialog", name="lineup.svg")).to_be_visible()
    page.keyboard.press("Escape")

    # the SVG is an image whose script never runs, also opened on its own
    url = gate.get_by_role("button", name="lineup.svg", exact=True).last.locator("img").get_attribute("src")
    r = page.request.get(studio + url)
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert "sandbox" in r.headers["content-security-policy"]
    assert page.evaluate("window.ran") is None
    assert page.errors == []
