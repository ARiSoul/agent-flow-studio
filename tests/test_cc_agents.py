import difflib
from pathlib import Path

import pytest

from agent_flow_studio.claude_code import agents as ag
from agent_flow_studio.claude_code.agents import CCAgent, list_agents, read_agent, write_agent

FIX = Path(__file__).parent / "fixtures" / "claude_code" / "agents"


def test_reads_the_reference_agent():
    a = read_agent(FIX / "critic.md")
    assert a.name == "critic"
    assert a.tools == ["Read", "Glob", "Grep", "Bash", "Write"]
    assert a.model == "opus"
    assert a.body.startswith("Goal: judge")
    assert a.user is False


def test_tools_as_yaml_list_and_missing_tools(tmp_path):
    p = tmp_path / "a.md"
    p.write_text("---\nname: a\ntools:\n  - Read\n  - Grep\n---\nhi\n", encoding="utf-8")
    assert read_agent(p).tools == ["Read", "Grep"]
    q = tmp_path / "b.md"
    q.write_text("---\nname: b\n---\nhi\n", encoding="utf-8")
    b = read_agent(q)
    assert b.tools == [] and b.model is None and b.description == ""


def test_write_keeps_unknown_keys_and_body_bytes(tmp_path):
    p = tmp_path / "x.md"
    raw = (
        b"---\r\nname: x\r\ndescription: d\r\ncolor: red\r\ntools: Read, Grep\r\n"
        b"model: opus\r\n---\r\nGoal: do\r\n\r\nmore\r\n"
    )
    p.write_bytes(raw)
    a = read_agent(p)
    a.model = "sonnet"
    write_agent(a)
    new = p.read_bytes()
    diff = [d for d in difflib.diff_bytes(difflib.unified_diff, raw.splitlines(True),
                                          new.splitlines(True), n=0)
            if d[:1] in (b"+", b"-") and d[:3] not in (b"+++", b"---")]
    assert len(diff) == 2 and b"model: sonnet" in new and b"color: red" in new


def test_write_omits_model_when_none_and_refuses_user(tmp_path):
    p = tmp_path / "y.md"
    a = CCAgent("y", "d", ["Read"], None, "body\n", p, False)
    write_agent(a)
    text = p.read_text(encoding="utf-8")
    assert "model" not in text and "tools: Read" in text and text.endswith("body\n")
    with pytest.raises(ValueError):
        write_agent(CCAgent("y", "d", [], None, "", p, True))


def test_project_agent_shadows_user_agent(tmp_path):
    root = tmp_path / "root"
    pdir = root / ".claude" / "agents"
    pdir.mkdir(parents=True)
    udir = ag.user_agents_dir()
    udir.mkdir(parents=True, exist_ok=True)
    (pdir / "same.md").write_text("---\nname: same\n---\nP\n", encoding="utf-8")
    (udir / "same.md").write_text("---\nname: same\n---\nU\n", encoding="utf-8")
    (udir / "mine.md").write_text("---\nname: mine\n---\nM\n", encoding="utf-8")
    found = list_agents([root])
    assert found["same"].user is False and found["same"].shadows_user is True
    assert found["same"].body.startswith("P")
    assert found["mine"].user is True
    with pytest.raises(ValueError):
        write_agent(found["mine"])


def test_a_root_that_is_the_home_folder_keeps_user_agents_read_only():
    udir = ag.user_agents_dir()
    udir.mkdir(parents=True, exist_ok=True)
    (udir / "mine.md").write_text("---\nname: mine\n---\nM\n", encoding="utf-8")
    home = udir.parent.parent  # its .claude/agents is the user agents folder
    found = list_agents([home / "x" / ".."])  # also when the path is written another way
    assert found["mine"].user is True and found["mine"].shadows_user is False


@pytest.mark.parametrize("front", [
    'name: a\ndescription: "double: quoted"\ntools: Read, Grep\nmodel: opus\n',
    "name: a\ndescription: |\n  line one\n  line two\ntools: Read,Grep\n",
    "name: a\ndescription: d\ntools:\n- Read\n- Grep\n",
    "tools: Read\n",
])
def test_unchanged_agent_is_byte_identical(tmp_path, front):
    p = tmp_path / "a.md"
    raw = ("---\n" + front + "---\nbody\n").encode()
    p.write_bytes(raw)
    write_agent(read_agent(p))
    assert p.read_bytes() == raw


def test_malformed_agent_does_not_break_the_list(tmp_path):
    root = tmp_path / "root"
    d = root / ".claude" / "agents"
    d.mkdir(parents=True)
    (d / "bad.md").write_text("---\nname: [oops\n---\nx\n", encoding="utf-8")
    (d / "good.md").write_text("---\nname: good\n---\nx\n", encoding="utf-8")
    assert "good" in list_agents([root])
