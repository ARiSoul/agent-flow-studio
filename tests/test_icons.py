"""Agent icons: the backend's list of built-in icon names is the editor's (icons.tsx), and a
library agent never keeps an icon name the editor cannot draw."""
import re
from pathlib import Path

import pytest

from agent_flow_studio.builder import library
from agent_flow_studio.builder.library_proposal import propose
from agent_flow_studio.builder.spec import AGENT_ICONS

ICONS_TSX = Path(__file__).parents[1] / "editor" / "src" / "icons.tsx"


def test_the_backend_knows_the_editor_icons():
    src = ICONS_TSX.read_text(encoding="utf-8")
    table = src[src.index("const P:"):src.index("};", src.index("const P:"))]
    names = set(re.findall(r"^\s{2}([A-Za-z]\w*):", table, re.MULTILINE))
    hidden = set(re.findall(r'"(\w+)"', re.search(r"NOT_AGENT = new Set\(\[(.*?)\]\)", src).group(1)))
    assert set(AGENT_ICONS) == names - hidden
    assert "eye" in AGENT_ICONS


def test_an_unknown_icon_name_is_refused_with_the_list():
    r = propose("viewer", "Viewer", {}, "", {"description": "D.", "prompt": "P.",
                                            "icon": "telescope"})
    assert not r["ok"] and any("telescope" in p and "robot" in p for p in r["problems"])
    with pytest.raises(library.LibraryError, match="telescope"):
        library.save_local("viewer", "Viewer", {"description": "D.", "icon": "telescope"}, "P.")


@pytest.mark.parametrize("icon", ["eye", "search", "👁", "🔍"])
def test_built_in_names_and_emoji_are_kept(icon):
    r = propose("viewer", "Viewer", {}, "", {"description": "D.", "prompt": "P.", "icon": icon})
    assert r["ok"], r
    assert r["proposal"]["agent"]["icon"] == icon
