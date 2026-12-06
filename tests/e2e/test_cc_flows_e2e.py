"""Claude Code flows in a real browser: a workspace root with the reference skill (`review-loop`)
and its agent files. The editor opens the flow from the picker, edits it (the files change on
Save, the free text stays), reloads it when the disk changes, and asks when both changed."""
from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest
import yaml

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

from agent_flow_studio.claude_code import scan as cc_scan

pytestmark = pytest.mark.e2e
FIX = Path(__file__).parents[1] / "fixtures" / "claude_code"


@pytest.fixture
def cc_repo(page, studio: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The open workspace "ccw" has one root with the reference skill and its four agents."""
    monkeypatch.setattr(cc_scan, "_in_public_repo", lambda p: False)
    repo = tmp_path / "cc-repo"
    shutil.copytree(FIX / "agents", repo / ".claude" / "agents")
    shutil.copytree(FIX / "skills" / "review-loop", repo / ".claude" / "skills" / "review-loop")
    h = {"X-Flow-Editor": "1"}
    r = page.request.post(studio + "/api/workspaces", headers=h, data={"name": "ccw", "title": "CC", "where": "local"})
    assert r.ok, r.text()
    ws = tmp_path / "workspaces" / "ccw" / "workspace.yaml"
    spec = yaml.safe_load(ws.read_text(encoding="utf-8"))
    spec["roots"] = {"app": {"path": str(repo)}}
    ws.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    page.context.add_cookies([{"name": "afs_ws", "value": "ccw", "url": studio}])
    page.goto(studio + "/")
    page.locator("header.topbar").wait_for()
    if page.get_by_role("button", name="Flow editor", exact=True).count():
        page.get_by_role("button", name="Flow editor", exact=True).click()
    return repo


def open_flow(page) -> None:
    page.get_by_label("Flow", exact=True).select_option(label="Review loop · Claude Code")
    page.locator(".react-flow__node[data-id='build']").wait_for()


def skill(repo: Path) -> Path:
    return repo / ".claude" / "skills" / "review-loop" / "SKILL.md"


def edit_disk(path: Path, old: str, new: str) -> None:
    text = path.read_bytes().decode("utf-8")
    assert old in text
    path.write_bytes(text.replace(old, new).encode("utf-8"))


def outside_block(text: str) -> tuple[str, str]:
    """The skill's free text: before the ```yaml flow fence and after its end."""
    start = text.index("```yaml flow")
    end = text.index("```", start + 3)
    return text[:start], text[end:]


def max_runs(page):
    page.locator(".react-flow__node[data-id='build']").click()
    return page.get_by_role("spinbutton", name="Max runs")


def test_open_edit_save_and_reload(page, cc_repo: Path):
    md = skill(cc_repo)
    before = md.read_bytes().decode("utf-8")
    agents = {p.name: p.read_bytes() for p in (cc_repo / ".claude" / "agents").iterdir()}
    open_flow(page)
    # the 8 steps of the block, and only the Claude Code parts of the studio
    expect(page.locator(".react-flow__node")).to_have_count(8)
    expect(page.get_by_role("button", name="Run in Claude Code")).to_be_visible()
    expect(page.get_by_role("button", name="Run", exact=True)).to_have_count(0)
    expect(page.get_by_role("button", name="Assistant", exact=True)).to_have_count(0)
    expect(page.locator(".palette .pal.tile")).to_have_count(3)

    # an edit and Save: the block changes, its free text and the agent files stay
    max_runs(page).fill("5")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("button", name="✓ Saved")).to_be_visible()
    after = md.read_bytes().decode("utf-8")
    assert "max_runs: 5" in after and "max_runs: 12" not in after
    assert outside_block(after) == outside_block(before)
    assert {p.name: p.read_bytes() for p in (cc_repo / ".claude" / "agents").iterdir()} == agents

    # a change on the disk (no edits here): the canvas shows it within 3 s
    edit_disk(md, "label: another round", "label: one more round")
    expect(page.get_by_text("one more round")).to_be_visible(timeout=3000)

    # an edit here and a change on the disk: Save asks; "Discard my edits" shows the disk version
    max_runs(page).fill("6")
    edit_disk(md, "label: one more round", "label: a third round")
    page.keyboard.press("Control+s")
    dialog = page.get_by_role("dialog", name="Changed in Claude Code")
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Discard my edits").click()
    expect(dialog).to_have_count(0)
    expect(page.get_by_text("a third round")).to_be_visible()
    expect(max_runs(page)).to_have_value("5")
    expect(page.get_by_role("button", name="✓ Saved")).to_be_visible()
    assert "max_runs: 5" in md.read_bytes().decode("utf-8")
    assert page.errors == []


def test_step_agent_on_and_run_command(page, cc_repo: Path):
    open_flow(page)
    # an agent step: its agent file in the picker, the Claude Code tools
    page.locator(".react-flow__node[data-id='critic']").click()
    expect(page.get_by_role("combobox", name="Agent", exact=True)).to_have_value("critic")
    page.get_by_text("Tools", exact=True).first.click()
    tools = page.get_by_role("group", name="Tools")
    expect(tools.get_by_role("checkbox", name="WebSearch")).to_be_visible()
    # a link out of a human gate: its answer
    page.locator(".react-flow__edge", has_text="another round").dispatch_event("click")  # under a node card
    expect(page.get_by_role("combobox", name="On", exact=True)).to_have_value("reply")
    # the run command
    page.get_by_role("button", name="Run in Claude Code").click()
    win = page.get_by_role("dialog", name="Run in Claude Code")
    win.get_by_role("textbox", name="topic").fill("the garden")
    expect(win.get_by_label("Command")).to_have_text('/review-loop topic="the garden" target=9.5')
    win.get_by_role("button", name="Close").click()
    # the Board: a card tagged Claude Code whose ▶ copies the command
    page.get_by_role("button", name="Board", exact=True).click()
    card = page.locator(".react-flow__node[data-id='review-loop']")
    expect(card.get_by_text("Claude Code", exact=True)).to_be_visible()
    expect(card.get_by_role("button", name="Copy the command that runs Review loop in Claude Code")).to_be_visible()
    time.sleep(0.1)
    assert page.errors == []


def test_move_a_flow(page, cc_repo: Path, tmp_path: Path):
    """Flow ▾ → Move to Claude Code…: the plan, Move, the new flow opens, the studio flow is hidden."""
    shutil.copytree(FIX.parent / "flows" / "parallel", tmp_path / "workspaces" / "ccw" / "flows" / "parallel")
    taken = cc_repo / ".claude" / "agents" / "parallel-planner.md"
    taken.write_text("mine", encoding="utf-8")
    page.reload()
    page.locator("header.topbar").wait_for()
    flow_select = page.get_by_label("Flow", exact=True)
    flow_select.select_option(label="Parallel research (tests)")
    page.locator(".react-flow__node[data-id='planner']").wait_for()
    page.get_by_role("button", name="Flow actions").click()
    page.get_by_role("menuitem", name="Move to Claude Code…").click()
    win = page.get_by_role("dialog", name="Move parallel to Claude Code")
    # the fixed text on permissions, the skill and the files to write (paths from the root)
    expect(win.get_by_text("Approvals and autonomy do not travel")).to_be_visible()
    expect(win.get_by_text("/parallel", exact=True)).to_be_visible()
    expect(win.get_by_text(".claude/agents/parallel-planner.md", exact=True)).to_be_visible()
    expect(win.get_by_text(".claude/agents/parallel-researcher-a.md", exact=True)).to_be_visible()
    expect(win.get_by_label("Root")).to_have_count(0)  # one root: no choice
    move = win.get_by_role("button", name="Move", exact=True)
    # a target file exists: Move is off and the window says why
    expect(win.get_by_text("already exists").first).to_be_visible()
    expect(move).to_be_disabled()
    expect(win.get_by_text("Some of these files exist already")).to_be_visible()
    taken.unlink()
    win.get_by_role("button", name="Cancel").click()
    page.get_by_role("button", name="Flow actions").click()
    page.get_by_role("menuitem", name="Move to Claude Code…").click()
    expect(win.get_by_text("already exists")).to_have_count(0)
    expect(move).to_be_enabled()
    move.click()
    # the window closes, the Claude Code flow is open and the studio flow is gone from the picker
    expect(win).to_have_count(0)
    page.locator(".react-flow__node[data-id='planner']").wait_for()
    expect(page.get_by_role("button", name="Run in Claude Code")).to_be_visible()
    # the picker lists the name once, as the Claude Code flow (the new flow has the studio flow's name)
    expect(flow_select.locator("option", has_text="Parallel research (tests)")).to_have_count(1)
    expect(flow_select.locator("option", has_text="Parallel research (tests) · Claude Code")).to_have_count(1)
    assert "moved_to" in (tmp_path / "workspaces" / "ccw" / "flows" / "parallel" / "flow.yaml").read_text(encoding="utf-8")
    assert (cc_repo / ".claude" / "agents" / "parallel-planner.md").is_file()
    assert (cc_repo / ".claude" / "skills" / "parallel" / "SKILL.md").is_file()
    assert page.errors == []
