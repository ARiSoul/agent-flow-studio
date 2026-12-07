# Flows that live in Claude Code — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The studio shows, edits, watches and validates flows whose only copy is Claude Code
files (`.claude/agents/*.md` + `.claude/skills/<flow>/SKILL.md` with a `yaml flow` block), and
moves an existing studio flow into that form once.

**Architecture:** A new backend package `src/agent_flow_studio/claude_code/` reads and writes
the files (owned parts only, everything else byte for byte), validates them, and maps a flow to
a FlowSpec-shaped *view* (plus side data the FlowSpec cannot hold) so the existing canvas and
inspector draw and edit it. A new router `editor/api/cc_flows.py` serves list/get/save/stamp/
move. The editor treats a flow with `kind: "claude-code"` as such: other load/save calls, a
2-second stamp poll, a conflict window, extra inspector fields, no Run panel.

**Tech Stack:** Python 3.10+, pydantic 2, PyYAML (no new dependency), FastAPI; React + TS
(Vite), vitest (`npm test`), Playwright E2E.

**Spec:** `docs/superpowers/specs/2026-12-06-claude-code-flows-design.md`

## Global Constraints

- Everything in the repository in English; every UI text through `t("key")` in `en.ts`, `pt.ts`,
  `es.ts` (same keys); every backend message with `msg(code, template, …)` and a line per code in
  `editor/src/i18n/server.pt.ts` and `server.es.ts`.
- Colours only through CSS tokens; no native `alert/confirm/prompt` (`useDialog()`); windows use
  `Modal.tsx`.
- No file over ~500 lines; a new route goes in its router (`register(app, ctx)`).
- Writes through the API need `csrf`; the move and the conflict "keep mine" also `person_only`.
- The studio writes only: frontmatter keys `name`, `description` (skill) / `name`,
  `description`, `tools`, `model` (agent) and the agent body; the marked rules section; the
  `yaml flow` block; `studio.json`. Every other byte of a file stays as it was (line endings
  included).
- Agent `model` values: `sonnet · opus · haiku · fable · inherit` or a fixed id from
  `cli_models`; never a provider-prefixed model. Tools: `Read, Glob, Grep, Edit, Write, Bash,
  WebFetch, WebSearch`. Default selection for a new agent: `Read, Glob, Grep, Write`.
- `max_runs` default 3, range 1–20. The rules version line is `studio:rules v1`.
- Agents in `~/.claude/agents/` (`AFS_CLAUDE_HOME` in tests) are read-only in the studio.
- A save into a root that is the studio's own public repo runs `publish.check_public` on the
  written text (rule 8).
- Tests never touch the machine (`tests/conftest.py` temp dirs, `AFS_CLAUDE_HOME`); no real
  model in CI. The studio engine is not changed.
- Writes are atomic (temp file + `os.replace`), UTF-8, keeping the file's line ending (`\r\n`
  if the file had one before the first `---` line end, else `\n`).
- Block YAML is written with `yaml.safe_dump(sort_keys=False, allow_unicode=True)`; comments
  inside the block are not kept (stated in the guide).

## Review Focus

1. A SKILL.md saved by a Windows editor (CRLF, BOM) — a studio save keeps CRLF and the free
   text byte for byte; a BOM is kept. Test in Task 1.
2. Claude Code changes SKILL.md between the editor's load and its Save — the save is refused
   (409) with the disk version; nothing is written. Test in Task 7.
3. The flow block is broken (bad YAML, two blocks, no block after an edit) — the list still shows
   the flow with one problem; GET returns the last good view, `read_only: true`. Test in Task 5.
4. A step names an agent that exists only in `~/.claude/agents/`, or in both places — the
   project one wins and is marked `shadows_user`; the user one is drawn read-only. Test in Task 2.
5. The same flow name in two roots, or the same as a studio flow — a validation problem
   `cc.name_taken` on both; the studio flow with `moved_to` is hidden. Test in Task 5.

---

### Task 1: Frontmatter documents that round-trip

**Files:**
- Create: `src/agent_flow_studio/claude_code/__init__.py` (empty docstring)
- Create: `src/agent_flow_studio/claude_code/doc.py`
- Test: `tests/test_cc_doc.py`

**Interfaces:**
- Produces:
  - `@dataclass class Doc: bom: str; eol: str; front: list[tuple[str, str]]; body: str` —
    `front` = the frontmatter as (key, raw text of that key's lines incl. continuation lines),
    order kept.
  - `parse(text: str) -> Doc` (no frontmatter → `front=[]`, body = whole text).
  - `render(doc: Doc) -> str` — `render(parse(t)) == t` for every input.
  - `get(doc, key) -> str | None` (YAML-parsed value of that key, no aliases; reuse
    `claude_sessions._NoAliases`).
  - `put(doc, key, value: str) -> Doc` — replaces only that key's lines (value dumped as a YAML
    scalar on one line), appends the key at the end of the frontmatter if missing.
  - `atomic_write(path: Path, text: str) -> None`.

- [ ] **Step 1: Write the failing tests**
  - `test_round_trip_is_byte_exact`: for `"---\nname: a\ndescription: >\n  x\n  y\nother: 1\n---\n\nBody\r\n"`,
    the same with all `\n` → `\r\n`, with a leading `"﻿"`, and `"No front\n"`:
    `render(parse(t)) == t`.
  - `test_put_changes_one_key_only`: `put(parse(crlf_text), "description", "new")` renders with
    `other: 1` line, the body and every `\r\n` unchanged, and `get(..., "description") == "new"`.
  - `test_put_adds_missing_key`: `put(parse("---\nname: a\n---\nB"), "model", "opus")` →
    `"---\nname: a\nmodel: opus\n---\nB"`.
- [ ] **Step 2: Run** `pytest tests/test_cc_doc.py -v` — Expected: FAIL (module missing).
- [ ] **Step 3: Implement `doc.py`.** A key line is a line at column 0 matching `^[A-Za-z_][\w-]*:`;
  following indented or blank lines belong to it. `put` dumps with
  `yaml.safe_dump({key: value}, allow_unicode=True, width=10_000)` and the file's `eol`.
- [ ] **Step 4: Run** `pytest tests/test_cc_doc.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** `git add src/agent_flow_studio/claude_code tests/test_cc_doc.py` ·
  `git commit -m "Claude Code files: frontmatter documents that round-trip"`

### Task 2: Agent files

**Files:**
- Create: `src/agent_flow_studio/claude_code/agents.py`
- Test: `tests/test_cc_agents.py`

**Interfaces:**
- Consumes: `doc.parse/render/get/put/atomic_write`.
- Produces:
  - `CC_TOOLS: tuple[str, ...] = ("Read","Glob","Grep","Edit","Write","Bash","WebFetch","WebSearch")`
  - `CC_MODELS: tuple[str, ...] = ("sonnet","opus","haiku","fable","inherit")`
  - `DEFAULT_TOOLS = ["Read","Glob","Grep","Write"]`
  - `@dataclass class CCAgent: name: str; description: str; tools: list[str]; model: str | None; body: str; path: Path; user: bool; shadows_user: bool = False`
  - `user_agents_dir() -> Path` (`$AFS_CLAUDE_HOME/agents` or `~/.claude/agents`).
  - `read_agent(path: Path, user: bool = False) -> CCAgent` (`tools` split on commas, trimmed;
    missing `tools` = `[]` meaning "all", kept as such).
  - `list_agents(roots: list[Path]) -> dict[str, CCAgent]` — project agents of every root, then
    user agents not shadowed; a project agent with a user twin gets `shadows_user=True`.
  - `write_agent(a: CCAgent) -> None` — refuses `a.user` (`ValueError`); writes via `put` for
    `name`, `description`, `tools` (`", ".join`), `model` (omitted key stays omitted when
    `None`) and replaces the body after the frontmatter.

- [ ] **Step 1: Failing tests**
  - `test_reads_the_reference_agent`: a fixture copy of
    `bugs-in-the-box/.claude/agents/class-rules-critic.md` (put it in
    `tests/fixtures/claude_code/agents/`) → `tools == ["Read","Glob","Grep","Bash","Write"]`,
    `model == "opus"`, body starts with `"Goal: judge"`.
  - `test_write_keeps_unknown_keys_and_body_bytes`: an agent with an extra `color: red` key and
    CRLF; change `model` → only the `model` line differs (`difflib` on the bytes = 1 line).
  - `test_project_agent_shadows_user_agent` (Review Focus 4): same name in `root/.claude/agents`
    and `AFS_CLAUDE_HOME/agents` → project one returned, `shadows_user is True`; a user-only one
    returned with `user is True`; `write_agent(user_one)` raises `ValueError`.
- [ ] **Step 2: Run** `pytest tests/test_cc_agents.py -v` — FAIL.
- [ ] **Step 3: Implement `agents.py`.** Add `AFS_CLAUDE_HOME` handling only if `skills.py`
  doesn't already expose a helper; reuse it if it does.
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** "Claude Code files: agent files".

### Task 3: The flow block and the SKILL.md

**Files:**
- Create: `src/agent_flow_studio/claude_code/block.py`
- Create: `src/agent_flow_studio/claude_code/rules.md` (the conducting rules text)
- Create: `src/agent_flow_studio/claude_code/rules.py`
- Test: `tests/test_cc_block.py`

**Interfaces:**
- Produces (`block.py`, pydantic, `extra="forbid"`):
  - `CCInput(type: Literal["text","number","choice","bool","path"]="text", optional=False, default: Any=None, options: list[str]=[], description="", key=False)`
  - `CCStep(agent: str|None=None, gate: Literal["human","stop"]|None=None, reads: list[str]=[], writes: list[str]=[], shows: list[str]=[], note: str="", message: str="", max_runs: int = Field(3, ge=1, le=20), join: Literal["all","any"]="all")` — exactly one of `agent`/`gate`; file names match `^[\w.-]{1,80}$` (no slashes).
  - `CCEdge(from_: str (alias "from"), to: str, on: Literal["approve","reply"]|None=None, when: str="", label: str = Field("", max_length=40))`
  - `CCFlow(version: Literal[1]=1, title: str, inputs: dict[str, CCInput]={}, steps: dict[str, CCStep], edges: list[CCEdge]=[])` — `steps` keeps order; first = start.
  - `@dataclass class Skill: doc: Doc; block_span: tuple[int,int] | None; flow_raw: Any; flow: CCFlow | None; error: str | None` — span = offsets of the block's inner YAML within `doc.body`.
  - `read_skill(text: str) -> Skill` — `error` set (and `flow=None`) when: no block, two blocks (`cc.two_blocks`), YAML error, validation error. Block fence = a line `` ```yaml flow `` up to the next line `` ``` ``.
  - `write_skill(sk: Skill, flow: CCFlow, name: str, description: str) -> str` — puts `name`/`description`, replaces only the block's inner YAML (dump `flow.model_dump(by_alias=True, exclude_defaults=True)`), keeps everything else; with no block, appends `"\n```yaml flow\n…```\n"` at the end of the body.
- Produces (`rules.py`):
  - `RULES_VERSION = 1`; `rules_text() -> str` (reads `rules.md`, wrapped in `<!-- studio:rules v1 — conducting rules, kept by the studio -->` … `<!-- /studio:rules -->`).
  - `rules_state(body: str) -> Literal["ok","old","missing"]` (by the version number in the marker).
  - `put_rules(body: str) -> str` — replaces the marked section, or inserts it right after the frontmatter when missing.
- `rules.md` content: the bullet list of the spec's "The conducting rules", written as
  instructions to the conductor, plus: "The flow is the `yaml flow` block below: follow its
  steps, edges, `reads`/`writes`, `shows`, `note`, `max_runs`; edges without `on`/`when` out of
  one step start their agents together; a step with several incoming edges waits for all of them
  (`join: any`: the first)." Start from `bugs-in-the-box/.claude/skills/class-rules-creator/SKILL.md`
  lines 8–44, made generic.

- [ ] **Step 1: Failing tests**
  - `test_reads_the_reference_block`: fixture `tests/fixtures/claude_code/skills/class-rules-creator/SKILL.md`
    = the spec's example block (with `review_finish`) + rules + a free-text paragraph →
    `flow.steps` keys in order `design … done`, first is `design`, 11 edges.
  - `test_write_changes_only_the_block`: change `steps["build"].max_runs` to 5 → the rendered text
    differs from the input only inside the block; the free-text paragraph and the rules section
    are equal.
  - `test_two_blocks_is_one_error` and `test_bad_yaml_is_one_error` → `flow is None`,
    `error` starts with the code text.
  - `test_step_is_agent_or_gate`: `CCStep(agent="a", gate="human")` and `CCStep()` raise.
  - `test_rules_state_and_put`: body without marker → `missing`; after `put_rules` → `ok`;
    marker `v0` → `old`; `put_rules` twice gives the same text.
- [ ] **Step 2: Run** `pytest tests/test_cc_block.py -v` — FAIL.
- [ ] **Step 3: Implement** `block.py`, `rules.md`, `rules.py`; validation errors are `MsgError`
  with codes `cc.two_blocks`, `cc.no_block`, `cc.block_yaml`, `cc.step_kind`, `cc.file_name`;
  add the codes to `server.pt.ts`/`server.es.ts`.
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** "Claude Code files: the flow block and the conducting rules".

### Task 4: Validation

**Files:**
- Create: `src/agent_flow_studio/claude_code/check.py`
- Test: `tests/test_cc_check.py`

**Interfaces:**
- Consumes: `CCFlow`, `CCAgent`, `cli_models` fixed ids (`cli_models.fixed_ids()`).
- Produces: `check(flow: CCFlow, agents: dict[str, CCAgent]) -> list[dict]` — each
  `{"code", "msg", "nodes": [step ids]}` built with `msg(...)`; codes:
  `cc.agent_missing`, `cc.agent_unreadable`, `cc.tool_unknown`, `cc.model_unknown`,
  `cc.edge_step`, `cc.on_needs_human`, `cc.human_no_approve`, `cc.unreachable` (one message
  listing the steps, like `spec.unreachable`), `cc.key_twice`, `cc.stop_has_out`.

- [ ] **Step 1: Failing tests** — one test per code, each a minimal flow that triggers exactly that
  code and no other; plus `test_reference_flow_is_clean` (Task 3 fixture + the four Task 2
  fixture agents → `[]`).
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** Reachability: BFS from the first step over
  edges. **Step 4: Run** — PASS. **Step 5: Commit** "Claude Code flows: validation" (with the
  i18n server lines).

### Task 5: Scan the workspace

**Files:**
- Create: `src/agent_flow_studio/claude_code/scan.py`
- Test: `tests/test_cc_scan.py`

**Interfaces:**
- Consumes: `workspaces.current()`, its resolved roots (the `roots` dict the workspace already
  builds; extract a `Workspace.root_paths() -> dict[str, Path]` if none exists),
  `extensions.LOADED.names` + `extension_root(n)`, Tasks 2–4.
- Produces:
  - `@dataclass class CCFlowRef: name: str; root: str; skill_dir: Path; title: str; valid: bool; error: str | None; public: bool`
  - `scan() -> list[CCFlowRef]` — every `<root>/.claude/skills/*/SKILL.md` and
    `extensions/<n>/.claude/skills/*/SKILL.md` whose text contains `` ```yaml flow `` ; `root` =
    root name or `ext:<n>`; `public` = the folder is inside the studio's own repo (reuse
    `editor/api/common._in_public_repo`).
  - `load(name: str) -> LoadedFlow` with `LoadedFlow(ref, skill: Skill, agents: dict[str, CCAgent], layout: dict, problems: list[dict], stamp: str, read_only: bool)`;
    `stamp` = sha256 over the bytes of SKILL.md, `studio.json` and every agent file the flow names;
    `read_only` when the block does not read (then the flow and agents come from the last good
    load kept in memory per path; none → empty flow).
  - `last_good: dict[Path, tuple[CCFlow, dict]]` module cache.
  - Name clash: the same name twice, or a studio flow of that name without `moved_to` → both get
    `cc.name_taken`.
- [ ] **Step 1: Failing tests** — `test_scan_finds_flows_in_roots_and_extensions` (a temp workspace
  with two roots and one extension; ordinary skills without a block are not listed);
  `test_broken_block_keeps_last_good_view` (Review Focus 3: load, break the YAML, load → same
  steps, `read_only is True`, one problem `cc.block_yaml`);
  `test_same_name_twice_is_a_problem` (Review Focus 5);
  `test_stamp_changes_when_an_agent_file_changes`.
- [ ] **Step 2–5:** run FAIL → implement → run PASS → commit "Claude Code flows: scan and load".

### Task 6: The view the canvas draws

**Files:**
- Create: `src/agent_flow_studio/claude_code/view.py`
- Test: `tests/test_cc_view.py`

**Interfaces:**
- Consumes: `CCFlow`, `CCAgent`, `spec.FlowSpec`, `catalog._WORKSPACE`.
- Produces:
  - `NATIVE_TO_TOOL = {"Read":"workspace.read","Glob":"workspace.glob","Grep":"workspace.grep","Edit":"workspace.edit","Write":"workspace.write","Bash":"workspace.bash"}` (WebFetch/WebSearch kept only in side data).
  - `to_view(flow: CCFlow, agents: dict[str, CCAgent], layout: dict, name: str, description: str) -> tuple[dict, dict]` →
    `(spec, side)`: `spec` validates as `FlowSpec` with `execution: "graph"`, `start` = first
    step, agent steps → `agents[step_id] = {description, prompt: body, tools: mapped, model, max_runs, join}`,
    gates → `gates[step_id] = {kind, label: step_id or note's first line, message}`, edges →
    `{from, to, when, label: label or on}`, `layout` from `studio.json`.
    `side = {"steps": {id: {agent, reads, writes, shows, note, user, shadows_user, used_by: [flow names]}}, "edges": [{"on": …} per edge index], "inputs": {...CCInput}, "agents_extra_tools": {agent: ["WebFetch",…]}, "rules": rules_state}`.
  - `from_view(spec: dict, side: dict) -> tuple[CCFlow, dict[str, CCAgentEdit], dict]` —
    `(flow, agent edits for non-user agents only, layout)`.
- [ ] **Step 1: Failing tests** — `test_view_round_trip` (reference fixture: `from_view(*to_view(...))`
  gives an equal `CCFlow` and agents equal to the files); `test_view_is_a_valid_flowspec`;
  `test_user_agent_edits_are_dropped`.
- [ ] **Step 2–5:** FAIL → implement → PASS → commit "Claude Code flows: the editor view".

### Task 7: API router

**Files:**
- Create: `src/agent_flow_studio/editor/api/cc_flows.py`
- Modify: `src/agent_flow_studio/editor/server.py` (register after `flows_routes`)
- Modify: `src/agent_flow_studio/editor/api/flows.py` `list_all` (hide studio flows whose
  `flow.yaml` has `moved_to`)
- Modify: `src/agent_flow_studio/claude_sessions.py` (+ `open_terminal_prompt(cwd: str, prompt: str) -> None`, same terminals as `open_terminal`, runs `claude "<prompt>"` with the prompt quoted for PowerShell/sh)
- Modify: `tests/conftest.py` (list the new modules that read settings, if any)
- Test: `tests/test_cc_api.py`

**Interfaces:**
- Consumes: Tasks 3–6, `publish.check_public`, `common.person_only`.
- Produces (all JSON):
  - `GET /api/cc-flows` → `[{name, title, root, valid, error?, public, kind: "claude-code"}]`
  - `GET /api/cc-flows/{name}` → `{spec, side, problems, stamp, read_only, root, skill_path}`
  - `GET /api/cc-flows/{name}/stamp` → `{stamp}`
  - `POST /api/cc-flows/{name}/validate` body `{spec, side}` → `{problems}`
  - `PUT /api/cc-flows/{name}` (csrf) body `{spec, side, base: stamp, force?: bool}` → `{stamp}`;
    `409 {detail: "changed", disk: <GET body>}` when the disk stamp ≠ `base` and not `force`;
    `force` also needs `person_only`. Writes agent files, SKILL.md, `studio.json`; in a public
    root, `check_public` on each text first (422 `publish.private_terms`).
  - `POST /api/cc-flows/{name}/rules` (csrf) → puts the current rules text, returns `{stamp}`.
  - `GET /api/cc-flows/{name}/run-command?inputs=` → `{command, cwd}`;
    `POST /api/cc-flows/{name}/terminal` (csrf, person_only) body `{inputs}` → opens the terminal.
- [ ] **Step 1: Failing tests** — `test_list_get_save_round_trip`; `test_save_refused_when_disk_changed`
  (Review Focus 2: GET, change SKILL.md on disk, PUT with the old stamp → 409, file bytes equal
  the disk change); `test_force_needs_person`; `test_public_root_checks_private_terms`;
  `test_moved_studio_flow_is_hidden`; `test_terminal_route_never_runs_in_tests`
  (monkeypatch `open_terminal_prompt`, assert called with `/class-rules-creator species=ant`).
- [ ] **Step 2–5:** FAIL → implement → PASS → commit "Claude Code flows: API".

### Task 8: Move a studio flow to Claude Code

**Files:**
- Create: `src/agent_flow_studio/claude_code/move.py`
- Modify: `src/agent_flow_studio/editor/api/cc_flows.py` (+ two routes)
- Test: `tests/test_cc_move.py`

**Interfaces:**
- Consumes: `FlowSpec`, `compile.model_ref`, Tasks 2–3, 6.
- Produces:
  - `plan(spec: FlowSpec, prompts: dict[str, str], root: str) -> MovePlan` with
    `MovePlan(files: list[{path, kind: "agent"|"skill"|"studio", exists: bool}], flow: CCFlow, agents: list[CCAgent], lost: list[{code, msg, nodes}], when_from_if: list[{edge, if, when}])`.
  - Rules: agent name `<flow>-<agent>`; model = `model_ref` result if it is an alias in
    `CC_MODELS` or a known fixed id, else lost `cc.move_model`; tools `workspace.read|glob|grep|edit|write|bash` →
    native, `workspace.git` → `Bash`, `io.*` dropped; agent `inputs` → `reads`
    (`<name>.md`), `outputs` → `writes` (`<name>.md`, `<name>.json` for object/list types) with
    the types listed in `note`; gates human/stop → gate steps; `decision` gate → its outgoing
    edges move to the step before it with `when` = the `if` text in words (raw `if` shown in
    `when_from_if` for the person); an edge `if` of the form `<gate>.decision == "approve"` →
    `on: approve`, `!= "approve"` / `== "answer"` / `== "reject"` → `on: reply`;
    lost codes: `cc.move_connector`, `cc.move_action`, `cc.move_subflow`, `cc.move_mcp`,
    `cc.move_auto`, `cc.move_show_if`, `cc.move_retry`, `cc.move_context`, `cc.move_schedule`
    (schedules of that flow exist), `cc.move_orchestrator` (orchestrator flows move by edge order).
  - `apply(plan, flow_dir: Path) -> None` — refuses when any file `exists` (`cc.move_exists`),
    writes the files (rules included), then adds `moved_to: <root>/.claude/skills/<flow>` to the
    old `flow.yaml` (the only key added; the rest kept).
  - Routes: `POST /api/flows/{name}/to-claude-code` body `{root}` → the plan (nothing written);
    `POST /api/flows/{name}/to-claude-code/apply` (csrf, person_only) body `{root}` → `{name}`.
- [ ] **Step 1: Failing tests** — `test_move_plan_of_the_pipeline_fixture` (agents, tools mapped,
  nothing written); `test_gate_decision_ifs_become_on`; `test_lost_parts_are_listed` (a flow with
  a connector, an action node and `auto` → the three codes); `test_apply_refuses_existing_files`;
  `test_apply_marks_moved_to` (then `GET /api/flows` hides it and `GET /api/cc-flows` lists it).
- [ ] **Step 2–5:** FAIL → implement → PASS → commit "Move a studio flow to Claude Code".

### Task 9: Editor — open, save, watch and conflict

**Files:**
- Create: `editor/src/ccFlow.ts` (types `CCSide`, `CCLoaded`; `loadCC`, `saveCC`, `stampCC`;
  pure `ccDirtyConflict(localDirty: boolean, base: string, disk: string): "none"|"reload"|"ask"`)
- Create: `editor/src/CCConflict.tsx` (Modal: "Changed in Claude Code", diff of the owned parts
  with `diffLines.ts`, buttons "Discard my edits" (default focus) and "Keep mine and save over
  it" → `useDialog().confirm` naming what is lost → `PUT force`)
- Modify: `editor/src/types.ts` (flow list item `kind?: "studio" | "claude-code"`, `root?`)
- Modify: `editor/src/appParts/flowFiles.tsx` (load/save by kind; poll `stampCC` every 2000 ms
  while a CC flow is open and the tab is visible)
- Modify: `editor/src/App.tsx` (merge `/api/cc-flows` into the flow list; keep `side`, `stamp`,
  `read_only` in the doc state)
- Modify: `editor/src/i18n/{en,pt,es}.ts`
- Test: `editor/tests/ccFlow.test.ts`

**Interfaces:**
- Consumes: Task 7 routes.
- Produces: `EditorCtx.cc: {side: CCSide, stamp: string, readOnly: boolean} | null` (null for
  studio flows) — used by Tasks 10–11.
- [ ] **Step 1: Failing test** `ccDirtyConflict`: (false, a, a) → none; (false, a, b) → reload;
  (true, a, b) → ask.
- [ ] **Step 2: Run** `cd editor && npm test` — FAIL. **Step 3: Implement.** A 409 on Save opens
  `CCConflict` with the `disk` body. Read-only flows: the canvas is not editable, a banner says
  why with the problem text. **Step 4:** `npm run typecheck && npm test` — PASS.
- [ ] **Step 5: Commit** "Editor: open and save Claude Code flows; reload on disk changes".

### Task 10: Editor — what a Claude Code flow shows

**Files:**
- Create: `editor/src/inspectorPanels/CCStepSec.tsx` (a `Sec`: agent picker of the
  workspace's agents with "user" tag, `reads`/`writes`/`shows` lists, `note`; "used by n flows"
  and "shadows a user agent" lines; "Make a copy" for user agents)
- Modify: `editor/src/inspectorPanels/AgentPanel.tsx`, `GatePanel.tsx`, `FlowPanel.tsx`: when
  `cc` is set — tools picker over `CC_TOOLS` (sent by `/api/catalog` as `cc_tools`), model field
  limited to aliases + fixed ids (no providers), hide connectors/MCP/autonomy/context/retry/
  schedules/typed-IO sections; edge inspector gets an `on` select (none · approve · reply) out of
  human gates; FlowPanel shows inputs as `CCInput`, the rules state with "Update the rules" /
  "Add" (POST rules), and "Run in Claude Code" (copies the command; "Open a terminal" button).
- Modify: `editor/src/appParts/menus.tsx` (no "Run flow"/Run panel for CC flows; the top-bar run
  button becomes "Run in Claude Code"), `editor/src/Board.tsx` (card tag "Claude Code", ▶ = the
  same command copy), Palette (Add tiles: agent step, human gate, stop; nothing else).
- The flow assistant's chat tab is hidden for Claude Code flows in this project (the spec's
  "the assistants propose changes to the block" is deferred with the other assistant work).
- Modify: `editor/src/i18n/{en,pt,es}.ts`
- Test: `tests/e2e/test_cc_flows_e2e.py` (fixture: a workspace root with the reference flow +
  agents)
- [ ] **Step 1: Failing E2E** `test_open_edit_save_and_reload`: open the flow from the picker by
  its title; the canvas shows 9 nodes; change `build` `max_runs` to 5 and Save → the SKILL.md on
  disk has `max_runs: 5` and its free text unchanged; write SKILL.md on disk → within 3 s the
  canvas shows the change; edit a node, change the disk, Save → the conflict window, "Discard my
  edits" → the disk version shows.
- [ ] **Step 2: Run** `pytest tests/e2e/test_cc_flows_e2e.py -m e2e` — FAIL.
- [ ] **Step 3: Implement.** **Step 4:** `npm run typecheck && npm test && npm run build`, then the
  E2E — PASS; `pytest tests/e2e/test_layout_e2e.py` still PASS (bar width).
- [ ] **Step 5: Commit** "Editor: edit Claude Code flows".

### Task 11: Editor — "Move to Claude Code…"

**Files:**
- Create: `editor/src/MoveToCC.tsx` (Modal: root select when the workspace has several roots
  — none: the item is disabled with the reason; the plan: files to write, what is lost, the
  `if` → `when` table; "Move" (accent, person) → apply, then opens the new flow)
- Modify: `editor/src/appParts/menus.tsx` (Flow ▾ menu item, studio flows only, workspaces with
  roots only)
- Modify: `editor/src/i18n/{en,pt,es}.ts`
- Test: `tests/e2e/test_cc_flows_e2e.py::test_move_a_flow`
- [ ] **Step 1: Failing E2E** — on the `parallel` test flow in a workspace with one root: Flow ▾ →
  "Move to Claude Code…" → the plan lists `.claude/agents/parallel-<agent>.md` files → Move → the
  editor opens the Claude Code flow; the picker no longer lists the studio flow.
- [ ] **Step 2–5:** FAIL → implement → PASS → commit "Editor: move a flow to Claude Code".

### Task 12: Docs and the manual acceptance check

**Files:**
- Modify: `CLAUDE.md` (architecture: a "Claude Code flows" bullet naming `claude_code/` modules,
  the router, the owned parts, the 409 rule; inviolable rules 1/6/7 apply to the studio engine and
  sessions it starts, not to flows run by the person in Claude Code), `README.md` (one paragraph),
  `docs/guide.md` (how to move, edit and run; block format; comments in the block are not kept;
  the safety note), `STATUS.md` (state, next: the run viewer; one log line)
- Create: `docs/claude-code-flows-check.md` — the manual check with a real model:
  1. In `bugs-in-the-box`, replace `.claude/skills/class-rules-creator/SKILL.md` with the rules +
     block form (from the studio: open the flow, "Add" rules; the old prose goes in free text or
     notes).
  2. Run `claude` there; check `/class-rules-creator` is listed.
  3. Start it for `ant` on the existing `.work/class-rules/ant/` and check: it reads `state.md`
     and says where the work stands; it starts `class-rules-builder` with the files from the
     block; at `review_round` it shows the score, the subscores table and asks.
  4. While it runs, open the flow in the studio: the canvas matches; edit a `note`, save; Claude
     Code reads the new note at its next step.
- [ ] **Step 1:** write the docs. **Step 2:** `AFS_NO_EXTENSIONS=1 pytest tests`, `ruff check .`,
  `cd editor && npm run typecheck && npm test && npm run build`, `pytest tests/e2e` — all PASS.
- [ ] **Step 3: Commit** "Docs: Claude Code flows". The real-model check is run by the person
  afterwards (results noted in STATUS.md).
