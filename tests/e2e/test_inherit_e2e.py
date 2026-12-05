"""The model and the skills a level inherits, in a real browser: the Studio settings window sets
the default model and turns a skill off; the agent panel says where its model comes from, shows
the skill as off in the studio, and turning it on there asks to turn it on in the studio too."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

pytestmark = pytest.mark.e2e

MODEL = "claude-sonnet-4-5"


@pytest.fixture
def notes_skill(tmp_path: Path) -> None:
    """A personal Claude Code skill (the tests' Claude home is a temporary folder)."""
    d = tmp_path / "claude-home/skills/notes"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: notes\ndescription: Keep short notes of a session\n"
                                "---\n\nWrite notes.\n", encoding="utf-8")


def open_studio(page):
    page.get_by_role("button", name="View", exact=True).click()
    page.get_by_role("button", name="Studio settings…").click()
    win = page.get_by_role("dialog", name="Studio settings")
    expect(win).to_be_visible()
    return win


def open_section(page, name: str) -> None:
    closed = page.locator("details.insp-sec:not([open]) > summary", has_text=name)
    if closed.count():
        closed.first.click()


def test_the_studio_default_reaches_the_agent(notes_skill, page, tmp_path):
    win = open_studio(page)
    win.get_by_role("combobox", name="Model name").fill(MODEL)
    win.get_by_role("button", name="Save model").click()
    skills = win.get_by_role("group", name="Skills of the studio's own workspace")
    box = skills.get_by_role("checkbox", name="~/notes")
    expect(box).to_be_checked()  # every skill found is on by default
    box.click()
    expect(box).not_to_be_checked()
    win.get_by_role("button", name="Close").click()
    expect(win).to_be_hidden()
    saved = yaml.safe_load((tmp_path / "settings.yaml").read_text(encoding="utf-8"))
    assert saved["model"] == MODEL and saved["skills_off"] == ["~/notes"]

    page.locator(".react-flow__node[data-id='planner']").click()
    panel = page.locator(".right-body:not([hidden])")
    expect(panel).to_contain_text(f"{MODEL} (from the studio)")
    open_section(page, "Skills")
    agent = page.get_by_role("group", name="Skills of the agent planner")
    row = agent.get_by_role("checkbox", name="~/notes")
    expect(row).not_to_be_checked()
    expect(agent).to_contain_text("off in the studio")
    row.click()
    ask = page.get_by_role("alertdialog").or_(page.get_by_role("dialog", name=re.compile("Also turn on")))
    expect(ask).to_contain_text("Also turn on ~/notes in the studio?")
    ask.get_by_role("button", name="Turn on in the studio").click()
    expect(row).to_be_checked()
    saved = yaml.safe_load((tmp_path / "settings.yaml").read_text(encoding="utf-8"))
    assert not saved.get("skills_off")
    assert page.errors == []


def test_a_model_field_lists_every_model_with_a_value_set(page):
    """A native <datalist> showed only the models matching the field's text: with "opus" in the
    field, the others were hidden until the field was cleared."""
    win = open_studio(page)
    field = win.get_by_role("combobox", name="Model name")
    field.fill("opus")
    field.press("Escape")  # typing opened a filtered list; Escape closes the list only
    expect(win).to_be_visible()
    win.get_by_role("button", name="Show the list").click()
    models = page.get_by_role("listbox")
    # "inherit" first, on every level: it says what an empty field uses
    expect(models.locator(".combo-value")).to_have_text(["inherit", "fable", "opus", "sonnet", "haiku"])
    expect(models.get_by_role("option", name="opus", exact=True)).to_have_attribute("aria-selected", "true")
    models.get_by_role("option", name="fable", exact=True).click()
    expect(field).to_have_value("fable")
    expect(models).to_be_hidden()
    field.press("ArrowDown")  # the keyboard opens it too, with every model
    expect(models.get_by_role("option")).to_have_count(5)
    field.press("ArrowDown")
    field.press("Enter")
    expect(field).to_have_value("opus")
    win.get_by_role("button", name="Close").click()
    page.get_by_role("dialog", name=re.compile("Discard")).get_by_role("button", name=re.compile("Discard")).click()

    page.locator(".react-flow__node[data-id='planner']").click()
    panel = page.locator(".right-body:not([hidden])")
    open_section(panel, "Model")
    agent = panel.get_by_role("combobox", name="Model")
    agent.fill("haiku")
    agent.press("Escape")
    agent.click()
    expect(page.get_by_role("listbox").get_by_role("option")).to_have_count(5)  # with "inherit"


def test_every_level_names_claude_codes_model(page, tmp_path):
    """No level sets a model: the canvas, the agent's section and the inherit option say the
    exact model Claude Code runs (from its start-up answer, kept in cli_models.json), and an
    alias says the model it stands for."""
    (tmp_path / "cli_models.json").write_text(json.dumps({"checked": "2026-12-05T10:00:00", "models": [
        {"value": "default", "resolved": "claude-opus-5-5", "name": "Default (recommended)"},
        {"value": "sonnet", "resolved": "claude-sonnet-5-5", "name": "Sonnet 5.5"},
        {"value": "claude-opus-4-8", "resolved": "claude-opus-4-8", "name": "Opus 4.8"}]}),
        encoding="utf-8")
    page.reload()
    node = page.locator(".react-flow__node[data-id='planner']")
    expect(node).to_contain_text("model: claude-opus-5-5 · Claude Code")
    node.click()
    head = page.locator("details.insp-sec > summary", has_text="Model")
    expect(head).to_contain_text("claude-opus-5-5 · Claude Code")
    open_section(page, "Model")
    panel = page.locator(".right-body:not([hidden])")
    expect(panel.locator(".model-uses")).to_have_text("Not set: uses claude-opus-5-5 (from Claude Code).")
    panel.get_by_role("button", name="Show the list").first.click()
    lst = page.get_by_role("listbox", name="Model")
    inherit = lst.get_by_role("option", name="inherit, inherits claude-opus-5-5 (from Claude Code)")
    expect(inherit).to_have_attribute("aria-selected", "true")  # the empty field inherits
    expect(lst.get_by_role("option", name=re.compile("^sonnet"))).to_contain_text("claude-sonnet-5-5")
    expect(lst.get_by_role("option", name="claude-opus-4-8, Opus 4.8")).to_be_visible()
    expect(lst.get_by_role("option", name="claude-sonnet-5-5, Sonnet 5.5")).to_be_visible()  # an alias's exact id
    assert page.errors == []
