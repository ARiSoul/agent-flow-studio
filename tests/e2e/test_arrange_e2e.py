"""Arrange in a real browser: top to bottom, left to right, and left to right in rows that break at
the canvas's visible right edge. The choice is kept in the flow (`arrange`), and the step links'
handles follow it (top/bottom, or the nodes' sides)."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
import yaml

from .test_layout_e2e import big_flow

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

pytestmark = pytest.mark.e2e

BOXES = """() => {
  const c = document.querySelector('.react-flow').getBoundingClientRect();
  const out = {canvas: [c.left, c.right]};
  for (const n of document.querySelectorAll('.react-flow__node')) {
    const r = n.getBoundingClientRect();
    out[n.dataset.id] = [Math.round(r.left), Math.round(r.top), Math.round(r.right)];
  }
  return out;
}"""


def _rows(b: dict, ids: list[str]) -> list[int]:
    """The row of each step: a new row when a step's top is well below the one before."""
    rows, row = [], 0
    for k, i in enumerate(ids):
        if k and b[i][1] - b[ids[k - 1]][1] > 60:
            row += 1
        rows.append(row)
    return rows


def _pick(page, label: str) -> None:
    page.get_by_role("button", name="How to arrange").click()
    page.get_by_role("menuitemradio", name=label).click()
    page.wait_for_timeout(400)  # the view moves (200 ms)


def _shot(page, name: str) -> None:
    if os.getenv("AFS_E2E_SHOTS"):
        page.screenshot(path=str(Path(os.environ["AFS_E2E_SHOTS"]) / f"arrange-{name}.png"))


def _saved(page, tmp_path: Path) -> dict:
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("button", name=re.compile(r"Saved|All changes saved"))).to_be_visible()
    return yaml.safe_load((tmp_path / "flows" / "big" / "flow.yaml").read_text("utf-8"))


def test_arrange_in_three_ways_kept_in_the_flow(page, tmp_path: Path):
    n = 12
    (tmp_path / "flows" / "big").mkdir()
    (tmp_path / "flows" / "big" / "flow.yaml").write_text(yaml.safe_dump(big_flow(n)), "utf-8")
    page.reload()
    page.get_by_role("combobox", name="Flow").select_option("big")
    page.locator(".react-flow__node[data-id='a0']").wait_for()
    ids = [f"a{i}" for i in range(n)]
    step_in = page.locator(".react-flow__node[data-id='a5'] .react-flow__handle[data-handleid='c'].target")

    # left to right: one line, each step right of the one before; the links on the sides
    _pick(page, "Left to right")
    b = page.evaluate(BOXES)
    tops = [b[i][1] for i in ids]
    assert len(set(tops)) == 1  # one line, the tops aligned (straight step links)
    assert all(b[ids[k]][0] < b[ids[k + 1]][0] for k in range(n - 1))
    assert "react-flow__handle-left" in step_in.get_attribute("class")
    left, right = b["canvas"]
    assert left <= b["a0"][0] < right  # the start is in view
    expect(page.get_by_role("button", name="Arrange: Left to right")).to_be_visible()
    _shot(page, "horizontal")
    assert _saved(page, tmp_path)["arrange"] == "horizontal"

    # in rows: every step inside the visible width, several rows, read left to right and down
    _pick(page, "In rows (fit the width)")
    b = page.evaluate(BOXES)
    assert all(left <= b[i][0] and b[i][2] <= right for i in ids), b
    row = _rows(b, ids)
    assert row[-1] > 0  # several rows
    order = sorted(ids, key=lambda i: (row[ids.index(i)], b[i][0]))
    assert order == ids  # like lines of text
    assert "react-flow__handle-left" in step_in.get_attribute("class")
    _shot(page, "rows")
    assert _saved(page, tmp_path)["arrange"] == "rows"

    # the button arranges again in the flow's way; the menu marks it
    more = page.get_by_role("button", name="How to arrange")
    more.click()
    expect(more).to_have_attribute("aria-expanded", "true")
    expect(page.get_by_role("menuitemradio", name="In rows (fit the width)")).to_be_checked()
    _shot(page, "menu")
    page.keyboard.press("Escape")
    expect(more).to_have_attribute("aria-expanded", "false")
    expect(more).to_be_focused()  # the focus comes back

    # top to bottom: the default again (nothing kept in the flow), links on top/bottom
    _pick(page, "Top to bottom")
    b = page.evaluate(BOXES)
    assert all(b[ids[k]][1] < b[ids[k + 1]][1] for k in range(n - 1))
    assert "react-flow__handle-top" in step_in.get_attribute("class")
    _shot(page, "vertical")
    assert "arrange" not in _saved(page, tmp_path)
    assert page.errors == []
