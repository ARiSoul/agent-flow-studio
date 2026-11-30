# Library Agent Assistant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A chat in the Agent library window where the person describes a reusable agent and an assistant proposes it; "Fill the form" puts the proposal in the window's form, the person saves it.

**Architecture:** A new backend assistant module (`lib_assistant.py`, same locked-down options and `assistant.stream` as the two existing assistants) with read tools and one `propose_agent` tool that checks the proposal with a shared helper (also used by the flow chat's `propose_library_agent`). A new route `POST /api/assist/library`. The editor reuses `Chat` with `flow="@library"` inside `LibraryManager` and adds a fill path with a "hand edits since the last fill" guard.

**Tech Stack:** Python 3.10+, FastAPI, claude-agent-sdk; React + TypeScript (Vite), Playwright E2E.

**Spec:** `docs/superpowers/specs/2026-11-30-library-agent-assistant-design.md`

## Global Constraints
- Repo text in English; all UI text through `t()` with keys in `editor/src/i18n/en.ts`, `pt.ts`, `es.ts` (same keys); new backend error codes via `msg()` with lines in `server.pt.ts` / `server.es.ts`.
- Assistant options: `tools=[]`, `permission_mode="dontAsk"`, `setting_sources=[]`, `hooks=make_hooks(make_guard(allowed))`, `disallowed_tools=[*DISALLOWED, *DELEGATION_TOOLS]`, `max_turns=MAX_TURNS` (60).
- The model never writes files; proposals are only returned in the `done` event.
- Proposed `autonomy` only `approve` | `approve_prod`; library inputs never have `from`.
- Location is the form's (`local` when no form is open); the model cannot change it. Built-in (`public`) proposals pass `publish.check_public`.
- No native dialogs (`useDialog`); colours only via `var(--…)` tokens; backend files ≤ ~500 lines.
- The person decides on commits: a "Commit" step runs only when the person has asked for it. If they have not, the step is skipped and the change stays uncommitted.
- Tests never touch the machine; core tests pass with `AFS_NO_EXTENSIONS=1 pytest tests`; `ruff check .` clean (line 100).

## Review Focus
1. The person types in the form, then presses "Fill the form": the discard question must appear; refining without typing must never ask. (Task 4 test `fill asks only after hand edits`.)
2. A proposal with several problems (bad id, `auto`, an input with `from`): all come back in one tool result. (Task 1 test.)
3. A proposal for the Built-in location that names a private term: refused in the tool, not only at Save. (Task 1 test.)
4. The proposed id is an existing agent that is not selected: the window switches to it and fills it; Save replaces it (overwrite), not "already exists". (Task 4 E2E.)
5. History of the library chat: `@library` accepted by `chats.py` and kept per workspace. (Task 2 test.)

---

### Task 1: Shared proposal helper

**Files:**
- Create: `src/agent_flow_studio/builder/library_proposal.py`
- Modify: `src/agent_flow_studio/editor/assistant.py` (`propose_library_agent` body uses the helper)
- Test: `tests/test_library_proposal.py`

**Interfaces:**
- Produces: `propose(agent_id: str, title: str, base: dict[str, Any], prompt: str, fields: dict[str, Any], location: str = "local") -> dict[str, Any]`. `fields` holds the keys given by the model among `description, tools, model, max_turns, skills, writes, inputs, outputs, icon, autonomy, prompt`; they replace the same keys of `base` (`prompt` replaces `prompt`). Returns either `{"ok": True, "proposal": {"id", "title", "exists", "notes", "agent" (dict), "agent_yaml" (str, same dump as `library.agent_yaml`), "prompt", "location"}}` or `{"ok": False, "problems": [str, ...]}`.
- Problems collected (not first-only): id regex (`library.AGENT_ID`), title (`_TITLE`), prompt length, `autonomy == "auto"`, any input with `from`, then `library.check(...)` (agent parse / id taken by core or extension), then for `location == "public"` `publish.check_public` on id+title+agent JSON+prompt (message names the terms). Run every check and list each failure; skip a check only when it needs an input that an earlier check found invalid (for example, `library.check` needs a valid id).

- [ ] **Step 1: Write the failing tests** in `tests/test_library_proposal.py`:
  - `test_a_good_proposal_is_returned_with_yaml`: `propose("code_reviewer", "Code reviewer", {}, "", {"description": "Reviews a diff.", "prompt": "Review.", "inputs": {"diff": {"type": "text", "description": "The diff"}}})` → `ok` is True, `proposal["exists"]` False, `"diff:" in proposal["agent_yaml"]`, `proposal["location"] == "local"`.
  - `test_all_problems_at_once`: id `"Bad Id"`, `autonomy: "auto"`, an input with `from: "x.y"` → `ok` False and `len(problems) >= 3`, one mentions `auto`, one mentions `from`.
  - `test_base_fields_are_kept`: base `{"description": "Old.", "tools": ["workspace.read"]}`, fields `{"description": "New."}` → proposal agent has `description == "New."` and `tools == ["workspace.read"]`.
  - `test_existing_local_agent_is_flagged`: save one with `library.save_local`, propose the same id → `exists` True.
  - `test_public_location_checks_private_terms(tmp_path, monkeypatch)`: chdir to `tmp_path`, write `private_terms.txt` with `acme`, propose with description `"Reviews acme code"` and `location="public"` → `ok` False, a problem contains `acme`.
- [ ] **Step 2: Run** `pytest tests/test_library_proposal.py -v` → FAIL (module missing).
- [ ] **Step 3: Implement `propose(...)`** in `library_proposal.py` (reuse `library.check`, `library.AGENT_ID`, `publish.check_public` / `PrivateTermsError`; the YAML dump is `yaml.safe_dump(c.spec.model_dump(mode="json", by_alias=True, exclude_defaults=True, exclude={"prompt", "prompt_file"}), allow_unicode=True, sort_keys=False, width=100)` — move that line out of `library.agent_yaml` into a `spec_yaml(spec)` helper in `library.py` and use it in both).
- [ ] **Step 4: Refactor** `assistant.propose_library_agent` to build `base`/`prompt` as today and call `propose(...)`; on `ok` keep `d.library_proposals[id] = proposal` (the flow chat's `LibraryCard` reads `agent`, `prompt`, `notes`, `exists`, `title`, `id` — unchanged keys); on failure return `err("; ".join(problems))`.
- [ ] **Step 5: Run** `pytest tests/test_library_proposal.py tests/test_assistant.py -v` → PASS.
- [ ] **Step 6: Commit** `git commit -m "Library proposals: one helper that returns all the problems at once"`.

### Task 2: Library assistant backend and route

**Files:**
- Create: `src/agent_flow_studio/editor/lib_assistant.py`, `src/agent_flow_studio/editor/lib_assistant.md`
- Modify: `src/agent_flow_studio/editor/api/flows.py` (route), `src/agent_flow_studio/editor/api/common.py` (body model), `src/agent_flow_studio/editor/chats.py` (`FLOW` regex accepts `@library`), `tests/conftest.py` only if the new module reads `settings` at import (it reads `settings.model` at call time — add it to the list anyway, as the others are)
- Test: `tests/test_lib_assistant.py`

**Interfaces:**
- Consumes: `library_proposal.propose` (Task 1); from `assistant`: `stream`, `with_command`, `normalize_lang`, `LANGS`, `_connections_info`, `_contract_fields`, `encode`; `library.list_agents`, `agent_data`, `agent_yaml`.
- Produces:
  - `SERVER = "library_builder"`, `CHAT_KEY = "@library"`, `MAX_TURNS = 60`.
  - `class Form(BaseModel)`: `id: str = ""`, `title: str = ""`, `agent_yaml: str = ""`, `prompt: str = ""`, `location: str = "local"`, `is_new: bool = True` (all with `max_length` like `LibraryBody`).
  - `class Proposals`: `__init__(self, form: Form | None)`; `.items: dict[str, dict]` (id → proposal from Task 1, last one wins per id); `.tools() -> list`.
  - Tools: `view_catalog` (same content as the flow assistant's), `view_connections` (`_connections_info()`), `view_library` (`{id?}`: no id → list of `{id, title, description, location}`; with id → `{agent_yaml, prompt, title, location}`), `view_form` (the form as received, or "no agent open"), `propose_agent` (schema = the flow tool's fields minus `from_agent`/`from_library`, plus `base: string` = `"form"` (default) | `"library:<id>"` | `"none"`). Base `form` = the received form's YAML (parsed; YAML errors → `err`) and prompt, else the last proposal of this chat message, else empty. `location` = form's `location` or `"local"`.
  - `READ_ONLY_TOOLS = {"view_catalog", "view_connections", "view_library", "view_form"}`.
  - `build_options(p: Proposals, session_id: str | None, lang: str | None) -> ClaudeAgentOptions` (Global Constraints values).
  - `async def chat(message: str, form: Form | None, session_id: str | None = None, lang: str | None = None, command: Any = None) -> AsyncIterator[dict]`: header `"[Agent library window: editing <id> (<location>)]"` or `"[Agent library window: no agent open]"`; `done` adds `{"library": list(p.items.values())}`.
  - Route `POST /api/assist/library` (csrf) body `LibAssistBody`: `message`, `session_id`, `lang`, `command`, `form: Form | None`; runs inside `workspaces.using(ws, env)` like `/api/assist/workspace`; NDJSON.
- Prompt `lib_assistant.md` (English) says, in this order: you design reusable library agents, never save (the person presses "Fill the form", then Save); look at `view_library` first and say when one already fits; ask at most 2–3 short questions only when purpose, inputs or outputs are unclear, else propose at once; values specific to one use become typed inputs with a description; keep agents generic (no company/client names or data, connectors only when the person asks, the fewest tools, read-only unless writes are asked for, autonomy `approve` or `approve_prod`, never `auto`); the agent's prompt asks it to cite evidence (file:line, request, record); refine with `propose_agent` sending only the fields that change; a proposed id equal to another existing agent replaces it — say so.

- [ ] **Step 1: Write the failing tests** in `tests/test_lib_assistant.py` (helper `call(p, name, **args)` like `tests/test_ws_assistant.py`):
  - `test_view_tools`: a saved local agent appears in `view_library` list; `view_library id=<it>` returns its `agent_yaml`; `view_form` with `Form(id="x", ...)` shows `x`; with `None` says no agent open.
  - `test_propose_from_the_form_sends_only_changes`: form with YAML `description: Old.\ntools: [workspace.read]\n` and prompt `P`; `propose_agent(id="x", title="X", description="New.")` → ok; `p.items["x"]["agent"]["tools"] == ["workspace.read"]`, `prompt == "P"`.
  - `test_second_proposal_builds_on_the_first` (no form): propose id `a` with description, then `propose_agent(id="a", outputs={...})` → item keeps the description and has the output.
  - `test_location_is_the_forms`: form `location="public"` + private term → error; the schema of `propose_agent` has no `location` property.
  - `test_auto_is_refused`: `autonomy="auto"` → error (schema enum also excludes it).
  - `test_options_are_locked_down`: like `tests/test_ws_assistant.py::test_options_are_locked_down`.
  - `test_endpoint_streams_with_the_form(monkeypatch)`: patch `lib_assistant.chat` with a fake that records `form` and yields a done event; POST with header `X-Flow-Editor: 1` → NDJSON line with `type == "done"`, recorded form id matches.
  - `test_library_chat_history_key`: `chats.save("@library", <id>, {...})` then `chats.list_("@library")` (use the real function names in `chats.py`) returns it.
- [ ] **Step 2: Run** `pytest tests/test_lib_assistant.py -v` → FAIL.
- [ ] **Step 3: Implement** `lib_assistant.py`, `lib_assistant.md`, `LibAssistBody`/`Form`, the route, the `chats.FLOW` regex `(?:…|@workspace|@library)`.
- [ ] **Step 4: Run** `pytest tests/test_lib_assistant.py tests/test_chats.py -v` and `ruff check .` → PASS / clean.
- [ ] **Step 5: Commit** `git commit -m "Library assistant: describe an agent, get a checked proposal (never saved)"`.

### Task 3: Chat in library mode

**Files:**
- Modify: `editor/src/Chat.tsx`, `editor/src/i18n/en.ts`, `pt.ts`, `es.ts`, `editor/src/css/` (the file that styles `.chat-lib`)

**Interfaces:**
- Produces in `Chat.tsx`: exported `type Proposal` gains optional `agent_yaml?: string; location?: string`; new prop `library?: LibraryChat` where
  `export type LibraryChat = { form: () => { id: string; title: string; agent_yaml: string; prompt: string; location: string; is_new: boolean } | null; onFill: (p: Proposal) => void; replaces: (id: string) => boolean }`.
  With `library` set: POST to `/api/assist/library` with `{...base, form: library.form()}`; intro text `lib.aIntro` and suggestions `lib.aSuggest1..3`; `LibraryCard` shows "Fill the form" (`lib.aFill`) instead of "Save to library", and its badge is `chat.libReplaces` when `library.replaces(p.id)` (else `chat.libNew`); after a fill the card shows `lib.aFilled`.
- New i18n keys (en/pt/es): `lib.assistant` ("Assistant"), `lib.assistantTitle`, `lib.aIntro` ("Describe the agent you want: what it does, what it gets and what it gives back. I check the library first and propose a generic agent; you review it in the form and press Save."), `lib.aSuggest1..3`, `lib.aFill` ("Fill the form"), `lib.aFilled` ("In the form — review it and press Save."), `lib.aHint` ("Describe the agent you want…").

- [ ] **Step 1: Implement** the prop and the card variant; keep the flow and workspace paths unchanged.
- [ ] **Step 2: Run** `cd editor && npx tsc --noEmit && npm test` → no errors, all pass.
- [ ] **Step 3: Commit** `git commit -m "Chat: a library mode whose cards fill the library form"`.

### Task 4: Assistant panel in the Library window, fill path, E2E, docs

**Files:**
- Modify: `editor/src/LibraryManager.tsx`, `editor/src/css/` (library window styles), i18n files, `editor/src/fill.ts` (new, pure), `editor/src/fill.test.ts` (new)
- Create: `tests/e2e/test_library_assistant_e2e.py`
- Modify docs: `CLAUDE.md` (architecture line for `lib_assistant.py` + the window panel), `docs/guide.md` (Agent library: the assistant), `STATUS.md` (state, next steps, log line)

**Interfaces:**
- Consumes: `LibraryChat`, `Proposal` (Task 3); route (Task 2).
- Produces in `fill.ts` (pure, tested with `npm test`):
  `export type FillPlan = { kind: "same" } | { kind: "new" } | { kind: "other"; id: string };`
  `export function fillPlan(proposalId: string, selected: string | null, libraryIds: string[]): FillPlan` — `same` when `proposalId === selected` (or the open new form has that id), `other` when it is another id in `libraryIds`, else `new`.
  `export function handEdited(form: unknown, lastFill: string | null, base: string): boolean` — true when `JSON.stringify(form)` differs from `lastFill ?? base`.
- `LibraryManager` behaviour:
  - Head: a toggle button `lib.assistant` (aria-pressed) next to "+ New"; the panel (the `Chat` with `flow="@library"`, `library` prop, `key` = workspace name) sits to the right of the form inside `.conns-body`; open by default after "+ New" or when the library is empty, closed when opening an existing agent; the window still fits at 1180 px (panel ≥ 300 px, the list shrinks first).
  - `lastFill` state = JSON of the form after the last fill (reset by `show`, Save and Revert).
  - `onFill(p)`: if `handEdited(form, lastFill, base)` → `await guard()` (the existing "Discard your changes?"); stop if refused. Then by `fillPlan`: `same` → replace `title/yaml/prompt` of the form; `new` → `setSel(null)` and a new form `{id: p.id, title: p.title, location: form?.location ?? "local", yaml: p.agent_yaml ?? "", prompt: p.prompt, isNew: true}` with `base` = the empty new form (so it is dirty); `other` → select that agent (`formOf(library agent)`, `base` = its saved form) and replace `title/yaml/prompt` with the proposal (Save then overwrites). Set `lastFill`, show `lib.aFilledMsg` in the footer message.
  - `replaces(id)` = `library.some(a => a.id === id) && id !== sel` or (`id === sel` and not new).

- [ ] **Step 1: Write the failing unit tests** in `editor/src/fill.test.ts`: `fillPlan("a","a",["a"])` → same; `fillPlan("b","a",["a","b"])` → other b; `fillPlan("c",null,["a"])` → new; `handEdited(f, JSON.stringify(f), "x")` → false; `handEdited({...f, prompt: "typed"}, JSON.stringify(f), "x")` → true; `handEdited(f, null, JSON.stringify(f))` → false.
- [ ] **Step 2: Run** `cd editor && npm test` → FAIL; **implement** `fill.ts`; run → PASS.
- [ ] **Step 3: Implement** the panel and the fill path in `LibraryManager.tsx`, the styles (tokens only), the i18n keys (`lib.aFilledMsg` and any new texts in all three files).
- [ ] **Step 4: Write the E2E test** `tests/e2e/test_library_assistant_e2e.py` (patch `lib_assistant.chat` in the `studio` app with a fake that yields a `text` event then a `done` with one proposal; English UI): open the Agent library window → press "Assistant" → type a description and send → the card shows → press "Fill the form" → the form's id field shows the proposed id and Save is enabled → press Save → the agent is in the list. Second test `fill asks only after hand edits`: after a fill, a second proposal fills without a dialog; type in the prompt box, a third fill shows "Discard your changes?". Third test: a proposal with an existing, not selected id → the window selects it and Save keeps "Saved to the library" (no "already exists").
- [ ] **Step 5: Run** `cd editor && npm run build`, then `AFS_E2E_REQUIRED=1 pytest tests/e2e/test_library_assistant_e2e.py -v` → PASS; then the full checks: `ruff check .`, `AFS_NO_EXTENSIONS=1 pytest tests`, `AFS_E2E_REQUIRED=1 pytest tests/e2e`, `cd editor && npx tsc --noEmit && npm test` → all pass.
- [ ] **Step 6: Review rounds.** Send the change to the three standing reviewers (DevOps, designer, end user). Each reviewer gets screenshots of the window at 1180 px, in light and dark themes, and the diff. Fix what they find, then repeat the rounds until all three give 10/10.
- [ ] **Step 7: Update** `CLAUDE.md`, `docs/guide.md`, `STATUS.md`.
- [ ] **Step 8: Commit** (only when the person asks) `git commit -m "Agent library window: an assistant that proposes agents and fills the form"`.
