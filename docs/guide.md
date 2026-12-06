# User guide

The full reference of Agent Flow Studio: concepts, the editor, connectors, workspaces, templates,
the agent library, writes and providers. For a short overview, read the [README](../README.md).
For everyday commands, read [operations.md](../operations.md).

## Concepts
- **Flow** (`flows/<name>/flow.yaml` + `prompts/*.md`): a graph of **agents** (with a prompt,
  tools, model, skills), **gates** (human approval, stop or decision) and **links** with
  conditions. A **decision** (a diamond on the canvas) does not pause: it follows the first branch
  whose `if` holds, in order, and a branch without `if` means "otherwise"; branches can have a
  label ("yes", "no"). A **stop** can show a **message** with `{expression}` parts filled in from
  the values, e.g. `You have {checker.count - previous.checker.count} new users`.
- **Typed data**: the flow declares its **inputs** (text, markdown, number, integer, boolean,
  date, datetime, url, path, file, choice, json — with required, default, min/max, pattern,
  options, accept, contract, multiple); the Run panel shows them as a form. Each agent declares
  **inputs** (`from: input.<x>`, `from: <agent>.<output>` or `from: previous.<agent>.<output>`,
  the same output in the last finished run of the flow — empty on the first run) and typed
  **outputs**, which the
  studio checks when the agent saves them (`io.set_output`): the output of one agent is the input
  of the next. Values live in `runs/<run id>/io/`; the run id is separate from the inputs.
- **Execution** (per flow): `orchestrator` — an LLM orchestrator receives the graph as
  instructions and delegates to the agents (as before); `graph` — the studio runs the graph
  itself: each agent is its own session, independent branches run **in parallel** (up to
  `max_parallel`), a node with several incoming links waits for all of them (`join: any` waits
  for the first), skipped branches propagate, and loops stop at `max_runs`. The orchestrator is
  for **short flows** (up to 3 agents; a longer one gets a warning): resume, run from a step,
  retry, pause, action and subflow nodes and a provider per agent are graph-only. **Convert to
  the graph engine…** (Flow properties) shows first what works differently — agents that got
  context only from the orchestrator's words and need typed inputs/outputs, conditions in words —
  and then changes the draft (you save it; Undo goes back).
- **Conditions** on links: `if` — an expression on the inputs and outputs, evaluated by the studio
  without an LLM (`triage.severity == "high"`, `tests.failed > 0`, `len(scan.items) > 0`,
  `approve.decision == "approve"`, `counter.count > previous.counter.count`); `when` — text,
  decided by the orchestrator (or by a small
  router call in graph mode). Both on one link: both must hold.
- **Action nodes** (graph mode): an agent with `action:` instead of a prompt. The studio runs
  that read action of a connector itself — no model, no cost, the same result every time — and
  saves the values of its result as the node's typed outputs: `params` are texts with
  `{expression}` parts, and each output can say where it comes from (`from`: a value or field
  path; `match`: a regular expression whose first group is the value, e.g. `(\d+)\D*$` takes 14
  out of "1–14 of 14"). Example: action → decision → stops with a message, no model at all.
- **Images and videos**: an agent with a `file` input sees it with `view_image` (PNG, JPEG, GIF,
  WebP; large ones are scaled down) and `view_video` (MP4, MOV, WebM, MKV, AVI: up to 12 frames per
  call, each with its time, for the whole video or a part; no sound), besides `read_file` for
  text; `accept` on the input decides which of them it gets. Videos and large images need ffmpeg
  (on PATH, or `pip install -e ".[media]"`). The run form streams large files to disk (up to 1 GB,
  kept a day in `runs/.uploads/`). Claude Code keeps its own copy of the images an agent saw with
  the session, in its config folder (`~/.claude`).
- **Artifacts** (`reads`/`writes`): free files in `runs/<id>/`, still supported.
- **Tools**: `artifacts.*` (intermediate results in `runs/<id>/`, with optional contracts),
  `connections.http_get|http_write` (connectors), `workspace.read|glob|grep|edit|write|bash`
  (files/commands inside the flow's workspace), `workspace.git` (read-only git: status, diff,
  log, show, branch, ls-files, blame), approved external MCPs and extension tools.
- **Security** (does not depend on the model): closed list of tools per flow and per subagent in the
  hook, no native tools outside the workspace, `dontAsk`, no user settings, secrets outside files,
  audit in `runs/audit.jsonl` (no file contents).

## Visual editor
`agent-flow-studio-editor` opens http://127.0.0.1:8765:
- **Start a flow**: **New** opens a window with start cards: *Describe it to the assistant* (the
  flow's assistant builds a draft from your sentence), *Blank* (one working step with one output) or
  a template, for example *Watch a value* (a connector's read action, compared with the last run,
  no model). A new flow shows **Get started**, a short checklist that opens the right field for each
  step; it hides after the first finished run (Flow ▾ → Show the Get started guide).
- **Add steps**: click a tile to add a step under the selected one, already linked; drag a tile to
  place it freely. A card with a problem shows a badge with the reason; the **Run inputs** card
  above the start shows what each run gets, and its dots can be dragged to an agent's input.
- **Settings panels** (the flow's, an agent's and a gate's properties, the workspace's settings
  on the Board, the Run tab) are in sections: click a header to open or close it; each one is
  remembered, closed the first time (the Run tab's start open). **Open all / Close all** is on
  top, next to the search: type any words (case and accents do not matter) to see only the
  sections and fields that have them, opened and with the words marked; Escape or an empty
  search puts the panel back as it was. A section with a problem shows ⚠ on its header.
- **Language**: the interface is available in Portuguese, English and Spanish (selector in the
  toolbar; the choice is saved in the browser).
- **Theme**: System (follows light/dark of the OS), Light, Dark, Sepia, Ocean and High contrast
  (selector in the toolbar; saved in the browser).
- **Node style**: Cards, Compact or Avatars (selector in the toolbar; saved in the browser); each
  agent can have an icon (built-in set or an emoji). While a run goes, running agents show a
  green dot, a "running" badge and a moving bar; stopped ones show a hollow dot.
- **Canvas**: drag agents and gates, resize the selected node in any style (each style keeps its
  own size in the flow's layout; a small card shows less, like the compact style; right-click →
  Automatic size), link nodes, arrange, undo/redo; live validation with the same
  rules as the runtime. **Arrange ▾** lays the steps out top to bottom, left to right, or left to
  right in rows as wide as the canvas you see ("In rows"; arrange again after a resize). The
  way is kept in the flow (`arrange`), and in the left-to-right ways the step links leave on
  the right and enter on the left. Only valid flows are saved (copy in `flow.yaml.bak`; delete →
  `flows/.trash/`).
- **Properties**: prompts (inline or file), tools, artifacts and contracts, model, connectors,
  autonomy, workspace, external MCPs.
- **Assistant**: a chat that creates/changes agents, links, prompts, MCPs… in a draft; you review
  and save. It does not approve MCPs or choose `auto` autonomy. It replies in the interface language.
- **Run**: a form for the flow inputs (files included) and the run id; it runs the saved flow
  and shows the active agents (several at once in graph mode), the finished and skipped ones, the
  links followed (green) and not followed (faded), the
  gate where it stopped, the trace, the cost, the outputs of each agent and the artifacts. Modes:
  *full flow*, *step by step*, *until agent…* and *single agent (isolated)* — with a form for that
  agent's inputs. Gates and writes ask for a live decision. Text and markdown outputs are also
  files (`runs/<id>/outputs/`); each output can be opened large, copied or downloaded, and
  "Open folder" shows the run folder. **Ask for more**: after a run (or at a gate) you can ask
  the agent that did a step to improve or change its output — it continues its own session,
  with the same tools and rules. **Past runs**: the Run panel lists the saved runs of the flow; open
  one to see its log and outputs again, ask for more or answer its gate (also after a restart).
- **The Run panel**: three views — *New run*, *Current* (what needs you where you read — on top, or
  after the log while you follow it —, then *Steps · Log · Results*: the results are a view of
  their own, and "✓ See the results" ends the steps and the log after a run) and *History* (totals per period, search, Compare two runs step by
  step). The header keeps the run's name, state, time (with the time it waited for you), cost (an
  estimate "≈" while sessions go) and the action that matters now. Steps show what each received,
  its attempts, live tokens and each tool call (arguments and result read on demand from the local
  session, never stored); a long step shows its last lines and the approvals, failures and gates,
  with "Show all" and "Open in Log" (the log filtered to it). Log times are short (4.2 s · 5:03 ·
  1:05:03) and shown only when they change. The log's row is *Search · Filters ▾ · ⋯*: Filters
  holds Show (errors, agent text, tools, steps & links), Step, Agent messages and Group by step;
  "Clear filters" turns them all off; each filter that
  is on shows as a chip with × ("Step: coder ×"). **Time:** says where a step's time went: the model (thinking between
  the calls), each tool (time and calls) and the waits for your approval, so a slow step says
  why. Agents with workspace tools are told to read with Read/Grep, change files with Edit/Write
  and use Bash only for builds, tests and git (reading and editing through Bash makes a step
  that should take minutes take hours). A temporary model API error (busy, rate limit) runs the step again by
  itself (`retry` in the flow, graph mode; never after a write). **Pause** stops the running
  agents (or one step) where they are; Go on resumes each in its own session, with the flow as it
  is now (graph mode). One run goes at a time: a new
  run waits in a **queue** (kept across restarts) and starts when no run goes or waits for you. A
  decision at a gate is **never refused**: while another run goes it is kept ("decided — goes on
  next", kept across restarts, can be changed). The open run is in the page address
  (`#flow=…&run=…&step=…`): reload or share the link to open it again.
- **Reviewing a run like in Claude Code**:
  - *Changes*: what the run changed in the git folders of its workspace since it started (files,
    +/−, the diff of each), also on a human gate ("This run changed 3 files ▸") — read only, and
    earlier work of yours is not shown as the run's.
  - *Previews*: images of the run (thumbnails, a viewer at fit or real size), videos, code and
    text with line numbers; an image `file` output shows as an image in its row and on a gate.
    SVG files show as images too (served with a policy that runs no script and loads nothing).
  - *Files of an output*: a `file` output (one file or a list) shows as thumbnails on a gate and
    opens a viewer: ‹ › or the arrow keys move between the files, − Fit 100% + zoom (double-click
    switches Fit/100%), *Open in a new tab*, Download. A file's name written in an output (the
    questions, the guide) is a link that opens it over the window you are in.
  - *A gate's card in the order you act*: the questions first (*Answer n questions →*; while they
    are open, Approve is not the main button), then the files, then the text; data outputs (json,
    choice, numbers) are folded under *Other outputs*. Each output shows its `description`.
  - *Preview of your web app*: set Board → workspace settings → **Preview** (`preview.url`, e.g.
    `http://localhost:5173/` for a game with three.js; only this machine). The Run panel shows it
    in a *Preview* tab, and an agent with the tool `preview.screenshot` opens it headless (WebGL),
    sees a screenshot and the console errors, and can hand the PNG over as a `file` output
    (Playwright: `pip install -e ".[web]"`).
- **Claude Code ↔ studio**:
  - From a step (⋯ → **Continue in Claude Code**): a terminal opens in the step's folder with
    `claude --resume <session>` — the agent's own session, with Claude Code's tools (images,
    browser, files). "Copy the Claude Code command" gives the command instead.
  - From Claude Code: `claude mcp add agent-flow-studio -- <venv>/Scripts/agent-flow-studio-mcp`
    (the full path of the venv's program; the editor must run; see [`operations.md`](../operations.md)). Then a Claude Code session can list the flows, read a flow's inputs, start a run (queued
    when one goes), follow it and read its outputs and changes; each answer has the run's link,
    which opens the studio (also in Claude Code's browser pane). It has **no tool to decide a gate
    or approve a write**: those stay with you in the studio.
  - Approvals and gate decisions are accepted only from the editor page in a browser (a script
    or a command line is refused), and an agent's Bash may not call the studio's own API. Each
    decision in the run's `decisions.jsonl` says `by: person` (or `by: autonomy`) and which
    editor tab and browser made it.
- **Connectors**: HTTP API, Azure Resource Manager, Azure DevOps, Microsoft Graph, GitHub, GitLab
  and Atlassian Cloud (Jira, Confluence), with environment, allowed paths, read/write access and
  "Test connection". Each connector can have **instructions for the agents** (how to use that
  system: requests, fields, paging, limits, pitfalls; "Insert an outline" gives a start): every
  agent with the connector gets them in its prompt, and so does the chat assistant. They stay in
  `connections.yaml` (outside git), are refused when they look like a secret, and never widen
  access (paths and read/write still apply); a change is audited by size only.
  **Actions** are a connector's named operations with typed parameters (YAML in the Connectors
  window, e.g. `get_ticket(number)` → `GET /api/tickets/{number}`): agents with the connector get
  `run_action` automatically and the list in their prompt, the studio checks the values and builds
  the request, and with "Only these actions" they are the only way to use the connector. Write
  actions need write access and follow the autonomy (approval). Authentication: none, API key, bearer, basic, PAT, client credentials, CLI
  session (az login, gh auth login), Azure managed identity and **sign-in on a page** (OAuth 2
  with PKCE: the provider's page opens, you sign in, and the tokens go to the keyring and renew
  themselves). HTTP API has presets for Facebook, Instagram, Threads, WhatsApp Business and
  Reddit (each needs an app that you register with the provider). Secrets and tokens live in the
  system Credential Manager (keyring) or as `${VAR}`.

## Schedules (a flow that runs by itself)
A schedule runs a flow at set times **while the studio is open**.

1. Open the Run panel and fill in the inputs.
2. Click **⏱ Schedule…**. The Schedules window opens with these values.
3. Choose **Daily**, **On days**, **Every** or **Cron** (at least 5 minutes between runs).
4. For each input, choose a **Fixed value**, the **Last run of a flow** (a flow and one of its
   outputs), or **Read with a connector** (a read action, its parameters and the field of the
   result; click **Test the read** to see the value now).
5. Choose the environment and **Tell me** (only problems · every time · never). Tick **Also as
   a Windows notification** to see the same things on the desktop while the studio is open.
6. Click **Save schedule**.

The Schedules window also opens from **Flow ▾ → Schedules…**, from Flow properties, and from the
Board (**All schedules…**).

**With the studio closed (Windows).** In **Where it runs**, choose **Also with the studio closed
(Windows Task Scheduler)** and save: **Review before saving** shows the Windows task and asks you
to allow it. Windows then starts the schedule as you, while you are signed in. If the studio is
open, the studio runs it; if not, it runs alone, and a write that needs approval is refused
(nobody to approve). Pause, Delete or **Only while the studio is open** remove the task.

**A message after a run.** Tick **Also send a message with a connector when a run ends**, choose
the action and write the texts with {title} {status} {link}… The review shows an example; you
approve exactly that message, and any change needs a new approval.

A time that passes while the studio (or, for the Windows task, the computer) is off never runs by itself:
a **Missed** card asks you to **Run once now** or **Skip** them. A start that fails, and a
scheduled run that does not end well, stay under **Needs you** until you dismiss them. A flow
with autonomy `auto` cannot be scheduled. Schedules belong to this computer
(`~/.agent-flow-studio/schedules/`), not to the flow. Running with the studio closed (Windows
Task Scheduler) is described above.

## Website connectors (a site used like a person)
For a platform without an API, the **Website** connector type drives a real browser with **your
own sign-in**: "Sign in" opens the site in a browser window, you sign in there (MFA included) and
close it; the session stays in a browser profile on this machine (`~/.agent-flow-studio/browser`,
outside git) and the studio never types passwords. Agents use the site **only through its actions**,
whose steps you declare (`goto`, `click`, `fill`, `select`, `press`, `wait_for`, `extract`,
`extract_all`, `extract_table`, and `get_json`: one GET of the site's own JSON with your session,
keeping only the listed fields, e.g. `notes: journal[].{date,user.name,text}`); the model picks an
action and its parameters, never free clicks. `redact: [phone, email]` on an action masks those in
everything it returns. Session cookies are kept from the sign-in window, so a site that uses
browser-session cookies still works after you close it (until the site's own session expires).
Read actions block every request that is not GET/HEAD (so they cannot change anything), navigation
must stay on the site and its allowed paths, and an expired session is detected ("signed-in
element" / "sign-in URL marker"). Needs Playwright (`pip install -e ".[web]"`), which uses the
installed Edge or Chrome.

**Record an action** (Connectors → a website → Record) opens the site in a window with the
connector's session: you do the operation once (clicks, typed fields, choices, Enter) and Alt+click
each text to extract. The editor shows the steps as you go; at the end, "Add to the actions" puts
a draft action in the actions text, for you to check, rename, describe and save. Typed values
become parameters (or, if you tick it, fixed values), password fields are not recorded, and the
draft follows the same rules as a hand-written action. A click on a link to a page of the site is
recorded as its address (`goto`), and pages passed through on the way are dropped, so the action
does not depend on the language of the texts or on menus that change with the window size; the
draft also keeps the window size and the browser language.

## Workspaces, variables and environments
A **workspace** groups the flows, agents and connectors of one project (usually one repository,
sometimes several folders), like a Postman workspace. Choose it in the top bar (**⋯** → New / Open
/ Duplicate / Forget); without one you work in the studio's own space, as before.
- **Where it lives** (chosen when you create it): *in a repository* — `<repo>/.agent-flow/`, so it
  travels with the repository — or *in the studio* — `workspaces/<name>/` (ignored by git). Both hold
  `workspace.yaml`, `flows/`, `agents/` and `connections.yaml` (definitions only). This machine
  remembers the open workspaces in `~/.agent-flow-studio/workspaces.json`.
- **Variables and environments**: `workspace.yaml` has `roots` (folders), `vars` and
  `environments` (`dev`, `staging`, `prod`… each with a `kind` and its own `vars`, which replace the
  workspace's). Flows use `{vars.name}` and `{roots.name}` in the task, prompts, parameters and
  messages, `vars.name` in conditions, and `workspace: {root: app}` for the folder the agents work
  in. The environment chosen in the top bar decides the values and the approvals (`approve_prod`
  asks a person in a `prod` environment). Variables are never secrets.
- **What a flow sees**: the workspace's own flows, library agents and connectors first, then the
  studio-wide ones. A workspace connector keeps its secret in the keyring under its workspace, so
  two workspaces can use different credentials under the same name. Runs, chats and `previous.*`
  are kept per workspace (`runs/@<workspace>/`).
- **Board**: the **Board** button shows the workspace's flows as cards (inputs, outputs, last run),
  linked by where an input usually comes from, by subflows and by the values passed in runs; the
  side panel edits roots, variables and environments. In the Board, the top bar keeps only what
  works there (Flow editor, New, Connectors).
- **Workspace assistant**: the **Assistant** tab of the Board side panel is a chat about the whole
  workspace. It reads the settings, the context of each root, the flows, the connectors and the
  library, answers questions (citing the context section or the file and line), and **proposes**: workspace settings
  (roots, variables, environments), a new flow (from a template or written in full, always valid,
  autonomy `approve`/`approve_prod`, external MCPs unapproved) or a connector (read-only, no
  secrets). Each proposal is a card; **you** apply it (then add the secret / sign in / give write
  access in the Connectors window). It never writes by itself. Saved commands and the
  conversation history work as in the flow assistant. A new flow can be proposed short (agents
  with a description, gates, edges): the studio fills in graph execution, the start, a task with
  `{input}` and a prompt per agent, and gives every problem back at once.
- **The assistants read the workspace's files**: the flow assistant, the workspace assistant and
  the Agent library assistant can list, search and read the files of the workspace's roots and
  of the workspace's own folder (in the studio workspace: the studio folder). They only read.
  Listings and searches leave out `.git` and `.claude/worktrees` (copies of the repository made
  by Claude Code); a file there can still be read by its path. Secret files (`.env`, private keys, credential files) are
  never read or searched, and text that looks like a secret is masked. Long files are read in
  pieces. Ask them about a backlog, a README or the code, and they cite `path:line`.
- **The assistants read runs**: the flow assistant reads the runs of its flow (and of its
  subflows), the workspace assistant every run of the workspace: the state of each step, its
  errors, its full log and its outputs, masked, read only. When a run fails, **✦ Ask the
  assistant** (under the error in the Run panel, on a failed step, or on a failed flow in the
  Board's Overview) opens the chat and asks at once; the assistant reads the run, says the cause
  with the step and the log line, and changes the draft when the cause is in the flow (you save).
- **Attach files to a message**: 📎 next to the message box, paste a screenshot (Ctrl+V) or drop
  files on the chat. Images (PNG, JPEG, GIF, WebP), PDFs and text files (logs, JSON, YAML…), up to
  5 per message (5 MB each, PDFs 10 MB). They stay with the conversation on this machine and show
  again in its history; text that looks like a secret is masked before the model sees it.
- **Rounds with a person**: when a human gate sends a step back (your answer or changes), the step
  gets every reply you gave in this run, oldest first, and its own work of the last round, and is
  told to start from it and apply each point. The questions it asked you last time come whole in
  its message, and an answer by letter ("A+C") is saved with the words of those options, so the
  step knows what you chose. These rounds have no limit (`max_runs` limits only
  loops without a person). A loop without a person that reaches `max_runs` ends the run with a
  line that says which step reached its limit.
- **Human gates in graph mode**: the links out of a gate decide with `if: <gate>.decision == "approve"`
  (also `"reject"` and `"answer"`). A reject with no matching link ends the run; **Answer and
  continue** with no matching link asks again (it no longer ends the run with everything after
  the gate skipped). An agent can read the person's words with `inputs: {feedback: {from:
  <gate>.comment, required: false}}` (also `<gate>.decision`; empty until the gate was asked), so a
  loop back to a planner can use what was answered or rejected.
- **Answer a plan's questions where you read it**: at a human gate, **Open** on the output (a plan,
  a review) shows an answer box under each line that asks something (ends with "?", outside code;
  a question's options stay with it), the count answered, a note for anything else, and Approve ·
  Send answer · Reject. The gate gets one comment: `Q: … / A: …` per answered question, then the
  note (`editor/src/questions.ts`). The card's Send answer counts the answers written there too.
- **Cards that need you appear where you read**: an approval, a gate or a pause shows at the top
  of the run, or after the steps / log when you were following the run further down.
- **Ask for more uses the step as saved now**: asking an agent after (or during a stop of) a run
  goes on with its session but with the step's tools, connectors and prompt as the flow is saved
  now (`GraphEngine.refresh_agent`); when they changed, the agent is told to trust what it has now
  (it may have said earlier that a tool was missing). A flow that no longer loads is refused. While
  it answers, the step shows "answering you" and the canvas shows it running.
- **Resume a run**: a graph run that ended with an error (or was stopped) can be resumed from the
  Run panel (**Resume**, also on a saved run opened from "Past runs", even after a restart). The
  steps that finished well keep their work; the failed or interrupted step, and what depends on
  it, run again in the same run folder (a failed attempt does not count for `max_runs`; human
  approvals that depended on redone work are asked again). Each finished step records a
  fingerprint of its definition and prompt: steps edited since they ran are shown and are repeated
  unless you tick *keep the work of the edited steps*.
- **Run from a step** (**Run from here** in a node's context menu, or the mode *From a step* in the
  Run panel): goes on with a saved run from that step, whatever state the run ended in (even
  done). The step and everything after it run again; the earlier steps keep their work (same run
  folder and log). For the inputs of that step you choose: use the outputs the earlier steps saved,
  or define them by hand (prefilled with the saved values). **Rename** a saved run with the ✎ in
  "Past runs" (a name only; the folder and id do not change, `runs/<id>/run_meta.json`).
- **Unused flow inputs**: an agent only receives the flow inputs it declares
  (`inputs: {x: {from: input.x}}`) or that the `task` names (`{x}`). The Problems tab warns (⚠, the
  flow still saves and runs) about a flow input nothing uses; the assistants fix it before they
  propose or finish a flow.
- **Assistant turns**: both assistants may take up to 60 model turns per message; while working the
  chat shows "turn n of 60". At the limit the chat says so (no error) and **Continue** goes on in
  the same session.
- **Flows that feed each other**: a flow input can say where its value usually comes from
  (`inputs.plan.source: {flow: feature-analysis, output: planner.plan}`); in the Run panel,
  **Fill from a run…** takes the value from a finished run of that flow (typing it stays possible),
  and the run records where it came from (`io/_handoff.json`).
- **Subflows**: a node with `subflow: {flow, inputs, outputs}` runs another flow of the workspace
  as one step (graph mode, no human gates inside, at most 3 levels, no cycles); its events appear
  indented in the log and its mapped outputs (or its stop `message`) become the node's outputs.
- **Workspace context**: `context.md` in the workspace folder says what each root is (stack,
  layout, commands, conventions, key files) plus your own notes; every agent of the workspace's
  flows knows it, so flows do not explore the same repository again. **Workspace context** in
  Flow properties → Advanced (`context`) says how much goes in the prompt: **Index — parts read
  on demand** (the default: one line per section with its size and headings; the agent reads a
  part with the `context.read` / `context.search` tools, which it gets by itself), **Full text**
  (the whole text in every session) or **None**. An agent can choose its own (Advanced, shown in a
  workspace other than the studio; `context_roots` limits it to some roots, by default the flow's
  root). An agent only reads the sections of its roots. The context goes first in the prompt, so
  the model API's prompt cache reuses it. In the Run panel each step says its prompt at the start
  in tokens, how much of it is the context (and what the full text would be), how many parts it
  read on demand, which skills and how much it cached.
- **Skills**: know-how in the Claude Code skill format (`<name>/SKILL.md` with a `name` and a
  `description`). The workspace's own skills live in its `skills/` folder (**+ New skill…** on the
  board makes one from a template and opens it to edit; **Open skills folder**); a root's Claude
  Code skills (`.claude/skills`, turned off with `skills: false` on the root) count too, and so do
  this machine's Claude Code skills: your own (`~/.claude/skills`), the CLI's enabled plugins and
  the desktop app's plugins (only the skills each plugin declares). See **Skills on every level**
  below. A skill is guidance, never permission, and nothing in it runs.
  The **context keeper** (a system agent with read-only tools on one root) writes it: **Explore**
  per root on the board (offered when you add a root; **Browse…** picks the folder), **Update
  workspace context** (what changed since the last commit, plus what a run did), and after each
  run per flow `context_update`: `suggest` (a button in the Run panel, the default), `always` (a
  last system step, drawn on the canvas) or `never`. The studio stores the sections; the model
  never writes a file. `context.json` keeps the commit of each update.
- **History from past Claude Code sessions**: **Learn** on a root of the board lists the Claude
  Code sessions and memory notes about that folder on this machine (`~/.claude/projects/…` or
  `CLAUDE_CONFIG_DIR`; this studio's own runs and other programs' sessions are set apart). You
  pick what to read and see the size first. One reader per source (only the conversation text:
  no tool output, injected reminders removed, secret-like text masked) keeps the decisions,
  conventions, known problems and open work; then the **history keeper** (read-only tools on the
  root) checks them against the code and drafts the root's **history** section. You review and
  edit the draft before it is saved in `context.md` (`<root>.history`, after the root's section;
  agents get it last, so a long context drops it first). The history is short lessons, each ending
  with its source (`[session 1a2b3c4d]`, `[memory <file>]`); **Sources** under the draft lists them
  with their title and date, and **Open in Claude Code** opens one to check it. An agent reads an
  excerpt of a source with `context.source` only when a lesson is not enough (emails, phone
  numbers and secret-like text masked). The copies a learning makes (the session text given to
  each reader, the steps' folders and their Claude Code transcripts) are deleted when the draft is
  saved or discarded, or when the learning fails or is stopped. Which sessions were learned is kept on
  the machine (`runs/@<ws>/.context/`), so next time only new or changed ones are offered.
- **Copy and duplicate**: **Copy to…** on a flow, an agent of a flow, a library agent, a connector
  or selected variables/environments copies it to another workspace (or duplicates it in the same
  one), after a check of what it uses that the target lacks (variables, roots, connectors, library
  agents, flows) — copy it too, use the target's, or leave it. Secrets are never copied in files:
  *Use the same secrets on this machine* copies the keyring entry without showing it.
  **Move to workspace…** does the same copy, then takes the original out (a flow or library
  agent to `.trash`, a connector with its keyring secret, variables/environments, an agent out
  of its flow with its links); shared items (built-in or extension agents) and the start agent
  are only copied.
- CLI: `agent-flow-studio … --workspace <name|folder> --env <env>`;
  `agent-flow-studio-flows --workspace <name> list | validate <flow>` and
  `agent-flow-studio-flows workspaces`, `agent-flow-studio-flows --workspace <name> context
  [--explore | --update] [--root x]`.

## Flow templates
**New** in the editor (or `agent-flow-studio-flows new`) can start from a template; you fill in its
parameters (repository folder, base branch, connector…):
- **code-review** — reviews the current branch against the base branch (read-only git) and writes
  the review as a draft for approval.
- **test-runner** — runs your test command (you approve it first) and diagnoses each failure,
  without changing code.
- **fix-and-pr** — reads an issue (GitHub, Azure DevOps or GitLab) through a connector, fixes it
  on `fix/<issue>`, runs the tests, pushes the branch and, after your approval, opens a draft PR.
- **ticket-triage** — the ticket comes as pasted text, a URL or a number (the run form shows only
  the field you need, with `show_if`); a URL or a number is read with a connector action (API or
  website, read only), and from there the triage is the same: summary, category, priority, next
  steps, as a draft for review.

Flow inputs can have `show_if` (an expression on the inputs declared before them, e.g.
`input.source == "url"`): the field is shown, and required, only when it holds.

Templates live in `src/agent_flow_studio/templates/<id>/` (`template.yaml` + `flow.yaml` +
`prompts/`); `{{param}}` placeholders are filled in on creation. An extension can add its own in
`extensions/<name>/templates/`. All templates start with autonomy "approve each write".

```bash
agent-flow-studio-flows templates
agent-flow-studio-flows new review-app --template code-review --set workspace=D:/repos/app
```

## Assistant conversations
Each reply saves the conversation of the open flow on this machine (`runs/chats/<flow>/`,
outside git), with the model session, so it is still there after a reload or when you come back
to the flow, and it continues with its context. **New conversation** starts another one (the old
one stays); **History** lists the flow's conversations to open, rename or delete them.

## Saved assistant commands
In the assistant, **☆ Save** (next to Send, or on any message you sent) keeps a message as a
**command**: a name, the message, and **instructions** (rules, context, format…) that go to the
assistant with the message without showing in the chat. Commands appear as small chips above the
chat input (favorites first); a click puts the message in the input with its instructions
attached. "⋯" opens the list to see the details, use, edit, mark as favorite or delete. They are
stored on this machine in `assistant_commands.yaml` (or `AFS_COMMANDS_FILE`), outside git.

## Agent library
Generic agents you reuse across flows. In the editor, palette → **Agent library**: drag or click
an agent to **copy** it into the flow, then tune it there (prompt, tools, model…); link its inputs
and place it wherever the flow needs it. A copy remembers where it came from (`origin` in
`flow.yaml`), so the node shows a "lib" badge and the properties say whether it was changed in this
flow and whether the library has a newer version. Nothing in a flow changes when the library
changes: **Update from library** (on the node's right-click menu or in its properties) brings the
new version in on request, keeping the input links, join, loops and icon; **Detach** drops the
link. **Save to library…** stores any agent of a flow in your local library. The chat assistant
knows the library too: it checks it before writing a new agent and copies one when it fits. It
can also **create or edit** library agents (from scratch, from an agent of the flow or from a
library agent): it shows the proposal in the chat and you save it with "Save to library" — the
assistant itself never writes to the library.

**Designing agents with the assistant.** The Agent library window (palette → **Manage**) has
its own **Assistant** panel ("+ New agent" opens it; the **Assistant** button shows or hides it).
Describe the agent you want: what it does, what it gets and what it gives back. The assistant
checks the library first — when an agent already does most of it, it says so and asks whether to
start from it — asks at most a few questions, then proposes a generic agent: values that change
from one use to another become inputs (optional ones with a default), the tools the job needs
with a reason for each, and a structured prompt (steps, output, rules with evidence). The
proposal is a card in the chat; **Fill the form** puts it in the form and you press **Save**.
Ask for changes in the same conversation: each new proposal starts from the form. Filling only
asks "Discard your changes?" when you typed in the form since the last fill. A proposal for an
agent that already exists says **Replaces <id>** and lists what changes. You choose where to keep
it in the form; the assistant never saves, never picks `auto` and never puts secrets in an agent
(the library refuses text that looks like a key, token or password). Flows then add the agent from
the sidebar's library and link its inputs; a detail for one flow goes in that flow's input value
or in its copy (shown as "changed in this flow"). Built-in and extension agents are read only (edit
a copy under a new id). Library agents only use catalog tools (external MCPs belong to a flow).

Sources: built-in generic agents in `src/agent_flow_studio/agents/<id>/` (`agent.yaml` +
`prompt.md`; repo explorer, code reviewer, summarizer), an extension's `extensions/<name>/agents/`
and the local library `agents/` (outside git, or `AFS_AGENTS_DIR`), the only one the editor writes
to. Library inputs have no `from` and the library never keeps autonomy "autonomous".

```bash
agent-flow-studio-flows agents
```

## Flows that live in Claude Code
A flow can live as Claude Code files in a root of a workspace. Claude Code is the source of truth
and runs the flow. The studio draws it, edits the same files and reloads them when they change on
disk. There is one copy and no `flow.yaml` for it. Only a flow moved with **Move to Claude Code**
works this way. New flows, templates, the Agent library and the assistants are unchanged.

**Files** (in one root):
- `.claude/agents/<agent>.md`: one subagent (frontmatter `name`, `description`, `tools`, `model`;
  the body is its prompt). Several flows can share an agent.
- `.claude/skills/<flow>/SKILL.md`: the flow. Frontmatter, the conducting rules, free text, and
  one fenced block with the info string `yaml flow`.
- `.claude/skills/<flow>/studio.json`: positions and arrange only.
- `.work/<flow>/<key>/`: the state of a run, written by Claude Code (`inputs.md`, `replies.md`,
  `state.md`, `rounds.md` and the agents' files).

**Move a flow.** Open the flow, then Flow ▾ > Move to Claude Code. The plan shows first and writes
nothing: the root to use (pick one if the workspace has several), each agent file, the steps, and
what has no equivalent (connectors, action nodes, subflows, external MCPs, `auto`, provider
models — the agent gets the session's model —, `show_if`, retry, context settings, schedules).
Approvals and autonomy of the studio do not travel with the flow. Confirm to write the files. The
old `flow.yaml` stays and is marked `moved_to`; the studio opens the new form from then on and
never runs the old one: the Board shows the Claude Code card, a run, a queued run or a subflow node
of it is refused, and its schedules stop and show as "Stopped: … moved to Claude Code" until you
pause or delete them. Only workspaces with roots can move flows.

**The flow block.** Claude Code reads it as it is. It has `version`, `title`, `inputs`, `steps`
and `edges`. An input has a `type` (`text`, `number`, `choice`, `bool`, `path`) and optionally
`optional: true`, a `default`, `options` (for `choice`) and a `description`; one input may be
`key: true` and names the work folder. Input names use letters, digits and `_` (the run command is
`/<flow> name=value`). A step is an agent step (`agent`, `reads`, `writes`, `note`, `max_runs`,
`join: all | any`) or a gate (`gate: human | stop`, `shows`, `note`, `message`). An edge has `from`, `to` and optionally
`on` (`approve` or `reply`, out of a human gate), `when` (natural language) and `label`. Several
edges out of an agent step with no `on` and no `when` start those agents together; a step with
several incoming edges waits for all of them (`join: all`, the default) or starts at the first
one (`join: any`). The model and the tools of an agent come from its
file, never from the block.

**The conducting rules.** A marked section (`studio:rules v1`) tells the conductor how to run the
block. It is the same in every flow. If it is missing, the editor says so and offers **Add**. The
studio never updates it by itself, because Claude Code or you may have edited it.

**Edit.** Change the canvas or the inspector, then Save. The studio writes only the parts it owns:
the frontmatter keys `name` and `description`, the rules section, the flow block and the agent
files. Text outside them is kept byte for byte. Known limit: a save that changes the flow re-writes
the whole flow block, so comments and flow-style formatting inside the block are not kept; a save
that changes only the description or an agent leaves the block as it is.
Agents in `~/.claude/agents` are read-only: use **Make a copy** to get a project agent. A project
agent with the same name shadows the user one. Saving into a root that is a public repository
runs the private-terms check.

**Changes on disk.** The editor checks the files every 2 seconds. A change reloads the flow. If
you have unsaved edits, the editor shows what changed and the disk wins. The server refuses a save
over a file that changed since you loaded it (409). **Keep mine and save over it** is the only way
to overwrite, and only a person can choose it.

**Run.** **Run in Claude Code** copies `/<flow> <inputs>` and can open a terminal with `claude` in
the root. The studio does not run the flow, so the Run panel and the chat are hidden for it. The
Board draws these flows with a Claude Code tag.

**Safety.** Rules 1, 6 and 7 of the studio (read-only by default, autonomy, guard hook) apply to
the studio's own engine and to the sessions it starts. A flow that you run in Claude Code is
protected by your own Claude Code permissions and by the conducting rules. The studio writes no
`settings.json` and no hook. To check a flow with a real model, follow
[claude-code-flows-check.md](claude-code-flows-check.md).

## Writes with autonomy
In the flow you set the **autonomy** (approve each write · approve only in production · autonomous)
and the **workspace** (folder/repository, environment, protected branches); each agent can override
the autonomy. When a write needs approval, the run pauses and the editor shows the file and
content, the command or the HTTP request. The hook always denies paths outside the workspace, force
pushes or pushes to protected branches, and destructive commands.

## Skills on every level
Every skill the studio finds is **on** by default, for every agent. The list is the same at every
level — the **Studio settings** window (View ▸ Studio settings…, for the studio's own workspace),
the workspace's settings, the flow's and the agent's properties — a checkbox per skill, in groups
(this workspace, a repository, my Claude Code skills, each plugin), with a search box.
- Each level keeps only what it turns **off**. Off in a level is off for everything below it
  (workspace or studio → flow → agent); the row says "off in <level>".
- Turning a skill on below a level that turned it off asks first: it also turns it on in that
  level, for everything below it.
- **Refresh skills** reads the machine again and says what is new, what was removed, and which
  place was not found (the desktop app's plugin folder is internal and may move in an update).
- The prompt lists each skill as its name and the start of its description (120 characters); an
  agent finds more with `context.skill_search` and reads one with `context.skill`.
- Skills are not loaded through Claude Code's own settings (the studio keeps
  `setting_sources=[]`), so a plugin's hooks never run in a flow.

## Questions from agents
Nobody reads an agent's messages while it works. An agent asks you with `io.ask_person` only what
only a person knows (a goal, a preference, an approval, a fact no file or record has). The step
waits, and a **Question from <agent>** card shows in the Run panel (it counts in "Needs you"):
pick a suggested answer, write your own (**Send answer**, or Ctrl+Enter), or **Let the agent
decide**. Everything else the agent decides by itself after checking the facts, and records the
decision with its evidence (`io.note_assumption`). The step's lines show the question, the answer
and each decision; the **Results** view lists them under **Decided by the agents**, with the
questions nobody answered. With nobody to answer (the CLI, a schedule with the studio closed) the
agent is told so at once and decides. Pause and Stop end a waiting question. Answers are recorded
in `decisions.jsonl` (`by: person`, with the tab and browser), and only the editor page can send
them (like write approvals).

## Models and providers
**Which model** a step uses comes from the nearest level that sets one: the agent, the flow, the
workspace (its settings), the studio (View ▸ Studio settings…, this machine), `AFS_MODEL`, else
Claude Code's default. Every level names the exact model it uses and where it comes from:
"opus → claude-opus-5-5 (from the workspace)", or "claude-opus-5-5 (from Claude Code)" when no
level sets one. The studio asks this machine's Claude Code which models it has when the editor
starts (no model call, about a second) and keeps the answer in
`~/.agent-flow-studio/cli_models.json`; until then a field says "Claude Code default". A
subflow uses its own workspace's chain. Changing a level changes every level
below it that sets no model of its own; a resumed run repeats a finished step whose model changed.
A model field suggests Claude Code's aliases (`fable`, `opus`, `sonnet`, `haiku`: the latest model of
each family, each with the exact model it stands for), the other models Claude Code accepts (with
their names) and the providers' models; ▾ (or ↓) shows the whole list even with a model in the
field, typing filters it, and any full model ID is accepted. An empty field inherits; `inherit`
is only offered to an agent (the flow's model).
Agents run on the Claude Agent SDK, and a model can come from another **provider**. Manage them
in the **Providers** window: the "Providers…" link under every model field (flow and agent) opens
it — add, change, check and delete providers, and set a key (saved in the system keyring, or read
from an environment variable). They are data in `providers.yaml` (this machine, outside git; see
[`providers.example.yaml`](../providers.example.yaml)) or `extensions/<name>/providers.yaml`
(read-only in the editor):
- `anthropic` (another API key), `bedrock`, `vertex` and `foundry` use the Claude CLI's own
  switches; `gateway` sends the calls to anything that speaks the Anthropic Messages API — e.g.
  LiteLLM in front of OpenAI, Gemini or a local Ollama.
- A flow or agent model written `<provider>/<model>` (e.g. `litellm/gpt-5`) runs there; a model
  without a prefix runs on the CLI's sign-in, as before. The model picker lists each provider's
  models, and Properties says where a model runs, if its key is missing and if its cost is unknown.
- Keys are only `${VAR}` or `keyring` (`agent-flow-studio-flows provider-key <provider>`); the
  session environment blanks this machine's Anthropic key, so it never reaches another provider.
- In **graph** flows each agent can use its own provider. In **orchestrator** flows every agent
  runs on the flow's provider (one session).
- A gateway's cost is unknown (shown as such, never a guess). Tools, the write policy and the
  hook are the same on every provider; a model that is not Claude may follow tool rules less well.

## Where things live (public repo, this machine, extensions)
Nothing you create in the editor goes to the public repository by default:
- **Flows** live in `flows/`, which git ignores except the public examples listed one by one in
  `.gitignore` (today `flows/repo-review/`). The flow picker marks a public flow with **public (git)**.
- **Connectors** (`connections.yaml`), **model providers** (`providers.yaml`), **library agents** (`agents/`), saved assistant
  commands, conversations and runs stay on this machine.
- **Extensions** (`extensions/<name>/`) are the other place: "Where to keep it" (new flow, save to
  library, connector) can put a flow, an agent or a connector definition there, so the extension
  — ideally its own private git repository — carries them to other machines (see
  [`extensions/README.md`](../extensions/README.md)).
- **Public (git)** is a third, explicit choice (never the default) for flows (`flows/<name>/` with
  an exception in `.gitignore`), library agents (the built-in library in the package) and
  connectors (`connections.public.yaml`, definitions only — e.g. a public site that needs an
  account). Click the location tag next to the flow picker to move a flow between places; the
  library window (palette → Agent library → Manage) edits, duplicates, moves and deletes agents.
- **Private terms**: list company or client names, internal domains… in `private_terms.txt`
  (outside git) or `extensions/<name>/private_terms.txt`; anything that names one of them cannot
  be made public (the editor offers to keep it on this machine instead).

## Local extensions
Tools, contracts and reports for a domain/company live in `extensions/<name>/` (outside git), in a
Python package that exposes `TOOL_GROUPS`, `CONTRACTS` and `REPORTS` (see
[`extensions/README.md`](../extensions/README.md) and `src/agent_flow_studio/extensions.py`).

## Getting started
Everyday commands (start/stop the editor, update after a pull, tests, Claude Code) are in
[`operations.md`](../operations.md).

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cd editor && npm install && npm run build && cd ..      # frontend (Node 20+)
pytest
agent-flow-studio-editor                                # editor at http://127.0.0.1:8765
agent-flow-studio-flows list | validate <flow> | show <flow> | catalog
agent-flow-studio test-001 --flow repo-review           # from the CLI (writes that need approval are denied)
```
Authentication: the agents run through the Claude Code CLI, so they use its login on the machine
(`claude`, then `/login`; separate from the Claude app), or the `ANTHROPIC_API_KEY` environment
variable set before you start the editor or the CLI (`.env` is not read). When the login expires,
the Run panel says so and shows these steps. Frontend development: `cd editor && npm run dev`
(port 5173, forwards `/api` to 8765).

## Layout
```
src/agent_flow_studio/
  builder/        spec.py (format + validation), catalog.py, compile.py, templates.py, library.py
  templates/      flow templates (code-review, test-runner, fix-and-pr)
  agents/         built-in agent library (repo_explorer, code_reviewer, summarizer)
  editor/         server.py (app) + api/ (routers: connectors, providers, flows, runs, workspaces),
                  runner.py (Runner) + runs/ (model, events, queue, history, control, execution,
                  workspace_context), assistant.py, ws_assistant.py, validation.py, yaml_io.py, static/
  providers.py    model providers (providers.yaml)
  connections/    model.py, store.py (keyring/${VAR}), client.py
  tools/          artifacts.py, connections.py, git.py (read-only), guards.py, common.py
  hooks.py        guard (closed list) + audit · policy.py  writes, workspace, autonomy
  extensions.py   loading of local extensions · registry.py  in-process MCP servers
  main.py · orchestrator.py · flows_cli.py
editor/           frontend (Vite + React + React Flow; strings in src/i18n/)
flows/            flows (example: repo-review)
extensions/       local extensions (outside git, except the README)
agents/           local agent library saved from the editor (outside git, except the README)
tests/            core tests (generic flow in tests/fixtures/flows/pipeline)
```
