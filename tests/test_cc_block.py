from pathlib import Path

import pytest
from pydantic import ValidationError

from agent_flow_studio.claude_code import rules
from agent_flow_studio.claude_code.block import CCStep, read_skill, write_skill

FIXTURE = Path(__file__).parent / "fixtures/claude_code/skills/review-loop/SKILL.md"


def _text() -> str:
    return FIXTURE.read_text(encoding="utf-8")


def test_reads_the_reference_block():
    sk = read_skill(_text())
    assert sk.error is None and sk.flow is not None
    assert list(sk.flow.steps) == ["design", "approve_rules", "build", "critic",
                                   "review_round", "finish", "review_finish", "done"]
    assert next(iter(sk.flow.steps)) == "design"
    assert len(sk.flow.edges) == 11
    assert sk.flow.edges[1].on == "approve"
    assert sk.flow.inputs["topic"].key is True


def test_write_changes_only_the_block():
    text = _text()
    sk = read_skill(text)
    flow = sk.flow.model_copy(deep=True)
    flow.steps["build"].max_runs = 5
    out = write_skill(sk, flow, "review-loop", "Design, build and review a piece of work in rounds, "
                      "with the person approving each stage.")
    a, b = sk.block_span
    assert out[: len(text) - len(sk.doc.body) + a] == text[: len(text) - len(sk.doc.body) + a]
    again = read_skill(out)
    assert again.flow.steps["build"].max_runs == 5
    assert again.flow.edges[1].on == "approve" and "on: approve" in out
    assert out.endswith("```\n")
    assert out.endswith(text[len(text) - len(sk.doc.body) + b:])
    assert "Notes for the conductor" in out and "owner: team-a" in out
    assert rules.rules_state(again.doc.body) == "ok"
    assert write_skill(again, again.flow, "review-loop", "Design, build and review a piece of work "
                       "in rounds, with the person approving each stage.") == out


def test_an_unchanged_flow_keeps_the_block_bytes():
    """Only the description (or an agent) changed: the block a person or Claude Code wrote keeps
    its comments and style; a change of the flow writes it again."""
    sk = read_skill(_text())
    a, b = sk.block_span
    block = sk.doc.body[a:b].replace("title:", "# the person's note\ntitle:", 1)
    sk = read_skill(_text().replace(sk.doc.body[a:b], block))
    assert sk.error is None
    out = write_skill(sk, sk.flow.model_copy(deep=True), "review-loop", "A new description.")
    assert block in out and "description: A new description." in out
    flow = sk.flow.model_copy(deep=True)
    flow.steps["build"].max_runs = 7
    out = write_skill(sk, flow, "review-loop", "A new description.")
    assert "# the person's note" not in out and read_skill(out).flow.steps["build"].max_runs == 7


def test_write_without_block_appends_one():
    sk = read_skill("---\nname: x\ndescription: d\n---\nHello\n")
    assert sk.flow is None and sk.error.startswith("the skill has no")
    flow = read_skill(_text()).flow
    out = write_skill(sk, flow, "y", "e")
    assert out.startswith("---\nname: y\ndescription: e\n---\nHello\n\n```yaml flow\n")
    assert read_skill(out).error is None


@pytest.mark.parametrize("key", ["two words", "a=b", "1st", "ação"])
def test_input_keys_fit_the_run_command(key):
    text = _text().replace("  topic: {type: text, key: true", f"  '{key}': {{type: text, key: true")
    sk = read_skill(text)
    assert sk.flow is None and sk.error.startswith(f"input {key!r}: letters, digits and _")


def test_two_blocks_is_one_error():
    t = _text()
    sk = read_skill(t + "\n```yaml flow\ntitle: x\n```\n")
    assert sk.flow is None
    assert sk.error.startswith("the skill has 2 ```yaml flow blocks")


def test_bad_yaml_is_one_error():
    sk = read_skill("---\nname: x\n---\n```yaml flow\ntitle: [oops\n```\n")
    assert sk.flow is None
    assert sk.error.startswith("the flow block is not valid YAML")


def test_validation_errors_are_messages():
    bad = "```yaml flow\ntitle: t\nsteps:\n  a: {agent: x, reads: [d/f.md]}\n```\n"
    assert read_skill(bad).error.startswith("d/f.md' is not a file name") or \
        "not a file name" in read_skill(bad).error
    assert "agent step" in read_skill("```yaml flow\ntitle: t\nsteps: {a: {}}\n```\n").error
    assert "not valid" in read_skill("```yaml flow\ntitle: t\n```\n").error


def test_step_is_agent_or_gate():
    with pytest.raises(ValidationError):
        CCStep(agent="a", gate="human")
    with pytest.raises(ValidationError):
        CCStep()


def test_rules_state_and_put():
    body = "\nFree text.\n"
    assert rules.rules_state(body) == "missing"
    put = rules.put_rules(body)
    assert rules.rules_state(put) == "ok"
    assert put.endswith("Free text.\n") and put.startswith("\n<!-- studio:rules v1")
    assert rules.put_rules(put) == put
    old = put.replace("studio:rules v1", "studio:rules v0")
    assert rules.rules_state(old) == "old"
    assert rules.put_rules(old) == put
    crlf = rules.put_rules("a\r\nb\r\n")
    assert "\n" not in crlf.replace("\r\n", "")


def test_written_block_reads_back_with_standard_yaml():
    import yaml

    from agent_flow_studio.claude_code.block import dump_flow

    flow = read_skill(_text()).flow
    flow2 = flow.model_copy(update={"title": "True"})
    for f in (flow, flow2):
        out = write_skill(read_skill("---\nname: x\n---\n"), f, "x", "d")
        inner = out.split("```yaml flow\n")[1].rsplit("```", 1)[0]
        assert yaml.safe_load(inner) == {"version": 1, **f.model_dump(by_alias=True,
                                                                      exclude_defaults=True)}
        assert read_skill(out).flow == f
    assert "on: approve" not in dump_flow(flow)
    assert 'title: "True"' in dump_flow(flow2) or "title: 'True'" in dump_flow(flow2)


def test_only_top_level_fences_are_blocks():
    real = "```yaml flow\ntitle: t\nsteps: {a: {agent: x}}\n```\n"
    for outer in ("```md", "````", "~~~"):
        close = outer[0] * len(outer.rstrip("md"))
        inner = "" if outer == "```md" else "```\n"  # in a 3-backtick fence a closer ends it
        nested = f"{outer}\n```yaml flow\ntitle: no\n{inner}{close}\n"
        text = "---\nname: x\n---\n" + nested + "\n" + real
        sk = read_skill(text)
        assert sk.error is None and sk.flow.title == "t"
        assert text[sk.block_span[0]:sk.block_span[1]] == "title: t\nsteps: {a: {agent: x}}\n" \
            or text.endswith(real)
        assert sk.doc.body[sk.block_span[0]:sk.block_span[1]].startswith("title: t")
    tilde = "~~~yaml flow\ntitle: t\nsteps: {a: {agent: x}}\n~~~\n"
    assert read_skill(tilde).error is None
