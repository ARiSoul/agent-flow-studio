"""The main paths of the editor in a real browser (see conftest.py: fake model, temporary folders)."""
from __future__ import annotations

import re

import pytest

try:
    from playwright.sync_api import expect
except ImportError:  # the fixtures skip (or fail, in CI) with the reason
    expect = None

pytestmark = pytest.mark.e2e


def open_section(page, name: str) -> None:
    """Opens a folded part of the properties panel (it may be open already)."""
    closed = page.locator("details.insp-sec:not([open]) > summary", has_text=name)
    if closed.count():
        closed.first.click()


def start_run(page, topic: str = "agents") -> None:
    page.get_by_role("button", name="Run", exact=True).click()
    page.get_by_role("textbox", name="Topic *").fill(topic)
    page.get_by_role("button", name="▶ Run").click()


def test_the_flow_opens_valid_with_its_nodes(page):
    expect(page.get_by_role("combobox", name="Flow")).to_have_value("parallel")
    expect(page.locator(".tb-status")).to_have_attribute("data-status", re.compile("^(ok|warn)$"))
    canvas = page.get_by_role("application")
    for node in ("planner", "researcher_a", "researcher_b", "writer", "Check the report"):
        expect(canvas.get_by_text(node, exact=False).first).to_be_visible()
    assert page.errors == []


def test_a_run_reaches_its_gate_shows_the_report_and_ends_when_approved(page, model):
    start_run(page)
    gate = page.get_by_role("group", name="Human approval: Check the report")
    expect(gate).to_be_visible()
    # the draft report, Markdown table included, is on the gate card
    expect(gate.get_by_role("heading", name="Report")).to_be_visible()
    expect(gate.get_by_role("cell", name="first")).to_be_visible()
    steps = page.get_by_role("list", name="Steps")
    for agent in ("planner", "researcher_a", "researcher_b", "writer"):
        expect(steps.get_by_role("button", name=f"{agent} done")).to_be_visible()
    expect(steps.get_by_role("button", name="too_small stop skipped")).to_be_visible()
    gate.get_by_role("textbox", name="Comment or answer").fill("looks good")
    gate.get_by_role("button", name="Approve").click()
    expect(gate).to_be_hidden()
    expect(page.get_by_role("button", name="approve approval")).to_contain_text("done")
    assert sorted(c["agent"] for c in model.calls) == ["planner", "researcher_a", "researcher_b",
                                                        "writer"]
    # the run is in the history and opens again
    page.get_by_role("tab", name="History 1").click()
    expect(page.get_by_role("tabpanel")).to_contain_text("done")
    assert page.errors == []


def test_pause_a_running_step_and_go_on_in_its_session(page, model):
    model.slow["planner"] = 60  # it works until the pause
    start_run(page)
    pause = page.get_by_role("button", name="⏸ Pause")
    expect(pause).to_be_enabled()
    pause.click()
    card = page.get_by_role("group", name="Paused by you: planner")
    expect(card).to_be_visible()
    expect(page.get_by_role("list", name="Steps").get_by_role("button", name="planner paused")
           ).to_be_visible()
    card.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("group", name="Human approval: Check the report")).to_be_visible()
    planner = [c for c in model.calls if c["agent"] == "planner"]
    assert planner[0]["resume"] is None and planner[1]["resume"] == "s-planner-1"
    assert page.errors == []


def test_stop_ends_a_run_and_new_run_is_ready_again(page, model):
    model.slow["planner"] = 60
    start_run(page)
    page.locator("aside.right").get_by_role("button", name="Stop", exact=True).click()  # not the palette tile
    expect(page.get_by_role("list", name="Steps").get_by_role("button", name="planner")
           ).to_contain_text("interrupted")
    page.get_by_role("tab", name="New run").click()
    expect(page.get_by_role("button", name="▶ Run")).to_be_enabled()
    assert page.errors == []


def test_a_provider_added_from_the_model_field_reaches_the_model_picker(page):
    page.get_by_role("button", name="Properties", exact=True).click()
    open_section(page, "Run settings")
    page.get_by_role("button", name="Providers…").first.click()
    window = page.get_by_role("dialog", name="Model providers")
    window.get_by_role("button", name="+ New provider…").click()
    window.get_by_role("button", name=re.compile(r"^Gateway \(other models\)")).click()
    window.get_by_role("textbox", name=re.compile(r"^Name ")).fill("e2e")  # label + hint
    window.get_by_role("textbox", name="Base URL").fill("http://localhost:4999")
    window.get_by_role("textbox", name=re.compile(r"^Models ")).fill("gpt-5")
    window.get_by_role("button", name="Save").click()
    expect(window.get_by_role("status")).to_contain_text("Saved in providers.yaml")
    window.get_by_role("textbox", name="Or read it from an environment variable").fill("E2E_KEY")
    window.get_by_role("button", name="Use this variable").click()
    expect(window).to_contain_text("The key is not set")
    window.get_by_role("button", name="Close").click()
    expect(window).to_be_hidden()
    model_field = page.get_by_role("combobox", name="Model")
    model_field.click()  # the list says the provider of its models
    expect(page.get_by_role("listbox").get_by_role("option", name="e2e/gpt-5")).to_contain_text("e2e · gateway")
    model_field.press("Escape")
    model_field.fill("e2e/gpt-5")
    expect(page.get_by_role("button", name="Runs on e2e (gateway)")).to_be_visible()
    expect(page.get_by_text("— its key is not set")).to_be_visible()
    assert page.errors == []


def test_the_interface_language_changes(page):
    page.get_by_role("button", name="View", exact=True).click()  # language, theme and node style live there
    language = page.locator("select:has(option[value='pt'])")  # its label changes with it
    language.select_option("pt")
    expect(page.get_by_role("button", name="Propriedades", exact=True)).to_be_visible()
    language.select_option("es")
    expect(page.get_by_role("button", name="Propiedades", exact=True)).to_be_visible()
    assert page.errors == []


def test_the_node_menu_duplicates_and_renames_and_undo_goes_back(page):
    canvas = page.get_by_role("application")
    canvas.locator(".react-flow__node[data-id='writer']").click(button="right")
    menu = page.get_by_role("menu")
    expect(menu.get_by_role("menuitem", name="Properties")).to_be_visible()
    menu.get_by_role("menuitem", name="Duplicate").click()
    copy = canvas.locator(".react-flow__node[data-id='writer_2']")
    expect(copy).to_be_visible()
    copy.click(button="right")
    page.get_by_role("menu").get_by_role("menuitem", name="Rename…").click()
    form = page.get_by_role("dialog", name="Rename writer_2")
    form.get_by_role("textbox").fill("editor")
    form.get_by_role("button", name="Rename").click()
    expect(canvas.locator(".react-flow__node[data-id='editor']")).to_be_visible()
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_enabled()  # changed, not saved
    page.get_by_role("button", name="Undo").click()
    page.get_by_role("button", name="Undo").click()
    expect(canvas.locator(".react-flow__node[data-id='editor']")).to_have_count(0)
    expect(canvas.locator(".react-flow__node[data-id='writer_2']")).to_have_count(0)
    assert page.errors == []


def test_a_library_agent_is_copied_into_the_flow(page):
    page.locator(".pal.lib").filter(has_text="Summarizer").click()  # the palette entry
    canvas = page.get_by_role("application")
    expect(canvas.locator(".react-flow__node[data-id='summarizer']")).to_be_visible()
    expect(page.locator(".tb-toast")).to_contain_text("Summarizer copied from the library.")  # the visible toast
    assert page.errors == []


def test_a_new_blank_flow_is_created_and_opened(page):
    page.get_by_role("button", name="New", exact=True).click()
    form = page.get_by_role("dialog", name="New flow")
    form.get_by_role("textbox", name=re.compile(r"^Name")).fill("e2e-flow")
    form.get_by_role("textbox", name=re.compile(r"^Title")).fill("E2E flow")
    expect(form.get_by_role("radio", name=re.compile("^Blank"))).to_be_checked()  # the default start
    form.get_by_role("button", name="Create").click()
    expect(page.locator(".tb-toast")).to_contain_text("Flow e2e-flow created.")  # the visible toast
    expect(page.get_by_role("combobox", name="Flow")).to_have_value("e2e-flow")
    # a new flow runs on the graph engine (the recommended mode)
    page.get_by_role("button", name="Properties", exact=True).click()
    open_section(page, "Engine")
    expect(page.get_by_role("combobox", name="Execution")).to_have_value("graph")
    assert page.errors == []


def test_a_long_orchestrator_flow_is_converted_to_the_graph_engine(page):
    page.get_by_role("combobox", name="Flow").select_option("legacy")
    expect(page.get_by_role("combobox", name="Flow")).to_have_value("legacy")
    # the warning: longer than the orchestrator is for
    page.locator(".tb-status").click()  # opens the bottom panel at Problems
    problems = page.get_by_role("contentinfo").locator(".problems")
    expect(problems).to_contain_text("the orchestrator is for short flows")
    page.get_by_role("button", name="Properties", exact=True).click()
    page.get_by_role("button", name="Convert to the graph engine…").click()
    dialog = page.get_by_role("dialog", name="Convert to the graph engine")
    expect(dialog).to_contain_text("Ready to convert. 4 agents need inputs or outputs afterwards.")
    agents = dialog.get_by_role("region", name="Agents to check")
    expect(agents).to_contain_text("a2")
    expect(agents).to_contain_text("Gets only the flow task.")
    expect(dialog.get_by_role("region", name="Conditions removed")).to_contain_text("was: finished")
    dialog.get_by_role("button", name="Convert draft").click()
    expect(dialog).to_be_hidden()
    open_section(page, "Engine")
    expect(page.get_by_role("combobox", name="Execution")).to_have_value("graph")
    expect(page.get_by_role("button", name="Convert to the graph engine…")).to_have_count(0)
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_enabled()  # not saved yet
    expect(page.get_by_role("contentinfo")).not_to_contain_text("the orchestrator is for short flows")
    page.get_by_role("button", name="Undo").click()
    expect(page.get_by_role("combobox", name="Execution")).to_have_value("orchestrator")
    assert page.errors == []


def test_a_temporary_api_error_retries_by_itself_or_now(page, model):
    model.fail["planner"] = 1  # its first session ends with "API Error: 529 overloaded"
    start_run(page)
    card = page.get_by_role("group", name="planner failed, retrying")
    expect(card).to_be_visible()
    expect(card).to_contain_text("The model API is overloaded (529).")
    expect(card).to_contain_text("you don't need to act")
    card.get_by_role("button", name="Retry now").click()  # no need to wait for the countdown
    expect(page.get_by_role("group", name="Human approval: Check the report")).to_be_visible()
    assert [c["agent"] for c in model.calls].count("planner") == 2
    assert page.errors == []


def test_run_flow_in_the_top_bar_starts_a_run_and_follows_it(page):
    run = page.get_by_role("button", name="Run flow")
    expect(run).to_be_visible()
    run.click()
    topic = page.get_by_role("textbox", name="Topic *")
    expect(topic).to_be_focused()  # straight to the first input
    topic.fill("agents")
    page.get_by_role("button", name="▶ Run").click()
    # at the gate the same button says the run needs you, and opens it
    expect(page.get_by_role("button", name="Needs you: open the run")).to_be_visible()
    assert page.errors == []


def test_the_bar_says_a_run_is_going_and_ctrl_enter_in_a_gate_answers_it(page, model):
    model.slow["planner"] = 1.5
    page.get_by_role("button", name="Run flow").click()
    page.get_by_role("textbox", name="Topic *").fill("agents")
    page.get_by_role("button", name="▶ Run").click()
    expect(page.get_by_role("button", name="Running: open the run")).to_be_visible()
    gate = page.get_by_role("group", name="Human approval: Check the report")
    expect(gate).to_be_visible()
    box = gate.get_by_role("textbox", name="Comment or answer")
    box.fill("shorter, please")
    box.press("Control+Enter")  # answers the gate: never a second run
    expect(gate).to_be_hidden()
    expect(page.get_by_role("tab", name="History 1")).to_be_visible()
    assert page.errors == []


def test_a_step_says_where_its_tokens_go(page):
    start_run(page)
    gate = page.get_by_role("group", name="Human approval: Check the report")
    expect(gate).to_be_visible()
    steps = page.get_by_role("list", name="Steps")
    steps.get_by_role("button", name="planner done").click()
    # the fixed prompt of the step's session, estimated from its parts (no workspace context here)
    expect(steps).to_contain_text(re.compile(r"Prompt at the start ≈ \d"))
    assert page.errors == []
