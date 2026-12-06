# CLAUDE.md — Agent Flow Studio

## First of all: STATUS.md
This project is worked on from several machines and accounts (Claude Code memory is per account and
does not travel between them). **At the start of each session read `STATUS.md`**: it says where the
work stopped and what comes next. **At the end of each task update `STATUS.md`** (current state, next
steps and one line in the log) and propose commit and push, so the other machine can pick it up.
If `CLAUDE.local.md` exists (outside git), follow those local instructions too.

## Language
- **Everything in the repository is in English**: code, comments, docstrings, messages, logs,
  prompts, flows, tests, docs (`README.md`, `CLAUDE.md`, `STATUS.md`…), commit messages and PRs.
- **Chat with the user in Portuguese** (European Portuguese). Only the conversation is in Portuguese.
- The **editor UI is multilingual** (`pt`, `en`, `es`): every user-facing text in `editor/src` goes
  through `t("key")` with the strings in `editor/src/i18n/<lang>.ts`; `en.ts` is the reference and
  the other languages must have the same keys. A new language = a new file + an entry in
  `editor/src/i18n/index.tsx`. Backend messages (validation, errors) are in English, built with
  `msg(code, template, …)` from `messages.py`; each code has a line in
  `editor/src/i18n/server.<lang>.ts` (pt, es) so the editor shows it in the UI language.

## Editor themes
Colors only through CSS tokens (`var(--bg)`, `var(--accent)`, `var(--on-accent)`…) defined in
`editor/src/css/themes.css` — no hard-coded colors in components. `editor/src/styles.css` imports
the style files of `editor/src/css/` by area, in cascade order. Each theme is a
`[data-theme="<id>"]` block with the same tokens. A new theme = that block + an entry in `THEMES`
(`editor/src/theme.tsx`) + its id in `editor/public/theme-init.js` + `theme.<id>` in every i18n file.

No native browser dialogs (`alert`/`confirm`/`prompt`): use `useDialog()` from
`editor/src/Dialog.tsx` (`confirm` for yes/no, `form` for text input with validation). Only the
browser's own "leave page?" warning stays native.

## Goal
A studio to build, test and run **agent flows** (Claude Agent SDK, Python): flows in YAML, visual
editor (React Flow + FastAPI), chat-based build assistant, execution with trace, human approvals,
connectors (Azure, Azure DevOps, GitHub, APIs) and writes with controlled autonomy. See `README.md`.

## Inviolable rules
1. **Read-only by default.** Writing is only possible with write tools declared in the flow —
   `workspace.edit|write|bash` (inside the workspace) and `connections.http_write` (connectors with
   `access: write` assigned to the agent) — and follows the agent/flow **autonomy** (`approve` ·
   `approve_prod` · `auto`), enforced by `policy.py` in the hook. The orchestrator never writes.
   With no one to approve (CLI), writes that need approval are denied. Drafts live in `runs/<id>/`.
2. **Secrets** only in environment variables/`.env` or the system keyring (connectors, providers) — never in
   code, flows, `connections.yaml`, the UI or logs. In a flow, secrets are always `${VAR}`.
   OAuth tokens from a sign-in on a page live only in the keyring; errors never show them.
   Do not record PII or file contents in `runs/audit.jsonl`.
3. **Every conclusion has evidence**: each agent cites its source (file:line, request, record).
4. Internal tools follow the pattern in `src/agent_flow_studio/tools/` and are registered in
   `registry.py`; tools for a domain/company go into an **extension** (`extensions/<name>/`,
   outside git — see `extensions.py`).
5. **External MCPs** only enter a flow with `approved: true`, `read_only: true` and a closed list of
   tools (no wildcards). The hook enforces the list per flow and per subagent.
6. **`auto` autonomy** is only chosen by a person in the editor (the assistant only uses `approve` /
   `approve_prod`). Even in `auto`, the hook denies paths outside the workspace, force pushes or
   pushes to protected branches, and destructive commands; Bash is not a sandbox (so it is treated
   as a write).
7. Do not remove the guard hook, `dontAsk`, `setting_sources=[]` or the contract validation.
8. **Public repository:** nothing internal to companies/clients goes into git (code, flows, system
   names, data). That lives in `extensions/`, locally ignored `flows/` and `CLAUDE.local.md`.
   `flows/*` is ignored; public example flows are listed one by one in `.gitignore`. Flows, library
   agents and connector definitions can also live in `extensions/<name>/` (`flows/`, `agents/`,
   `connections.yaml`; `compile.flow_locations`, `library.agent_dirs`, `store.connection_files`).
   "Public" is an explicit location (`publish.py`): flows get a `!flows/<name>/` line in
   `.gitignore`, library agents go to the built-in library, connectors to
   `connections.public.yaml`; anything naming a word from `private_terms.txt` is refused.

## Architecture
- `builder/`: `spec.py` (flow format + validation), `catalog.py` (tools, contracts),
  `compile.py` (flow → `ClaudeAgentOptions`; the orchestrator's "Flow" section is generated from
  the graph), `templates.py` (flow templates: `templates/<id>/` with `template.yaml`, `flow.yaml`,
  `prompts/`; `{{param}}` filled in only inside YAML string values, after parsing). Templates are
  generic and public, start with autonomy `approve`, and company templates go in
  `extensions/<name>/templates/`. `library.py` (agent library: `agents/<id>/` with `agent.yaml` +
  `prompt.md`; core in `src/agent_flow_studio/agents/`, extensions in `extensions/<name>/agents/`,
  local in `agents/` outside git). Agents are **copied** into flows with an `origin`
  (`{agent, hash}`); `fingerprint` ignores flow-only fields (`from`, `join`, `max_runs`, icon) and
  the validation returns `origins` (changed here / newer in the library). Library agents have no
  `from` and never `autonomy: auto`.
- Typed data: `builder/types.py` (`IOType`, `check_value`; flow inputs may have `show_if` on the
  inputs before them, applied by `runner.prepare_inputs` and `/api/inputs/visible`), `builder/expr.py` (safe `if`
  expressions: `ast` with a whitelist, never `eval`), `tools/io.py` (MCP `io`: `get_inputs`,
  `set_output`, `read_file`; values in `runs/<id>/io/`; the hook checks that `agent` is the caller).
  Agents get the `io` tools implicitly from their inputs/outputs. `previous.<agent>.<output>`
  (in `from` and in expressions) = the outputs of the last finished run of the flow, saved by the
  runner in `runs/.previous/<flow>.json` (not after agent-test runs); `input` and `previous` are
  reserved node names. Gates: `human`, `stop` (optional `message` with `{expression}` parts,
  `expr.render`) and `decision` (no pause; `compile.decide_branch`: first outgoing edge whose
  `if` holds, else the one without `if`; `next_steps` gives `go_to` in orchestrator mode).
  Edges may have a `label`. `trace.py`: the short tool detail and error text in the run log.
  Action nodes: `AgentSpec.action` (`connector`, `name`, `params` with `{expression}` parts,
  `outputs` with `from`/`match`); graph mode only, read actions only (`compile.action_*`); the
  engine runs them with `connections.actions.run` (no session, no prompt; audited with names
  only) and saves the outputs with `io.store_output` (type checks).
- Execution per flow (`execution`): `orchestrator` (LLM, `compile_flow`) or `graph` (`engine.py`:
  one session per agent from `compile_agent`, guard with `fixed_agent`, parallel branches, joins,
  `if`/`when`, loops with `max_runs` — none for a loop out of a human gate; an agent that runs
  again gets `io.keep_earlier` (its last finished round — a resumed round never replaces it —, also as files `earlier/<agent>/<output>.md|json`
  that `read_file` reads in pieces of `io.PIECE`; `get_inputs` → `earlier` names long ones instead
  of giving them, `io.earlier_view`; `graph.runs_again` gives such agents `read_file`) and every
  person's reply of the run (`io.gate_replies`, `_gate_log.json`) in its message, `engine._again`,
  with its last round's questions whole (`engine._asked`; a gate answer by letter carries the
  option's words, `questions.optionsOf`/`withOptions`). Claude Code replaces a large tool result
  by a 2 KB preview and a file of the session: the hook lets an agent `Read` only its own session's
  `tool-results/` (`hooks._own_result`). A loop stopped
  at its limit says so in the end message and a `loop_limit` log line). Legacy flows (no `inputs`) keep the one `input` that is also
  the run id. The orchestrator is for short flows: `builder/convert.py` (`orchestrator_limit` =
  a validation warning above `ORCH_MAX_AGENTS` = 3; `graph_notes` = what works differently in
  graph mode; `to_graph` = `execution: graph` + clears go-on `when` texts like "finished", which
  the graph router would be asked about). `POST /api/flows/{name}/to-graph` plans it (nothing
  saved); the editor's Flow properties has "Convert to the graph engine…". New features are
  graph-only; orchestrator resume (old backlog 13) is not planned.
- Files of a run: `io.read_file` (text), `io.view_image`, `io.view_video` (`tools/media.py`: the
  format comes from the content and is forced on ffmpeg with only the file/pipe protocols; MCP
  image blocks). `compile.file_tools` gives them by the input's `accept`; `MAX_MESSAGE` raises
  the SDK's 1 MB message limit (an image over it ended the session). Large uploads are streamed:
  `editor/uploads.py` (`PUT /api/uploads`, `{name, upload}` in the run inputs).
- `tools/git.py`: `workspace.git`, read-only git (closed list of subcommands and options, no
  `-c`/`--output`/external diff, fsmonitor off). Writing with git stays in `workspace.bash`.
- `hooks.py` (guard + audit) and `policy.py` (writes, workspace, Bash, autonomy, approvals,
  delegation limit for step-by-step tests).
- `connections/`: profiles in `connections.yaml` (outside git) with optional `instructions` (how to
  use the system; `compile.py` adds them to the prompt of each agent with that connector, read or
  write; secret-like text is refused; they never widen access) and named `actions`
  (`connections/actions.py`: typed params, templates for path/query/body; `run_action` is given
  implicitly to agents whose connectors have actions; `policy.py` checks the action and its access;
  `actions_only` refuses http_get/http_write on that connector). **Website** connectors
  (`connections/web.py`, optional Playwright): the person signs in in a visible window (profile in
  `~/.agent-flow-studio/browser/<name>`), actions run declared `steps` headless, read actions
  block non-GET requests, navigation stays on the site; the model never clicks freely; `get_json`
  opens the site's JSON in the browser (system certificates) and keeps only the listed fields;
  `redact` masks phones/emails; session cookies are saved from the sign-in window
  (`session-state.json` in the profile) and restored before each action; `recorder.py` records
  a draft action while the person clicks in a visible window (typed values become `{params}`,
  passwords are skipped; the editor shows the draft and the person saves it). Also
  `keyring`/`${VAR}` secrets,
  `http_get` (read) and `http_write` (write, only with `access: write`); `oauth.py` = sign-in on
  a page (authorization code + PKCE, single-use `state`, callback `/api/oauth/callback`, tokens
  only in the keyring); managed identity in `client.py`. Provider presets are data
  (`OAUTH_PRESETS` in `model.py`), never code paths per provider.
- Module layout of the editor backend (split so no file grows past ~500 lines):
  `server.py` = the app (`create_app`: middleware, catalog, the runner and its queue clock, static
  files) + `editor/api/` routers, each a `register(app, ctx)` with its routes (`connectors`,
  `providers`, `flows`, `runs`, `workspaces`; shared bodies/helpers and `Ctx` in `api/common.py`).
  `runner.py` = the `Runner` (state, `start`, the event log) built from mixins in `editor/runs/`
  (`queue`, `history`, `control`, `execution`, `workspace_context`) plus `runs/model.py` (Run,
  statuses, inputs) and `runs/events.py` (saved events, run files); `runner.py` re-exports the
  public names (`__all__`). A new route goes in its router; a new runner method in its mixin.
  Modules that read `settings` are listed in `tests/conftest.py` (the runs-folder safety net).
- `editor/`: `server.py` (local API, 127.0.0.1, local Hosts, `X-Flow-Editor` header on writes;
  write approvals and gate decisions also need the browser's `Sec-Fetch-Site: same-origin`,
  `api/common.person_only`, and record `by: person` + `client` = the tab id `X-Flow-Tab` from
  `editor/src/tab.ts` and the browser; `policy.py` denies Bash that calls the studio's API and
  explains Git Bash paths `/g/...` to the file tools),
  `assistant.py` (chat: only changes an in-memory draft; `view_library`, `add_library_agent`,
  `update_from_library` copy library agents into the draft; `propose_library_agent` checks a new
  or edited library agent with `library.check` and the chat shows it with a "Save to library"
  button — the assistant never saves), `lib_assistant.py` (+ `lib_assistant.md`: the Agent
  library window's assistant, `POST /api/assist/library`, chat key `@library`; read tools
  `view_catalog`/`view_connections`/`view_library`/`view_form` and `propose_agent`, based on the
  form (unsaved edits) or its last proposal, so a refinement sends only what changes; the location
  is the form's; the done event carries `library` proposals; the window's "Fill the form"
  (`libFill.ts`: same/other/new agent, the discard question only after hand edits since the last
  fill, `changesOf` for "Replaces" cards) and the person saves). Both assistants check proposals
  with `builder/library_proposal.propose` (all problems at once; `auto` and `from` refused when
  given; private words for the built-in location). `library.check` also refuses secret-like text
  (`library.secret_like`), an unknown provider prefix and an icon name that is not in
  `spec.AGENT_ICONS` (the editor's icons, kept equal by `tests/test_icons.py`; an emoji is fine); typed definitions are read with
  `library.load_definition` (no YAML aliases). `commands.py` (saved assistant commands: message +
  instructions in `assistant_commands.yaml` outside git; `/api/assist` takes `command` and
  `with_command` puts its instructions before the message), `ws_assistant.py` (+ `ws_assistant.md`:
  the workspace assistant of the Board, `POST /api/assist/workspace`; read tools over the current
  workspace and `propose_workspace_change` / `propose_flow` / `propose_connector`, checked with
  `WorkspaceSpec`, `_validate` and `Connection` — never `auto`, MCPs unapproved, connectors
  read-only without secrets; the done event carries `proposals`, the editor's cards apply them;
  chat history key `@workspace`; `propose_flow` fills a short spec with `fill_defaults` and
  returns all problems as JSON with where they are, and refuses a flow with `warnings`).
  All three assistants also get `ws_files.file_tools()` (`list_files`, `search_files`,
  `read_file`): read-only over the current workspace's roots + its folder (`workspace`), or the
  studio folder (`studio`) in the studio workspace; path = `<folder>/<relative path>`, resolved
  and kept inside (links out refused); listings/searches skip only `.git` and
  `.claude/worktrees` (`ws_files.skipped`; still readable by path), a file is found once; `secret_file` names (`.env*` except
  examples, keys, credential files) refused; text masked with `claude_sessions.mask`; pieces of
  `PIECE`; the audit keeps only the length of a search query.
  **Runs and attachments.** `editor/run_reader.py` gives the flow assistant (its flow's runs and
  its subflows') and the Board assistant (every run of the workspace) `view_runs`, `view_run`
  (summary per step with errors; with `step` the step's log in pieces + outputs) and
  `view_run_file`, read-only and masked; the bodies' `run: {id, step}` adds `[Run attached: …]`
  (`assistant.run_header`) — the Run panel's / Board's "Ask the assistant" on a failed run or
  step sends it at once (`Chat` `ask`). `editor/chat_files.py` + `api/chat_files.py`: files
  attached to a message (`PUT /api/chats/{flow}/{id}/files`, `person_only`; type from the bytes:
  PNG/JPEG/GIF/WebP, PDF, UTF-8 text; 5 per message, 5 MB, PDF 10 MB) kept in
  `runs/chats/<flow>/<id>.files/`, removed with the chat; the bodies' `chat_id` + `files` become
  content blocks (`image`, `document`, masked text) in one streamed user message
  (`chat_files.user_turn`). `Chat.tsx`: 📎, paste, drop, chips, thumbnails in the history.
  `validation.unused_inputs` gives the `warnings` of a validation (a flow input no agent declares
  and the task does not name; editor: ⚠ in the Problems tab, not an error). Both assistants stream through
  `assistant.stream`: `turn` events (n of `MAX_TURNS` = 60) and, at the limit, a `done` with
  `limit: true` instead of an error (the editor offers Continue in the same session), `chats.py` (conversation history per
  flow in `runs/chats/<flow>/<id>.json`: the editor saves its items + session id after each reply;
  `/api/chats`), `runner.py` (full/step/until/agent runs,
  gates, live approvals, decisions in `runs/<id>/decisions.jsonl`; `ask` = ask an agent for more
  after a run; `past_runs`/`open_past` = open a saved run again from its `events.jsonl`; `run_from` (mode `from`: any step of a saved run, even done,
  via `prepare_resume(start_at=…)`, `given` = by-hand inputs) and `rename` (`run_meta.json`),
  `resume_plan`/`resume`
  (`GET /api/runs/<id>/resume-plan`, `POST …/resume`) go on with a graph run that ended in error or
  was stopped: the engine is rebuilt with the flow as it is now plus `_restore_engine` (saved
  events), then `GraphEngine.prepare_resume` keeps the done nodes and resets the failed/interrupted
  ones and everything after them (`forward_reach`); a finished node's `agent_done` carries `fp`
  (`CompiledGraph.fingerprint`) so nodes edited since are flagged, repeated unless `reuse_changed`), `yaml_io.py`, `validation.py`.
- Runs and the Run panel. One run goes at a time across the studio (one io/artifact registry).
  **Queue** (`Runner.enqueue/queue/unqueue/start_queued_now`, `/api/runs-queue`, saved in
  `runs/.queue.json`): a queued run starts when `holds()` is empty — no run goes, and no run of its
  workspace waits for the person (`waiting()` without gates older than `STALE_GATE` or dismissed in
  `run_meta.json`; a decision being changed holds any workspace). **Decisions are never refused**:
  decided while another run goes → status `decided` (an `end` event with the decision, restored by
  `open_past`), it goes on first when nothing runs; it can be changed (`hold` = the run waits up to
  `HOLD_FOR`, `supersedes` in decisions.jsonl). The server clock (`queue_clock`, lifespan, every
  `QUEUE_TICK`) calls `Runner.tick()` (restores the queue and decided runs once, then moves them).
  **Retry** (`FlowSpec.retry`, graph): a step whose session ends with a model API error
  (`engine.is_transient`, same regex as `TRANSIENT` in runSteps.ts) runs again after a doubling
  wait, never after a write that ran (`retry_skipped`); `retry_control` = now/cancel.
  **Pause** (graph, agent nodes): `Runner.pause(run, node?)` → `GraphEngine.pause` cancels the
  agent tasks, keeps the live session id (`live_sessions`, from the SDK messages), emits `paused`
  and ends the run `paused`; their waiting write approvals end unanswered. `continue_` runs the
  paused nodes with `resume=<session>` and `AFTER_PAUSE` (outputs kept, no new attempt; the
  delegate has `after_pause`); `_restore_engine` restores `engine.paused` after a restart.
  `pricing.py` (list prices) gives a live `est` on `usage` events. The run states are written once
  in `editor/tests/fixtures/run_status.json` (checked against `Status` and the UI texts); the
  shape of `waiting()` in `editor/tests/fixtures/waiting.json`. Editor: `RunPanel.tsx` (header,
  views, actions via `runActions.ts`), `RunSetup`, `RunAttention` (cards: writes, retry, decided,
  gate, change of decision; one `Card` shell whose left border is the tone: --human decide,
  --bad failed, --accent paused), `RunStepsView`, `RunLog` + `runLines.ts`, `RunHistory` (totals per
  period, Compare), `questions.ts` (answers under a gate output's questions in its `OutputViewer`, one `Q:/A:` comment), `runLines.openQuestions` (an agent's questions still waited on: none after its step ended, ran again or the run resumed), the attention cards render where the person reads (top, or after the steps/log: `attEnd`; following the log's end counts as down there; at the top `followHold` stops the log jumping to its end); the switch is Steps · Log · Results (`Results` only in its own view; `rp-to-results` ends Steps/Log; count = outputs + files), log times `runLines.logOffset` in a column sized by `timeWidth` and blank when equal to the line above, a step's lines folded to `STEP_LINES` + `keyLine`s with "Show all" / "Open in Log" (`LogView only`); the log's controls are one row (search · Filters ▾ · ⋯) with an inline filters panel and a chip per filter that is on; `Runner.ask` refreshes the step's options from the saved flow (`GraphEngine.refresh_agent`, `ASK_CHANGED` note), `RunResults`, `attention.ts` (one count of what waits for you), `runSteps.ts`,
  `runLink.ts` (`#flow=&run=&step=`), `useRunStream.ts`; pure parts tested with `npm test`.
- Reviewing runs. `changes.py`: a `snapshot` of each git root at the start (`start` event `git`:
  head, branch, files already dirty with a content hash — `hash-object` without `-w`, nothing
  written) and `changes` (files that differ since; a file dirty before only when the run changed it
  again); `GET /api/runs/{input}/changes`, editor `RunChanges.tsx` + `diffLines.ts`.
  `GET /api/runs/{input}/files` and `/file?path=` (only `files/`, `outputs/`, `inputs/`; type from
  the bytes; SVG as `image/svg+xml` only when it starts like one, with a CSP that runs and loads
  nothing; HTML as text; nosniff + sandbox CSP); `OutputViewer` shows images, videos, code, and
  moves through an output's files (`items`, ← →, zoom, new tab). `runFiles.ts`: `filesOf`,
  the gate order (`placeOf`/`orderGate`: questions · files · text, data folded), `splitFileNames`
  (run file names in Markdown become links: `FileLinksCtx` in `Markdown.tsx`, set by `RunPanel`).
  `tools/preview.py` (`preview.screenshot`, write_local; the hook checks `agent` like `io`): the
  workspace's `preview.url` (localhost only) headless, a PNG in `runs/<id>/files/<agent>/` and the
  console errors; the page stays on its origin. The editor CSP allows framing/connecting only
  `localhost`/`127.0.0.1` (the Preview tab, `RunPreview.tsx`).
- Claude Code. Agent sessions get the workspace as `cwd` (also without native tools) so
  `claude --resume` finds them; `claude_sessions.session_cwd/resume_command/open_terminal`,
  `GET …/steps/{node}/session`, `POST …/steps/{node}/terminal`. `studio_mcp.py`
  (`agent-flow-studio-mcp`, stdio, MCP 2 `MCPServer`) calls the local editor API: list_flows,
  flow_inputs, start_run (queues on 409), run_status, run_outputs, run_changes — never a tool that
  decides a gate or approves a write.
- `workspaces.py`: studio workspaces (`workspace.yaml`: roots, vars, environments with a `kind`;
  in a repo `<repo>/.agent-flow/` or in the studio `workspaces/<name>/`; registry
  `~/.agent-flow-studio/workspaces.json`). The current workspace/environment is a ContextVar
  (`current()`, `using()`); the editor sends it in the cookies `afs_ws`/`afs_env` (middleware in
  `server.py`), runs keep theirs for life, the CLI takes `--workspace`/`--env`. The studio's own
  workspace (`studio`) is today's behaviour. A workspace layers its `flows/`, `agents/` and
  `connections.yaml` over the studio ones (keyring keys `ws:<ws>/<conn>/<field>`); `{vars.x}`/
  `{roots.x}` are substituted when a flow loads (`substitute`; `if` keeps `vars.x` as names);
  the environment kind drives `approve_prod`. Machine state per workspace via `scoped()`
  (`runs/@<ws>/<id>`, chats, `.previous`, connector tests, browser profiles).
  `editor/copying.py`: `copy_plan`/`copy`/`duplicate` across workspaces (dependency check; secrets
  never in files, "same secrets" copies the keyring entry). Hand-off: flow input `source` hint,
  `Runner.flow_outputs`/`output_value`, `io/_handoff.json`. Subflow nodes (`AgentSpec.subflow`,
  graph only): `compile._check_subflows` (same workspace, graph, no human gates, no cycles, depth
  ≤ 3), `engine._subflow_node` (child `GraphEngine` with `nested=True` on `<run>--<node>`, the
  flow registered per run id in `io`/`artifacts`, shared approver, events tagged `sub`).
- `context.py`: the workspace context (`context.md` with one marked section per root + `notes`,
  `context.json` with the commit per root) in the workspace folder; `compile._context_section`
  adds it to every agent prompt of a workspace flow. **How much** is `FlowSpec.context` /
  `AgentSpec.context` (`none` · `index` default · `full`; old `use_context: false` = `none`) and
  `AgentSpec.context_roots` (default the flow's `workspace.root`, else all; `compile.context_scope`,
  unknown root = `compile.context_root_unknown`). `index` = `context.index_text` (one line per
  section: size, `###` headings; ≤ `MAX_INDEX`) plus the MCP `context` tools
  (`tools/context.py`: `read` by section/heading/offset, `search`; only the agent's sections, the
  hook checks `agent` like `io`, masked, counted per run → `agent_done.context_reads`; configured
  by `CompiledGraph.activate` with the workspace it was compiled in, released in `done`; not in the
  editor's Tools picker). `compile.prompt_parts` puts the context first (prompt cache), then the
  body, io, artifacts, connections, write, rules; `prompt_sizes` → the `delegate` event's
  `prompt` (chars per part, `context_full` in index mode), shown by `RunStepsView`.
  `compile._tool_use_text` (in the Writes section of agents with `workspace.*` tools): Read/Grep
  to read, Edit/Write to change, Bash only for builds/tests/git, one build after a set of
  changes. `runSteps.timeSplit` = a step's "Time:" row (model · each tool's time and calls ·
  waits for approval, taken out of the tools' `ms`, which include them).
  `context_sources.py`: **skills** (`<ws>/skills/<name>/SKILL.md` + each root's
  `.claude/skills`, off with `Root.skills: false`; listed by name/description in the prompt under a
  fixed "guidance, never permission" line; `context.skill` reads one, paths kept inside the skill
  and skills folder, symlinks out refused; the person creates/edits workspace skills in the
  editor, never an agent) and **sources** (`context.source`: an excerpt of a learned session/memory
  note a lesson points to, `[session <8>]`, only sources in `learned.json` of that root; `masked()`
  = secrets + emails/phones). The learning gives each reader a `ref`, deletes its `source` input
  after the read, and keeps `children` (step folders) and `transcripts` (their Claude Code
  sessions) in the draft, deleted on save/discard/failure/Stop (`_learn_steps` wraps
  `_learn_inner`). The context keeper
  is a flow built in code (`keeper_flow(root)`: one agent, read-only `workspace.*` tools on that
  root, typed outputs `section`/`summary`); `Runner.update_context` / `_context_steps` run it per
  root and the studio stores the section (the model never writes files). After a done full run,
  `FlowSpec.context_update` (`suggest` default · `always` = last system step in the same run ·
  `never`). `copying.move` = copy then remove the original (only the workspace's own items).
  A root's **history** (`<root>.history` section, ≤ `MAX_HISTORY`, last in the prompt) comes from
  past Claude Code sessions: `claude_sessions.py` lists/reads them with the SDK
  (`list_sessions`, `get_session_messages`; text only, reminders stripped, secrets masked; kinds
  person/studio/program — the studio tags its own sessions with `mark_ours`), and
  `Runner.learn_context` runs `context.reader_flow()` per source (no tools) then
  `historian_flow(root)` (read-only tools) and keeps a **draft** in `runs/@<ws>/.context/`; the
  person saves it (`apply_draft`, records the learned sources) or discards it.
- `schedules.py` + `editor/runs/scheduling.py` (`ScheduleMixin`) + `editor/api/schedules.py`:
  schedules (stage 1: `mode: studio`, runs while the studio is open). Stored per machine
  (`~/.agent-flow-studio/schedules/<ws>.yaml`, `AFS_SCHEDULES_DIR`; entries that do not validate
  are kept as they are, `broken`), never in flows; state per workspace in
  `runs/@<ws>/.schedules/state.json` (`checked` in memory, on disk every `SAVE_EVERY`; atomic).
  `When`: daily · weekly (days) · every N min/h · cron (`cron.py`, 5 fields, `*`-fields are
  "any" like cron; ≥ 5 min between runs; `due_between` counts up to `CRON_COUNT`); OS local time,
  `fold=0`. `Runner.tick`
  → `tick_schedules`: the newest due time within `GRACE` starts (`start`, or `enqueue` when
  `holds()`), older ones become `missed` (never run by themselves; Run once now / Skip); a run of
  the same schedule running, decided or queued → `skipped`. Inputs: fixed or the last done run of
  another flow (hand-off), or read with a connector's **read** action just before the run
  (`InputSource.connector/action/params/field/match`; `try_read`: `READ_TIMEOUT`, the pattern in
  its own 2 threads with `MATCH_TIMEOUT`, `risky_pattern` refused at save, `mask()` on error and
  field text; the read runs in a task, `_sched_reading` keeps the schedule busy; audit
  `schedule_input` with names only; `POST /api/schedules/test-read`); file inputs refused; `auto`
  flows and unknown envs refused
  (`check_schedule`, codes `schedule.*`). The start event carries `schedule` (summary, History
  `by=schedule|person`); the end of a scheduled run is kept (`_schedule_ended`, notice) until
  dismissed. `GET /api/schedules-attention` = missed · errors · skipping · ended;
  `schedText.needsYou` adds them to the "Needs you" count. `Runner.clock` is injectable (tests).
  `Schedule.desktop` → `notify.py` (Windows toast through a fixed PowerShell script with base64
  text; macOS/Linux tools; `AFS_NOTIFY_OFF=1` in tests): fixed texts, the same notice at most
  once an hour (`TOLD_AGAIN`); `POST /api/notify-test`. `schedText.describeCron` says common cron
  rules in words.
  **With the studio closed** (`mode: system`, Windows): `system_tasks.py` builds one Task Scheduler
  task per schedule (XML: triggers per rule, cron → ≤ 48 calendar triggers or refused;
  InteractiveToken, LeastPrivilege, IgnoreNew, no StartWhenAvailable; no `<Author>` — Windows
  refuses it with a Description), registers it with `schtasks /Create /XML` only when the PUT has
  `register: true` (the UI's "Review before saving"), removes it when paused / back to studio /
  deleted, and compares a `signature` (triggers, command, folder, principal, settings) for
  `status` (registered · missing · changed · unavailable; cached a minute in `_task_seen`; a
  missing one is an attention item). `AFS_SYSTEM_TASKS_OFF=1` and a replaceable `_schtasks` keep
  tests off the machine. The task runs `scheduled.py`: hands the run to the open studio
  (`studio.json` from the editor's main; `run-now` with `how: system`) or runs it headless
  (`Runner.headless`: writes needing approval denied; a lock `headless.lock` with a token, which
  also holds the studio: `holds()` / `start()`); every failure lands in `state.last` and
  `.schedules/<id>.log`. The studio never fires a system schedule; `_tick_system` counts missed
  times `SYSTEM_GRACE` after the task's last `checked`. **Pre-approved message**:
  `Schedule.notice_action` (connector action + texts with {flow} {title} {status} {run} {when}
  {link}); `approval` = HMAC (key in the keyring) over the message, schedule, workspace and the
  action's definition; the API never returns it and sets it only with `approve_notice: true`;
  `_send_notice` checks it, audits names only, masks errors. Toasts: `notify.TEXTS` per
  `Schedule.lang`, a click opens `http://127.0.0.1:<port>/#flow=…` (local links only).
  Editor: `Schedules.tsx` (window, `ScheduleLine`, `useSchedules`, `openSchedules` event),
  `ScheduleCards.tsx` (Run panel cards for this flow, Board rows, notices), `schedText.ts` (words,
  one time format). E2E: `tests/e2e/test_schedules_e2e.py` (fake clock via `STATE["runner"]`,
  `QUEUE_TICK` 0.2 s).
- `providers.py`: model providers as data (`providers.yaml` outside git +
  `extensions/<name>/providers.yaml`; kinds `anthropic`·`bedrock`·`vertex`·`foundry`·`gateway`).
  A model `<provider>/<model>` → `compile` sets the session `env` (`session_env`: the CLI's own
  switches or `ANTHROPIC_BASE_URL` + token; always blanks the other Anthropic keys/switches);
  keys only `${VAR}`/`keyring`, read only when a session starts (validation never reads them).
  An unknown provider prefix is a validation error. Orchestrator flows: one provider for all
  agents. Gateway sessions have `cost: None` (`CompiledGraph.unpriced`, `CompiledFlow.priced`).
  API `/api/providers` (GET, PUT/DELETE `{name}`, PUT `{name}/key` = keyring value or env name,
  POST `{name}/test` = `GET /v1/models`, nothing generated); editor `Providers.tsx`, opened from
  every model field (`openProviders`); the assistant's `view_catalog` lists the providers.
- **Model chain** (`compile.model_ref(spec, agent) -> (ref, source)`): agent → flow → workspace
  (`WorkspaceSpec.model`) → studio (`studio_settings.py`: `~/.agent-flow-studio/settings.yaml`,
  `AFS_SETTINGS_FILE`; `GET/PUT /api/studio-settings`, editor `StudioWindow.tsx` from View) →
  `AFS_MODEL` → the CLI default. `/api/catalog` gives `default_model`/`default_from` and
  `cli_models` (`cli_models.py`: the CLI's initialize answer — `default` and each alias with its
  `resolvedModel`, other ids with their names — asked once in the server's lifespan with
  `setting_sources=[]`, no model call; cached in `~/.agent-flow-studio/cli_models.json`,
  `AFS_CLI_MODELS_FILE`; never the account; `AFS_CLI_MODELS_OFF=1` in tests, set at import in
  `tests/conftest.py`). Editor `modelSource.ts` names the exact model on every level
  ("sonnet → claude-sonnet-5-5 (from the flow)", "claude-opus-5-5 (from Claude Code)"; section
  headers the short `modelBrief`, "claude-opus-5-5 · Claude Code"). Every level's model field is
  `ModelField.tsx` (a row of its own; an `inherit` row saying what it inherits, marked when the
  field is empty; "Not set: uses …" under an empty field); options are labelled with their model
  ("→ id" for an alias) or name, and the fixed ids are sorted by family, newest first
  (`cli_models.fixed_ids`). `CompiledGraph.fingerprint` hashes an inherited
  model. Library and assistant models stay their own. The aliases are `catalog.MODELS` (the
  CLI's: `fable`, `opus`, `sonnet`, `haiku`, plus `inherit` = unset on any level). Model and
  flow-name fields use `ComboInput.tsx` (every option when opened, filtered only after typing),
  never a native `<datalist>`.
- **Skills** (`skills.py`): the machine's skills — `~/.claude/skills` (`~/name`), enabled CLI
  plugins (`installed_plugins.json`) and desktop-app plugins (`%LOCALAPPDATA%/Claude-Data/*/rpm/**/
  plugin_*`, newest copy; undocumented, Refresh reports a missing folder), each plugin only with
  the skills its plugin.json/marketplace.json declare (`plugin:name`) — cached in
  `~/.agent-flow-studio/skills.json` (`AFS_SKILLS_CACHE`, `AFS_CLAUDE_HOME`, `AFS_CLAUDE_APP_DATA`),
  plus the workspace's and roots' (`context_sources.list_skills`). All on by default; off lists
  `skills_off` on the studio (studio workspace only) or workspace, flow and agent; off above = off
  below (`skills.agent_skills`). The prompt's "## Skills" lists name + 120 chars
  (`skills.index`); `context.skill` / `context.skill_search` read and search the agent's list
  (`configure_skills` per run). Never loaded through the SDK's `skills`/`plugins` (they set
  `setting_sources` or load hooks: rule 7). `/api/skills`, `/api/skills/refresh`
  (`editor/api/skills.py`); editor `SkillsList.tsx` (one list for every level; turning one on
  under an off parent asks `skillsState.alsoOn`), `useSkills.ts`, `SkillsRefresh.tsx`,
  `inspectorPanels/SkillsSec.tsx`. Old `AgentSpec.skills` = warning `validate.skills_old`.
  Frontmatter is YAML without aliases (`claude_sessions._frontmatter`).
- **Questions** (`tools/ask.py`, MCP `io`): `ask_person` (only what only a person knows) and
  `note_assumption` (a decision + evidence, `io/_assumptions.jsonl`), given to every model agent
  except the studio's own flows (`compile._system_flow`); prompt part "## Questions". The guard
  hook waits for the answer (`policy.ask` → the run's `Asker`; a tool call has a time limit, a hook
  wait none) and passes it as `updatedInput.answer`; no asker → `NOBODY`, "let the agent decide" →
  `DECIDE`. Runner `editor/runs/questions.py`: events `question`/`answer` (`by` person · agent ·
  nobody)/`assumption`, `waiting()` kind `question`, pause/stop cancel, headless answers nobody;
  `POST /api/runs/{id}/questions/{qid}` (`person_only`; Bash to it is denied). Editor: the
  RunAttention card, `runLines` lines, Results "Decided by the agents" (`runLines.agentDecisions`).
  E2E: `tests/e2e/test_questions_e2e.py`, `test_inherit_e2e.py` (`FakeModel.asks`).
- **Claude Code flows** (`claude_code/`; design in `docs/superpowers/specs/2026-12-06-claude-code-flows-design.md`):
  a flow moved with "Move to Claude Code" lives as `<root>/.claude/agents/<agent>.md` + `<root>/.claude/skills/<flow>/SKILL.md`
  (+ `studio.json` for positions); Claude Code runs it and is the source of truth, the studio is a view/editor, one
  direction. `doc.py` parses/renders a SKILL.md byte-preserving; the studio owns only the frontmatter `name`/`description`,
  the marked rules section (`rules.py` + `rules.md`, `studio:rules vN`, never updated by itself) and the one ```` ```yaml flow ````
  block (`block.py`; a save that changes the flow re-writes the whole block, so comments inside it are lost; an unchanged flow
  keeps the block's bytes; input names `[A-Za-z_]\w*`); `agents.py` reads/writes agent files;
  `check.py` validates; `scan.py` lists flows of the roots (+ `extensions/*/.claude`), user agents (`~/.claude/agents`,
  read-only, "Make a copy"), name clashes and public-repo roots (`private_terms.txt`); `view.py` = `to_view`/`from_view`
  (the editor's flow shape); `move.py` = plan/apply with rollback, marks the old `flow.yaml` `moved_to` (never live:
  `/api/board` skips it, `load_flow`/`load_graph` refuse it with `cc.moved_run` unless `allow_moved` (open a saved run), subflows
  `compile.subflow_moved`, its schedules stop and show a `kind: moved` attention item). API: `editor/api/cc_flows.py`
  (list/get/stamp/validate/PUT/rules/run-command/terminal) and `cc_move.py` (`/api/flows/{name}/to-claude-code[/apply]`). A PUT
  carries the base stamp + per-agent hashes (its reply: the written agents' hashes and fields, `ccMergeAgents`): a file changed on disk since → 409 with the disk version; only `force` ("Keep mine",
  `person_only`) overwrites. Editor: `ccFlow.ts`, `appParts/ccFiles.tsx` (load/save/poll every 2 s), `CCConflict.tsx`,
  `CCPanels.tsx`, `inspectorPanels/CCStepSec.tsx`, `ccEdit.ts`, `MoveToCC.tsx`, `ccMove.ts`; the Run panel and chat are hidden for
  these flows ("Run in Claude Code" copies `/<flow>`). Only workspaces with roots. Rules 1, 6 and 7 apply to the studio engine and
  the sessions it starts, not to a flow the person runs in Claude Code (safety = their Claude Code permissions + the conducting
  rules; no generated settings or hooks; approvals/autonomy do not travel). Manual check: `docs/claude-code-flows-check.md`.
- `extensions.py`: loads `extensions/<name>/` (TOOL_GROUPS, CONTRACTS, REPORTS).
- Frontend in `editor/` (Vite + React + @xyflow/react, i18n in `editor/src/i18n/`) → build in
  `src/agent_flow_studio/editor/static/`. `App.tsx` is the Editor (state, canvas handlers, layout)
  with its parts as hooks in `editor/src/appParts/` (`graph`: canvas nodes/links from the flow;
  `nodeActions`, `libraryActions`, `menus`, `flowFiles`, `canvasHandlers`, `shortcuts`; pure helpers in
  `layoutHelpers.ts`: first view, click placement, links, placeholder warning); each hook takes a `Pick<EditorCtx, …>`
  (`appParts/shared.tsx`) of exactly what it uses. `Inspector.tsx` picks the panel; the panels
  are in `editor/src/inspectorPanels/` (`AgentPanel`, `GatePanel`, `FlowPanel`, `shared`). The
  Connectors window's parts are in `editor/src/connParts/` (`model`, `AuthFields`, `Section`); the Run
  panel's self-contained parts in `RunPanelParts.tsx`. Folder
  names never equal a file name in another case (`App.tsx` vs `app/` look alike on Windows).
  Editor layout (reviewed by a design critic, a DevOps engineer and an end user to 10/10):
  the top bar is one row down to 1180 px and never wraps — context on the left (workspace + env
  pill, Board | Flow editor, Flow select with a dirty dot, "Flow ▾" menu: location, duplicate,
  copy/move, delete; location chip; status button with `data-status` pending/ok/warn/bad), work on
  the right (New, Undo/Redo group, Save/✓ Saved, "Run flow" = `.btn-run` with the run state
  reported by `RunPanel.onRunState`, Connectors + Providers or one "Connections ▾" menu below
  1320 px, "View" popover `appParts/Prefs.tsx` with language, theme, node style and panels). No
  bare unique icon in the bar. Arrange/Data links float on the canvas (`.canvas-tools`).
  Arrange ▾ = `FlowSpec.arrange` (`vertical` default · `horizontal` · `rows`; `model.autoLayout`,
  `inRows` cuts a left-to-right layout between columns at the visible width); the nodes' step
  handles follow it through `ArrangeCtx` (`arrange.ts`, `StepHandle`). The
  bottom panel is collapsed to its tab bar by default (`hide-bottom`), opened by its tabs, the
  status button or a Save with errors. The sidebar is `appParts/Palette.tsx` (Add tiles,
  library, tools; collapsible). The first view is computed from the flow's layout (no React Flow
  `fitView`): zoom 0.8–1, down to 0.65 to show a slightly wide flow whole, else the start at the
  top. "Start a run" buttons share `.btn-run`; accent primary is for committing (Save, Approve).
  E2E: `tests/e2e/test_layout_e2e.py` (1180 px bar, the 5 themes, a 40-agent flow's timing).
  The Board (`Board.tsx`, reviewed the same way): one card per flow (the editor's node look, Open,
  ▶ Run, ⋯; the last run in words with its tone; a broken flow says why, "Fix in editor"); links
  attach to the rows (`in:`/`out:` handles, `sub` at the head), custom token-colored markers;
  `layout()` = dagre on linked flows (rows top-aligned) + a "Not linked" grid row; `clearOf` keeps
  hand-moved cards (`afs.board.<ws>`) uncovered; the first view is computed (no `fitView`). The
  side panel: Overview (Needs attention: waiting → failed → broken; Other recent runs), Settings &
  context, Assistant. `envKind.tsx` (`useProd`): every "start a run" button says "Run in prod" in
  a prod environment (`.btn-run.prod`). E2E: `tests/e2e/test_board_e2e.py` (`game` fixture).
  `/api/board` scans the runs once (`Runner.past_by_flow`); a 40-flow board is timed in E2E.
  Windows use one shell, `Modal.tsx` (role=dialog, focus in/out and trapped, Escape on the page
  unless a dialog or menu is on top, `dirty` → "Discard your changes?" via `useModalGuard`, also
  for switching the item in a list; a live region; the editor's own shortcuts are off while a
  `.modal-shell` is open). Connectors (`Connections.tsx`): list with state and access tags, "+ New
  connector…" type picker (`conn.type.*`), a status card first (secret by keyring value or env
  name, sign-in, ▶ Test connection — off without a secret or with unsaved edits), rare settings in
  `<details>` remembered per type, footer Save · Revert · ⋯. Agent library: Built-in/Local/
  Workspace/Extension (`libLocLabel`), `POST /api/agents/check` while typing, Save in place then
  move. History: plain causes (`plainCause`), `unpriced` runs counted ("n runs not priced").
  E2E: `tests/e2e/test_windows_e2e.py`.
  Building a flow (reviewed the same way): New flow is a window of start cards (`NewFlow.tsx`:
  Describe it to the assistant → a blank flow + the goal as the chat's first message; Blank = one
  step `step_1` with output `result`, texts in the UI language; the templates, incl. `watch-value`).
  `BuildGuide.tsx` ("Get started", only on flows made with New, `afs.guide.<flow>`): steps from
  the flow and its validation, every model step, "Pass data…", hides after a finished run. A tile
  click adds under the selected step (`freeSpot`) and links it (in between plain successors; after
  a human gate on "approve"). Problems show as `.node-issue` badges (`spec.unreachable` is one
  message per step). Flows with typed inputs show a "Run inputs" card (`@inputs`, `inputsBox`).
  Run form: "Save and run", Start off with problems. Settings panels (properties of flow/agent/gate, workspace settings, the Run tab) are all
  in sections: `Section.tsx` (`Sec`: a `<details>` card with a banner header (a text state breaks only between its " · " parts), remembered in
  `afs.insp.<id>`, closed by default; `SearchScope`: the search on top (sticky, with the node's head),
  filters the sections' items by every word with `sectionSearch.ts`, opens them only for the
  search, marks words with the CSS Custom Highlight API, never changes React's DOM; `reveal(el)`
  opens the folds around an element before a link jumps to it). E2E: `tests/e2e/test_sections_e2e.py`.
  E2E: `tests/e2e/test_build_e2e.py`.

## Conventions
- Python ≥ 3.10, typing, `ruff` (line 100). Flow prompts in `flows/<flow>/prompts/*.md`.
- Tools return `ok(...)`/`err(...)` from `tools/common.py`.
- Core tests use the generic flow `tests/fixtures/flows/pipeline` and must pass without extensions
  (`AFS_NO_EXTENSIONS=1 pytest tests`). Extension tests live in `extensions/<name>/tests`.
- Tests never touch the machine: `tests/conftest.py` gives every test temporary connectors
  (local and public), providers, workspaces, agent library, commands and Claude config, and an
  in-memory keyring.

## SDK (verified against claude-agent-sdk 0.2.185 / CLI 2.1.328)
Every session goes through `sdk_session.query`: a system prompt over `INLINE_MAX` (8,000 chars)
goes to `runs/.prompts/<hash>.md` as `--system-prompt-file` (the SDK puts a text prompt on the
command line, and Windows refuses lines over 32,767 chars with WinError 206, which the SDK
reports as "Claude Code not found"). The skills index shows 60 chars per description.
Delegation: the `Agent` tool (`Task` is an alias). `@tool` returns `{"content": [...], "is_error"?}`.
Subagents accept MCP tools by their full name `mcp__server__tool`.

## Commands
- `pytest` · `AFS_NO_EXTENSIONS=1 pytest tests` · `ruff check .`
- CI: `.github/workflows/ci.yml` (push to main, pull requests): ruff + core tests on Linux
  (Python 3.10, 3.13) and Windows (3.12), editor typecheck + `npm test` + build. Tests never
  need a real model, secrets or extensions; a test that needs git, ffmpeg or Playwright skips
  when it is missing. Job `e2e`: builds the editor, installs Playwright's Chromium and runs
  `tests/e2e` with `AFS_E2E_REQUIRED=1` (missing browser/build = failure, not a skip).
- E2E (`tests/e2e`, marker `e2e`): the real API in a uvicorn thread on a free port + the built
  editor in headless Chromium (Playwright sync API; the browser fixture is module-scoped — its
  event loop must not outlive the module), a `FakeModel` as the SDK `query`, English UI via
  localStorage; each test starts on the loaded `parallel` flow. Writes go through the real guard
  hook (`FakeModel.writes`: the hook from the session options decides, the file is written only
  when it lets the call through), on the `dev` test flow (workspace `tmp_path/repo`). Find
  elements by role and accessible name (as a person would); a change to the main paths of the UI
  (run, gate, pause, stop, writes, providers) updates these tests.
- Website connectors: `pip install -e ".[web]"` (Playwright; uses the installed Edge/Chrome)
- `agent-flow-studio <input> --flow <flow> [--resume <session_id>] [--workspace <ws>] [--env <env>]`
- `agent-flow-studio-flows list|validate <flow>|show <flow>|catalog|templates|agents`
- `agent-flow-studio-flows new <flow> --template <id> --set <param>=<value>`
- `agent-flow-studio-editor [--port 8765] [--flows <folder>]` · frontend: `cd editor && npm run build`
