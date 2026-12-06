"""Finding and loading Claude Code flows across the workspace roots and extensions."""
import shutil
from pathlib import Path

import pytest

from agent_flow_studio import workspaces
from agent_flow_studio.claude_code import scan as S

FIX = Path(__file__).parent / "fixtures" / "claude_code"


def _skill(root: Path, name: str, src: str = "review-loop") -> Path:
    d = root / ".claude" / "skills" / name
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIX / "skills" / src / "SKILL.md", d / "SKILL.md")
    return d


def _agents(root: Path) -> None:
    shutil.copytree(FIX / "agents", root / ".claude" / "agents", dirs_exist_ok=True)


@pytest.fixture
def two(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    spec = workspaces.WorkspaceSpec(
        name="w", roots={"a": workspaces.Root(path=str(a)), "b": workspaces.Root(path=str(b))})
    ws = workspaces.Workspace("w", tmp_path / "wsf", spec)
    monkeypatch.setattr(S, "_in_public_repo", lambda p: False)
    with workspaces.using(ws):
        yield a, b, tmp_path


def test_scan_finds_flows_in_roots_and_extensions(two, tmp_path, monkeypatch):
    a, b, _ = two
    _skill(a, "review-loop")
    _skill(b, "other")
    plain = a / ".claude" / "skills" / "plain"
    plain.mkdir()
    (plain / "SKILL.md").write_text("---\nname: plain\n---\nNo block.\n", encoding="utf-8")
    ext = tmp_path / "ext"
    _skill(ext, "from-ext")
    monkeypatch.setattr(S, "LOADED", type("L", (), {"names": ["x"]})())
    monkeypatch.setattr(S, "extension_root", lambda n: ext)
    got = {(r.name, r.root) for r in S.scan()}
    assert got == {("review-loop", "a"), ("other", "b"), ("from-ext", "ext:x")}
    assert all(r.valid and not r.public for r in S.scan())


def test_broken_block_keeps_last_good_view(two):
    a, _, _ = two
    _agents(a)
    d = _skill(a, "review-loop")
    good = S.load("review-loop")
    assert not good.read_only and good.skill.flow.steps
    md = d / "SKILL.md"
    text = md.read_text(encoding="utf-8")
    md.write_text(text.replace("steps:", "steps: [", 1), encoding="utf-8")
    bad = S.load("review-loop")
    assert bad.read_only is True
    assert list(bad.skill.flow.steps) == list(good.skill.flow.steps)
    assert set(bad.agents) == set(good.agents)
    assert [p["code"] for p in bad.problems] == ["cc.block_yaml"]


def test_same_name_twice_is_a_problem(two):
    a, b, _ = two
    _skill(a, "dup")
    _skill(b, "dup")
    assert all(r.error and not r.valid for r in S.scan())
    assert "cc.name_taken" in [p["code"] for p in S.load("dup").problems]


def test_studio_flow_clash_unless_moved(two, tmp_path, monkeypatch):
    a, _, _ = two
    _skill(a, "review-loop")
    flows = tmp_path / "flows"
    (flows / "review-loop").mkdir(parents=True)
    (flows / "review-loop" / "flow.yaml").write_text("name: review-loop\n", encoding="utf-8")
    from agent_flow_studio.builder import compile as C
    monkeypatch.setattr(C, "flow_locations", lambda base=None: [("local", flows)])
    assert S.scan()[0].error
    (flows / "review-loop" / "flow.yaml").write_text("moved_to: x\n", encoding="utf-8")
    assert S.scan()[0].error is None


def test_stamp_changes_when_an_agent_file_changes(two):
    a, _, _ = two
    _agents(a)
    _skill(a, "review-loop")
    s1 = S.load("review-loop").stamp
    assert S.load("review-loop").stamp == s1
    p = a / ".claude" / "agents" / "critic.md"
    p.write_text(p.read_text(encoding="utf-8") + "\nmore\n", encoding="utf-8")
    assert S.load("review-loop").stamp != s1


def test_root_paths():
    ws = workspaces.Workspace("w", Path("."), workspaces.WorkspaceSpec(
        name="w", roots={"a": workspaces.Root(path=".")}))
    assert ws.root_paths()["a"].is_absolute()
    assert workspaces.STUDIO_WS.root_paths() == {}


def test_each_flow_binds_agents_of_its_own_root(two):
    a, b, _ = two
    for root, model in ((a, "haiku"), (b, "opus")):
        ag = root / ".claude" / "agents"
        ag.mkdir(parents=True)
        shutil.copytree(FIX / "agents", ag, dirs_exist_ok=True)
        text = ["---", "name: critic", "description: d", f"model: {model}", "---", "body", ""]
        (ag / "critic.md").write_text("\n".join(text), encoding="utf-8")
    _skill(a, "fa")
    _skill(b, "fb")
    la, lb = S.load("fa"), S.load("fb")
    assert la.agents["critic"].model == "haiku" and lb.agents["critic"].model == "opus"
    assert la.agents["critic"].path.is_relative_to(a)
    s1 = lb.stamp
    p = a / ".claude" / "agents" / "critic.md"
    p.write_text(p.read_text(encoding="utf-8") + "\nx", encoding="utf-8")
    assert S.load("fb").stamp == s1


def test_load_parses_only_its_own_flow_and_public_is_cached(two, monkeypatch):
    a, b, _ = two
    _skill(a, "one")
    _skill(b, "two")
    S._public.clear()
    calls, reads = [], []
    monkeypatch.setattr(S, "_in_public_repo", lambda p: calls.append(p) or False)
    real = S.read_skill
    monkeypatch.setattr(S, "read_skill", lambda t: reads.append(1) or real(t))
    S.scan()
    S.scan()
    assert len(calls) == 2
    reads.clear()
    S.load("one")
    assert len(reads) == 1
