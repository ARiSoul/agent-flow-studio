"""An agent's question in a real browser: the agent asks the person (io.ask_person) through the
studio's real guard hook (see FakeModel.asks); the question card waits in the Run panel, the
person answers (a suggested answer put in the box, their own words, or "let the agent decide"),
and what the agent then decided by itself shows with the results."""
from __future__ import annotations

import re

import pytest

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

pytestmark = pytest.mark.e2e

QUESTION = "Which audience is the report for?"


def start_run(page, model) -> None:
    model.asks["planner"] = (QUESTION, ["engineers", "managers"])
    page.get_by_role("button", name="Run", exact=True).click()
    page.get_by_role("textbox", name="Topic *").fill("agents")
    page.get_by_role("button", name="▶ Run").click()


def planner(page):
    """The planner's row in the Steps list (its head: name and state)."""
    return page.get_by_role("list", name="Steps").get_by_role("button", name=re.compile(r"^planner"))


def card(page):
    return page.get_by_role("group", name="Question from planner")


def test_the_person_picks_a_suggested_answer(page, model):
    start_run(page, model)
    c = card(page)
    expect(c).to_be_visible()
    expect(c).to_contain_text(QUESTION)
    expect(page.get_by_role("heading", name=re.compile("Needs you"))).to_be_visible()
    expect(planner(page)
           ).to_contain_text("waiting for you")
    chip = c.get_by_role("button", name="managers")
    chip.click()  # a suggested answer goes into the box; Send answer sends it
    expect(chip).to_have_attribute("aria-pressed", "true")
    expect(c.get_by_role("textbox", name="Your answer")).to_have_value("managers")
    c.get_by_role("button", name="Send answer").click()
    expect(c).to_be_hidden()
    expect(planner(page)
           ).to_contain_text("done")
    assert model.answers == ["managers"]
    page.get_by_role("radio", name="Log").click()
    log = page.locator(".rp-view:not([hidden]) .rp-lines")
    expect(log).to_contain_text(f"asks: {QUESTION}")
    expect(log).to_contain_text("You answered: managers")
    assert page.errors == []


def test_send_needs_words_and_let_the_agent_decide(page, model):
    start_run(page, model)
    c = card(page)
    expect(c).to_be_visible()
    send = c.get_by_role("button", name="Send answer")
    expect(send).to_have_attribute("aria-disabled", "true")  # nothing is sent without words
    expect(send).to_have_attribute("title", "Write an answer first")
    c.get_by_role("button", name="Let the agent decide").click()
    expect(c).to_be_hidden()
    expect(planner(page)
           ).to_contain_text("done")
    assert model.answers and model.answers[0].startswith("The person lets you decide")
    # what the agent decided by itself, with its evidence, is with the results
    page.get_by_role("radio", name=re.compile("Results")).click()
    results = page.get_by_role("region", name="Results")
    expect(results).to_contain_text("Decided by the agents (1)")
    expect(results).to_contain_text("README.md:1")
    assert page.errors == []


def test_own_words_are_the_answer(page, model):
    start_run(page, model)
    c = card(page)
    expect(c).to_be_visible()
    c.get_by_role("textbox", name="Your answer").fill("new team members")
    c.get_by_role("button", name="Send answer").click()
    expect(c).to_be_hidden()
    expect(planner(page)
           ).to_contain_text("done")
    assert model.answers == ["new team members"]
    assert page.errors == []
