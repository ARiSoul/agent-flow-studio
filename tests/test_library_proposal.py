"""Library agent proposals (both assistants): checked like Save, all the problems at once, never
saved."""
import pytest
import yaml

from agent_flow_studio.builder import library
from agent_flow_studio.builder.library_proposal import propose

GOOD = {"description": "Reviews a diff.", "prompt": "Review the diff. Cite file:line.",
        "inputs": {"diff": {"type": "text", "description": "The diff"}}}


def test_a_good_proposal_is_returned_with_yaml():
    r = propose("diff_checker", "Diff checker", {}, "", GOOD)
    assert r["ok"], r
    p = r["proposal"]
    assert p["id"] == "diff_checker" and p["title"] == "Diff checker"
    assert p["exists"] is False and p["location"] == "local"
    assert "diff:" in p["agent_yaml"] and p["prompt"].startswith("Review the diff.")
    assert p["agent"]["description"] == "Reviews a diff."
    assert not list(library.local_dir().glob("*"))  # nothing written


def test_all_problems_at_once():
    r = propose("Bad Id", "T", {}, "", {"description": "x", "prompt": "p", "autonomy": "auto",
                                         "inputs": {"a": {"type": "text", "from": "x.y"}}})
    assert not r["ok"]
    text = " | ".join(r["problems"])
    assert len(r["problems"]) >= 3, text
    assert "auto" in text and "from" in text and "Bad Id" in text


def test_base_fields_are_kept():
    base = {"description": "Old.", "tools": ["workspace.read"]}
    r = propose("x_agent", "X", base, "Do it.", {"description": "New."})
    assert r["ok"], r
    agent = r["proposal"]["agent"]
    assert agent["description"] == "New." and agent["tools"] == ["workspace.read"]
    assert r["proposal"]["prompt"] == "Do it."


def test_a_base_from_a_flow_loses_its_links():
    """An agent copied from a flow keeps its inputs, without the flow's `from` links."""
    base = {"description": "D.", "inputs": {"a": {"type": "text", "from": "input.a"}}}
    r = propose("linked", "L", base, "P.", {})
    assert r["ok"], r
    assert "from" not in r["proposal"]["agent"]["inputs"]["a"]


def test_existing_local_agent_is_flagged():
    library.save_local("mine", "Mine", {"description": "D."}, "P.")
    r = propose("mine", "Mine", {}, "", {"description": "D2.", "prompt": "P2."})
    assert r["ok"] and r["proposal"]["exists"] is True


def test_public_location_checks_private_terms(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "private_terms.txt").write_text("acme\n", encoding="utf-8")
    r = propose("rev", "Rev", {}, "", {"description": "Reviews acme code.", "prompt": "P."},
                location="public")
    assert not r["ok"] and any("acme" in p for p in r["problems"])
    assert propose("rev", "Rev", {}, "", {"description": "Reviews acme code.", "prompt": "P."})[
        "ok"]  # local: private words are fine


def test_secret_like_text_is_refused(monkeypatch):
    """Rule 2: no secrets in a library agent (both assistants, the window's check and Save)."""
    r = propose("tok_agent", "T", {}, "", {"description": "Calls the API.",
                                         "prompt": "Use api_key: sk1234567890abcdef here."})
    assert not r["ok"] and any("secret" in p for p in r["problems"])
    with pytest.raises(library.LibraryError, match="secret"):
        library.save_local("tok_agent", "T", {"description": "D."}, "token = ghp_" + "a" * 30)
    assert propose("env_agent", "E", {}, "", {"description": "D.",
                                             "prompt": "The token comes as ${API_TOKEN}."})["ok"]


def test_an_unknown_provider_is_refused():
    r = propose("prov_agent", "P", {}, "", {"description": "D.", "prompt": "P.",
                                           "model": "nosuchprovider/some-model"})
    assert not r["ok"] and any("nosuchprovider" in p for p in r["problems"])
    assert propose("plain_agent", "P", {}, "", {"description": "D.", "prompt": "P.",
                                              "model": "sonnet"})["ok"]


def test_definitions_with_aliases_are_refused():
    with pytest.raises(yaml.YAMLError, match="aliases"):
        library.load_definition("a: &x [1, 2]\nb: *x\n")
    assert library.load_definition("description: D.\n") == {"description": "D."}
