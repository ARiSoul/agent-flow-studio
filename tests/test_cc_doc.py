from __future__ import annotations

import pytest

from agent_flow_studio.claude_code.doc import atomic_write, get, parse, put, render

LF = "---\nname: a\ndescription: >\n  x\n  y\nother: 1\n---\n\nBody\r\n"
CRLF = LF.replace("\n", "\r\n")


@pytest.mark.parametrize(
    "text",
    [
        LF,
        CRLF,
        "\ufeff" + LF,
        "No front\n",
        "",
        "---\nname: a\n",  # never closed
        "---\n# note\nname: a\n\nx: 1\n---",  # comment, blank line, no final newline
        "---\r\nname: a\n---   \nB",  # mixed endings
    ],
)
def test_round_trip_is_byte_exact(text):
    assert render(parse(text)) == text


def test_put_changes_one_key_only():
    out = render(put(parse(CRLF), "description", "new"))
    assert out == "---\r\nname: a\r\ndescription: new\r\nother: 1\r\n---\r\n\r\nBody\r\r\n"
    assert get(put(parse(CRLF), "description", "new"), "description") == "new"
    assert get(parse(CRLF), "description") == "x y\n"
    assert get(parse(CRLF), "missing") is None


def test_put_adds_missing_key():
    assert render(put(parse("---\nname: a\n---\nB"), "model", "opus")) == (
        "---\nname: a\nmodel: opus\n---\nB"
    )


def test_put_keeps_blank_line_after_key():
    out = render(put(parse("---\na: 1\n\nb: 2\n---\n"), "a", "z"))
    assert out == "---\na: z\n\nb: 2\n---\n"


def test_atomic_write_keeps_bytes(tmp_path):
    p = tmp_path / "f.md"
    atomic_write(p, CRLF)
    assert p.read_bytes() == CRLF.encode("utf-8")


SEQ = "---\nname: a\ntools:\n- Read\n- Grep\nmodel: x\n---\nBody\n"


def test_column_zero_block_sequence_belongs_to_its_key():
    doc = parse(SEQ)
    assert [k for k, _ in doc.front] == ["name", "tools", "model"]
    assert get(doc, "tools") == ["Read", "Grep"]
    assert render(doc) == SEQ


def test_put_replaces_all_lines_of_a_sequence_key():
    import yaml

    out = render(put(parse(SEQ), "tools", "Read"))
    assert out == "---\nname: a\ntools: Read\nmodel: x\n---\nBody\n"
    assert yaml.safe_load(out.split("---\n")[1]) == {"name": "a", "tools": "Read", "model": "x"}
