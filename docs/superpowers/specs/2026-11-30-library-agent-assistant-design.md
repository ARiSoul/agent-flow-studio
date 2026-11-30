# Library agent assistant — design

Date: 2026-11-30 · Status: draft for approval

## Intent and the why
The person wants to **design reusable agents first**, in a generic form, and build flows from
them afterwards — using a library agent as it is, or with a few details that belong only to that
flow. Today the Agent library window offers "+ New" with two raw text boxes (the agent YAML and
the prompt) and no help. The flow chat can already propose a library agent
(`propose_library_agent`), but only from inside a flow, and the person's model of work is
"library first, flows later".

So: in the Agent library window, the person **describes the agent they want in a chat**, and an
assistant asks short questions, looks at what the studio has (tools, contracts, connectors,
models, existing library agents, skills), and **proposes** the agent. The proposal fills the
window's form; the person reviews it and presses Save. The assistant never saves.

## Goals
- Describe → questions → proposal → refine in the same conversation → Save, all in the Library
  window, with no flow open.
- Agents come out **generic and reusable**: what is specific to one use (a repository, a folder,
  a project key, a threshold) becomes a typed **input** of the agent with a clear description,
  not a hard-coded value in the prompt. Flows then link those inputs (`from`) and stay "same as
  the library".
- The assistant also helps **edit** an existing library agent (the one selected in the window,
  with its unsaved edits). A proposal that reuses the id of another agent is marked on its card
  ("Replaces <id>") and the assistant says so in its reply.
- Before writing a new agent, the assistant checks the library: if one already fits, it says so
  (and offers to start from it) instead of making a near-duplicate.

## Non-goals
- Adding the agent to a flow (that stays in the flow editor: palette or flow chat).
- Running or testing the agent from the Library window (possible later; agent-test runs need a
  flow today).
- A structured form instead of the YAML box (separate improvement).
- Changing the flow chat's `propose_library_agent`.

## Anti-goals (a failure even if it works)
- The assistant writes files, saves, moves or deletes library agents by itself.
- An agent with `autonomy: auto`, unapproved MCPs, secrets, company/client names or data, or
  connector names the person did not ask for (library agents are shared across flows and may be
  public).
- A proposal silently replaces the person's unsaved edits in the form.
- Long interviews: the assistant asks at most a few questions per turn and proposes early; the
  person refines by talking.

## Constraints (from CLAUDE.md, all still in force)
- Same safety net as the other assistants: no built-in tools, `dontAsk`, `setting_sources=[]`,
  a guard hook with a closed tool list; nothing is written by the model.
- Proposals are checked with `library.check` (what Save checks) before they are shown; library
  agents have no `from` and never `autonomy: auto`.
- "Built-in" location = public repository: the existing private-words check applies at Save.
- All UI text through `t()` in en/pt/es; server messages through `msg()` with server.pt/es lines.
- No native dialogs (`useDialog`); colours only via theme tokens; the `Modal` dirty guard.
- Backend files stay under ~500 lines; a new route goes in its router.
- Tests never touch the machine; E2E uses the `FakeModel`.

## Approaches
- **A. A chat inside the Library window (chosen).** Multi-turn conversation, questions, proposal
  fills the form, refine by talking. Helps the person think the agent through, which matters for
  agents meant to serve many flows. Costs more to build and more tokens per agent.
- **B. Describe once.** One text box, one call, a draft in the form; refine by hand or describe
  again. Cheaper, but a vague request gives a vague agent, and there is no place for the
  "make it generic" questions.
- C. Reuse the Board's workspace assistant with a library tool — rejected: it is not where the
  person works on agents, and it mixes workspace changes with library design.

The person picked **A**.

## The design (decided)
### Backend
- New module `src/agent_flow_studio/editor/lib_assistant.py` + prompt `lib_assistant.md`
  (English). Chat history key `@library` (per workspace through `scoped()`, like `@workspace`).
  Streams with `assistant.stream` (turn events, `MAX_TURNS`, `limit: true` → Continue).
- Tools (all read-only except the proposal, which only records it in memory):
  - `view_catalog` — built-in tools, contracts with fields, models/providers (reuse the flow
    assistant's helpers).
  - `view_connections` — connector names, kinds, access, actions (reuse `_connections_info`; no
    secrets).
  - `view_library` — list, or one agent in full (YAML + prompt).
  - No skills tool (call): workspace skills are already listed to every workspace agent at run
    time (`compile._context_extras`), and a library agent naming one workspace's skills would not
    be generic. `AgentSpec.skills` stays what it is (Claude Code skills); the assistant leaves it
    empty unless the person names one.
  - `propose_agent` — the same fields as `propose_library_agent` (id, title, description, prompt,
    tools, model, max_turns, skills, writes, inputs, outputs, icon, autonomy ∈ approve |
    approve_prod). **Base** (call): `base` ∈ `form` (default: the form text the route received,
    i.e. the open agent with its unsaved edits, or the last proposal once filled) · `library:<id>`
    · `none`; the given fields change that base, so a refinement sends only what changes. No
    location field: the **location is the form's** (sent by the route; `local` when no form is
    open) and the model cannot change it. Checked with `library.check` for that location, plus
    the private-words check (`publish`) when the location is Built-in, so a proposal that would
    fail at Save fails here; `library.check` stops at the first error, so a wrapper collects the
    problems it can (id, title, prompt, agent fields, private words) and returns them at once.
    On success the done event carries `proposals` (id, title, exists, notes, agent YAML text,
    prompt, location).
- The shared proposal logic of `propose_library_agent` moves to one helper used by both
  assistants (no copy of the checks).
- Route: `POST /api/assist/library` in the flows router (where `/api/assist` and
  `/api/assist/workspace` live), body: message, session id, lang, the selected agent id (if any),
  the form's current text (id, title, YAML, prompt, location) so the assistant sees unsaved edits.
- The prompt tells the model to: check the library first; ask at most 2–3 short questions when
  the purpose, the inputs or the outputs are unclear, else propose; turn use-specific values into
  inputs; keep the agent generic (no company names/data; connectors only if asked; tools the
  least that does the job, read-only unless the person asks for writes); cite evidence in the
  agent's prompt rules (CLAUDE.md rule 3); reply in the UI language.

### Editor
- The Library window gets an **Assistant** side panel (the existing `Chat` component with
  `flow="@library"`, as the Board does with `@workspace`), toggled by a button in the window head
  next to "+ New". When the window opens with an empty library, or after "+ New", the panel shows
  a first-message hint ("Describe the agent you want…").
- A proposal shows as a card in the chat ("Fill the form" + the id/title and notes). "Fill the
  form":
  - new id → opens a new form with the proposal (location from the form, default Local);
  - same id as the selected agent → replaces the form's fields;
  - id of another existing agent (call) → selects that agent and fills its form (Save then
    replaces it, as editing it would); the card says "Replaces <id>" before the click;
  - the "Discard your changes?" question comes first only when the form has **hand edits since
    the last fill** (call): the window keeps a snapshot of the last filled form, and a form equal
    to it counts as "no hand edits", so refining by talking never asks. The window's own dirty
    state (closing, switching agents) is unchanged: a filled, unsaved form is still dirty.
  The existing live check and Save do the rest. Nothing is saved by the card.
- History: the chat's Clear/History like the other chats (`/api/chats` with `@library`).
- i18n keys for every new text in en/pt/es; server message codes for new backend errors.

### Tests
- Unit: the proposal helper (generic checks, `auto` refused, `from` refused, existing id flagged,
  all problems at once), the tool list closed in the hook, the route with a fake model.
- E2E (`tests/e2e`, FakeModel): open Library → Assistant → describe → card → Fill the form →
  form shows the agent, Save enabled → Save → agent in the list; unsaved-edits question appears
  before a fill.

## Left to the builder
- Exact layout of the side panel in the Library window (width, collapse) within the existing
  `conns` modal; it must still fit at 1180 px.
- The wording of the prompt file and the hint texts.
- Whether the panel is open by default for a new agent (proposal: open on "+ New", closed when
  editing an existing agent).
