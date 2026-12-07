# STATUS — shared status

Hand-over file between machines/accounts. **When you start:** read this. **When you finish a task:**
update "Current state" and "Next steps", add a line to the "Log" (date, machine/account in generic
terms — no emails —, what was done) and commit + push.

## Where we stopped (2026-12-07, Claude Code flows merged)

PR #11 merged into main (squash `c918e20`). The main CI after it failed in E2E: the Agent library
window, opened before the page had loaded the library, opened on the empty-library view (assistant
open, nothing selected), so a click on "Assistant" closed it. Fixed: "Manage" loads the list, then
opens the window (`test_the_window_waits_for_the_library_list` holds `/api/agents` to prove it).
Seen once locally, not again in a full run: `test_board_e2e.py::test_a_failed_run_says_so_and_view_run_opens_it`
(a separate flake, not looked into yet).

## Where we stopped earlier (2026-12-06, Claude Code flows)

Branch `claude-code-flows` (merged as PR #11): flows that live as Claude Code files. Design in
`docs/superpowers/specs/2026-12-06-claude-code-flows-design.md`. Done: `claude_code/` backend
(doc, agents, block, rules, check, scan, view, move), the API (`cc_flows.py`, `cc_move.py`), the
editor (view, edit, 2 s poll, conflict card, Move to Claude Code, Board), docs. Claude Code is the
source of truth; the studio edits the owned parts only and never overwrites a changed file (409).
Known limit: a save that changes the flow re-writes the whole `yaml flow` block (its comments are
not kept); a save of only the description or an agent keeps the block. A moved studio flow is
never live (Board, runs, queue, subflows, schedules refuse it). Final review done; its findings
fixed.
Next, in order: (1) PR (run the e2e job 3 times in CI to look for the old flake); (2) the manual check with a real
model in `docs/claude-code-flows-check.md`, notes here; (3) the run viewer (per-step state, model,
tokens and cost from Claude Code transcripts), designed apart.

## Where we stopped (2026-12-05, home machine / account B)

PR #5 (arrange in three ways) is merged. Then, on branch `assistants-see-runs`:
- **Long agent prompts on Windows.** A real flow (`class-style-guide`) failed at once with
  "CLINotFoundError: Claude Code not found". Measured cause: the SDK puts the system prompt on
  the command line, and Windows refuses lines over 32,767 characters (WinError 206; the prompt
  had 32,688 chars, 24,694 of them the skills index of 164 skills). `sdk_session.query` now gives
  prompts over 8,000 chars as `--system-prompt-file` (`runs/.prompts/`), and the skills index
  shows 60 chars per description (that prompt: 24,199 chars, index 16,205). Checked with a real
  session: a 41,664-char prompt starts and answers. The prompt file path is absolute: the CLI runs
  in the agent's workspace, and a relative `runs\.prompts\…` was looked for there (found in the
  first real run of `class-style-guide`; checked again with `cwd` = that repository).
- **The assistants read runs and take attachments.** The person had to come to Claude Code for
  every failed run: the flow assistant could not see the run's errors and took no screenshot.
  Decisions taken with the person: one PR; images, PDFs and text files (5 per message, 5 MB,
  PDF 10 MB); the flow assistant reads its flow's runs (and subflows'), the Board assistant every
  run, the library assistant none; "✦ Ask the assistant" on a failed run/step (Run panel) or a
  failed flow (Board) sends at once and the assistant fixes the draft (the person saves).
  Checked with the real model: an image and a PDF reach the library assistant ("The image is red,
  and the code word in the PDF is PELICAN"). Tests: `tests/test_sdk_session.py`,
  `tests/test_assistant_runs.py`, `tests/e2e/test_assistant_files_e2e.py`.
  Reviewed by the designer and end user (round 1: 8/10 and 7/10; round 2: 9/10 and 8/10, their
  last points applied): a themed paperclip, one "Ask the assistant" in the action row, the run as
  a chip that links back, and a "Claude Code was not found or did not start" card (setup errors:
  the cause from the error, steps, Copy; Resume is no longer the main button then).
PR #9 is merged. Then, on branch `fix-flaky-tests`:
- **Checked with the real model:** `class-style-guide` resumed after #9 kept round 2, read its
  outputs with `read_file` in pieces, applied the letters (Q2 = A, Q4 = C "up to x1.40") without
  asking, and stopped at the gate.
- **CI red on main twice more.** `tests/test_schedules.py::test_the_message_after_a_run_is_sent_
  only_when_approved`: a real race in the test's `_tick` (the message is a task made when the run
  ends; `asyncio.run` returned and cancelled it). `_tick` now waits until no task is left.
  The E2E failures (four different tests, each passes locally: 12 of 12 for the schedules one)
  have no proven cause: the CI screenshot shows "Save schedule" still busy after 5 s. The E2E
  server now records requests over 1 s and those still open, printed when a test fails.

PR #8 is merged. Then, on branch `resume-keeps-round` (merged as PR #9):
- **A resumed round lost the round the person answered.** The person resumed `class-style-guide`
  after its step had ended in error mid-round: `keep_earlier` saved that interrupted round's one
  output (mockups) over round 2 (questions, guide, guide_data), so the new round had no questions.
  And the old question's card stayed on screen: "Send answer" failed (its session was gone). Fix:
  `keep_earlier` never replaces a round already kept with the same or a later number;
  `runLines.openQuestions` shows only questions an agent still waits on. The run's round 2 was put
  back from the agent's own saved tool result (the old file is in the session's scratchpad).
  Tests: `tests/test_engine.py`, `editor/tests/openQuestions.test.ts`. The CI's E2E job failed three
  times on three different tests that pass locally (library copy, Enter on a Board card, a closed
  section): flaky on the CI runner, passed when run again.

PR #7 is merged. Then, on branch `earlier-rounds-readable` (merged as PR #8):
- **A new round could not reread its own questions.** In `class-style-guide` the designer asked
  the person, every round, what each chosen letter meant ("I cannot reread the text of the
  options"). Measured cause (the agent's session `0ac6af5a…`): `get_inputs` gave `earlier` whole
  (55.4 KB); Claude Code replaces a tool result that large by a 2 KB preview and saves the rest in
  `~/.claude/projects/<repo>/<session>/tool-results/`; the guard hook refused that Read (outside
  the workspace); `read_file` could not reach `io/`, and `context.*` was not in the flow's list.
  Decisions taken with the person: both fixes. (A) the hook lets an agent Read only its own
  session's `tool-results/` (`hooks._own_result`). (B) the last round is kept as files
  `earlier/<agent>/<output>.md|json`; `get_inputs` names long ones (`read_file` path + size);
  `read_file` gives 20,000-character pieces with `offset`; agents inside a loop get `read_file`;
  the new round's message has the last round's questions whole; a gate answer by letter is saved
  with the option's words ("A+C\n(A = …; C = …)"). Tests: `tests/test_writes.py`,
  `tests/test_engine.py`, `editor/tests/questions.test.ts` (also checked on the real round-2
  questions). Not tried with the real model yet.

PR #6 is merged. Then, on `main` (merged as PR #7):
- **Rounds with a person reach the agent.** In `class-style-guide` the person answered three times
  ("at least 5 classes") and the designer kept proposing 3, then the run ended "done" with no
  word. Measured cause: the designer had no input for `approve_guide.comment` (`get_inputs` gave
  the same 357 bytes every round), an agent cannot read its own output (each round started from
  zero), and the 4th round hit `max_runs: 3` (`loop_limit`, all skipped, `done`). Fix in the
  studio: a step that runs again gets every reply of the run and its last round (`engine._again`,
  `io.keep_earlier`/`gate_replies`, `get_inputs` → `earlier`/`replies`); a loop out of a human
  gate has no `max_runs` limit; a loop stopped at its limit says so (end message, log line). The
  flow's prompt no longer fixes 3 classes and records the person's decisions. Tests in
  `tests/test_engine.py`; not tried with the real model yet.
- **A gate's card shows the files to look at.** At the `class-style-guide` gate, "Open mockups"
  showed only a JSON list of paths and SVGs came as text. Decisions taken with the person: a
  gallery in the card, SVG served as an image (strict CSP, `tests/test_run_files.py`), each
  output's description, the order you act in (questions · files · text; data folded under "Other
  outputs"), file names in Markdown as links, JSON as a tree (already so for json values). The
  viewer moves through an output's files with ← → and zooms. Tests: `editor/tests/runFiles.test.ts`,
  `tests/e2e/test_gate_files_e2e.py`; checked on the real run in the browser. Reviewed by the
  designer and end user (round 1: 8/10 and 8/10; fixes applied: opaque action bar, compact
  gallery, "Answer n questions →", Approve not primary while questions are open, plain previews).
PR #4 (exact model names, assistant tabs at the end) is merged. Then, on branch `arrange-ways`:
- **Arrange in three ways**: Arrange ▾ on the canvas (and the canvas right-click menu) offers top
  to bottom, left to right, and in rows as wide as the visible canvas (like lines of text).
  Decisions taken with the person: rows break at the visible right edge, the way is kept in the
  flow (`arrange` in flow.yaml), and in the left-to-right ways the step links go on the sides.
  Reviewed by the designer and end user (round 1: 8/10 and 7/10; fixes applied: the start in
  view after Arrange, the way on the button, aria-expanded and focus, a shorter rows label).
  Tests: `editor/tests/arrange.test.ts`, `tests/e2e/test_arrange_e2e.py`.
PR #3 (assistants read the workspace's files) is merged too. Then, on branch `real-model-names`:
- **Every level names the exact model**, also when it is inherited: the person saw "model: default"
  on the canvas and "Claude Code default" in the panels and wanted the model itself. The CLI's
  initialize answer lists `default` → `claude-opus-5-5` and each alias's model (measured here:
  1.5 s, no model call, no tokens); `cli_models.py` asks once when the editor starts and caches it.
  Decisions taken with the person: show the exact id (`claude-opus-5-5 (from Claude Code)`), an
  alias always with its model (`sonnet → claude-sonnet-5-5`), and the CLI's other models
  (claude-opus-4-8…) in the model lists with their names. Model lists are at least 320 px wide.
  Checked in the preview with the real data (canvas, agent/flow/workspace headers, placeholders,
  the list), nothing saved.
- **Assistant tabs open at the end of a long conversation.** A conversation loaded while its tab
  was hidden (`hidden` = display:none) never got its scroll, so the tab opened at the top.
  `Chat.tsx` now follows the end while the person reads it, sets it again when the tab shows
  (ResizeObserver), keeps the place of a person who scrolled up, and offers "↓ Go to the end"
  ("New messages" when more came). E2E `tests/e2e/test_chat_scroll_e2e.py` (fails without the fix).

PR #2 (`inherited-model-skills-questions`) is merged into main. After it, on branch
`assistants-read-files`:
- **The assistants read the workspace's files** (flow, workspace and Agent library assistants):
  `editor/ws_files.py` gives `list_files`, `search_files`, `read_file` over the roots and the
  workspace's folder (the studio folder in the studio workspace). Decisions taken with the person:
  roots + workspace folder; listings/searches skip only `.git` and `.claude/worktrees` (8 copies
  of a roadmap were found in a real workspace; node_modules stays in); secret files
  refused and secret-like text masked, emails/phones kept; reads in pieces of 40 000 characters,
  at most 100 search results. Why: the workspace assistant could not read a project's backlog
  file (it only had the context keeper's summary).
- The secret filter (`connections.model._SECRET_LIKE`) now also catches `sk-…` / `sk-ant-…` /
  `sk-proj-…` keys (also for connector texts and the masks that use it).
- **Not tried with the real model.**

What was in PR #2:
- **Default model inherited down**: agent → flow → workspace (`model` in its settings) → studio
  (View ▸ Studio settings…, `~/.agent-flow-studio/settings.yaml`) → `AFS_MODEL` → Claude Code's.
  Every level says the model and where it comes from ("opus (from the workspace)"; the canvas
  adds "· studio"). Subflows use their own workspace's chain; library/assistant models unchanged.
- **Skills on every level**: the machine's Claude Code skills (personal, enabled CLI plugins,
  the desktop app's plugins) plus the workspace's and roots'. All on by default; each level keeps
  what it turns off; off above = off below; turning one on below asks to turn it on above. One
  list component (`SkillsList.tsx`) in the Studio window, workspace settings, flow and agent panels.
  Prompt: name + 120 chars, `context.skill_search` to find more. Refresh reports new/removed
  skills and folders not found. Measured here: 157 skills (each plugin only with the skills its
  plugin.json / marketplace.json declares — before that fix the studio counted 182, with 19
  repeated); SKILL.md headers are now read as YAML (57 folded/quoted descriptions were wrong).
- **Agents ask, or decide and say so**: `io.ask_person` (only what only a person knows; the hook
  waits like a write approval; a "Question from <agent>" card; the step says "waiting for you")
  and `io.note_assumption` (decision + evidence; Results "Decided by the agents", first). No one
  to answer (CLI, headless schedule): the agent is told at once and decides.
- Reviews (designer, end user): 8–9/10 on the first round; their main points were applied (window
  padding, one way to save per part, plain confirm copy, placeholders = the model name only,
  a suggested answer fills the box instead of sending, the decided group first, the step waiting).
  **Not tried with the real model.**
- **Settings panels in sections**: flow/agent/gate properties, the Board's workspace settings and
  the Run tab use `Section.tsx` — cards with a banner header (accent bar, bold title, short state),
  closed by default and remembered (Run tab open), Open all / Close all, a search on top that
  shows only matching sections/fields (no case/accents), opens them for the search only and marks
  the words. Decisions taken with the person (left banner, independent sections, filter-and-open
  search on every panel, all closed the first time, only the node's name/buttons + search fixed;
  the library line is in "O que faz", the name hint shows while editing). Every header has a
  short state; a section with a field error gets a red bar, ⚠ and a screen-reader text. Reviews:
  designer 9.5→10 (last point applied), end user 10.
- **Model fields** (agent, flow, workspace, studio) and the flow input's "source flow" use one
  `ComboInput` (`comboShown.ts`): the native `<datalist>` showed only the options matching the
  field's text, so another model needed the field cleared. The list now has `fable` (the CLI's
  alias; `MODELS` lives once in `builder/catalog.py`), and `inherit` on the flow, workspace or
  studio means "not set" (before, it went to the CLI as a model name).

## Where we stopped (2026-12-02, work machine / account A)
After pulling here: `pip install -e ".[dev,web]"`, `npm install`, `npm run build`; all tests pass
(781 Python with the local extension, 53 editor). Then, from real use of a PBI flow:
- **Answer a plan's questions in its window**: at a human gate, Open on the output shows an
  answer box under each question (`editor/src/questions.ts`, tests in `editor/tests/questions.test.ts`)
  and Approve / Send answer / Reject; the gate gets one `Q: … / A: …` comment.
- **Cards that need you appear where you read** (top, or after the steps/log when you were reading
  down there). E2E: `test_the_write_card_appears_where_you_read_the_log`.
- **Ask for more uses the step as saved now** (tools, connectors, prompt; `refresh_agent`), with a
  note to the agent when the step changed; tests `tests/test_ask_refresh.py`.
- **"Answering you"** on the step (and running on the canvas) while an agent answers an ask.
- **Why a coder can be slow** (no code change): every write/Bash of an `approve` step waits for
  the person (the card was out of sight at the top: fixed above), builds/tests run in Bash, each
  file edit is a model turn re-sending the whole context, and asking a long session for more
  re-sends the whole conversation (the prompt cache lasts only minutes). Ideas, not done: time
  waited for approvals per step in the step facts; `approve_prod` for dev workspaces.
- Checked in the browser on a seeded gate run (answers composed and sent); **not tried with the
  real model**.
- **Checked on the home machine (account B), branch `fix-improving-flow-runs`:** ruff, 771 Python
  tests, 53 editor tests, tsc, build and all 75 E2E pass. The new E2E
  `test_the_write_card_appears_where_you_read_the_log` was wrong, not the panel: the fake log
  never scrolled, so the test scrolled only after the card was already at the top. `FakeModel`
  now has `chatter` (extra lines an agent says first); the test checks the log scrolls before the
  write is asked. The other three failures of the last run pass alone (flaky).
- **TOP PRIORITY (user, 2026-12-02): the coder step is far too slow** — with a reviewed, detailed
  plan it should only write code, yet it takes hours; the user is close to giving up on the studio.
  Evidence from run `apps-pbi-2294626-slis-and-slos` (workspace runs folder, local):
  - the coder did almost everything through `Bash` (reads with `sed -n`/`grep`/`cat`, edits with
    `sed -i` and Python heredocs, docs with `cat >>`), after `Grep`/`Read`/`read_file` tool errors;
  - `decisions.jsonl` has **47 Bash approvals of the coder**, all `approve`, empty comment, no
    `by: autonomy`, each 4–60 s after the request — but the user says they approved nothing and saw
    no request. The flow now has `autonomy: auto`;
  - Bash durations (`tool_result.ms`) of 5–20 s for trivial commands and 60–250 s for several.
  To do, in this order:
  1. Find who approved those writes: the run's `start`/`autonomy` events (what autonomy the coder
     ran with), and every code path that calls `Runner.approve` or resolves a write future besides
     the person's click and `refresh_autonomy` (also the queue/auto-approve and the MCP server).
     If the run started with `approve` and the editor approved without the person, that is a
     security bug (rule 1).
  2. Measure where a Bash call's time goes: run the same `sed -n 1,40p …` by hand in Git Bash;
     time the PreToolUse guard hook (policy, audit) per call; check antivirus / Git Bash start-up.
  3. Why `Grep`/`Read`/`read_file` failed for the coder (paths outside the root? cwd?), so it does
     not fall back to Bash.
  4. Coder prompt / library agent: read with `workspace.read|glob|grep`, edit with
     `workspace.edit|write` (one call per file), Bash only for build and tests; batch the build.
  5. Step facts: time per tool and time waited for approvals, so a slow step says why.
  6. Idea: let a coding step run in Claude Code itself (the studio prepares the plan and the
     session, Claude Code does the edits with its own fast tools) and the studio resumes after.
  **Findings (home machine, from the code; the run itself is only on the work machine):**
  - Only two server paths approve a write: `Runner.approve` (the route
    `POST /api/runs/{id}/approvals/{id}`, logged **without** `by`) and `_refresh_policy` (logged
    with `by: autonomy`). So the 47 approvals came through the route. In the editor only a click
    on "Approve write" calls it (no shortcut; a new card focuses the section, not the button).
    The route's guard is the fixed header `X-Flow-Editor: 1`: **any local process can approve**
    (curl, a script, a Claude Code session driving the browser pane, the agent's own Bash in the
    background). To check on the work machine: the editor's console/uvicorn log for
    `POST /api/runs/…/approvals/…` (times, client port), other open tabs or browser panes, and
    whether a Claude Code session was driving the editor during that run.
  - The Bash `ms` in the log is the time from the model's request to the result, **including the
    wait in the PreToolUse hook for the approval**: the 5–60 s "slow Bash" are mostly approval
    waits (they match the 4–60 s in decisions.jsonl). Measure again with `auto`.
  - `Read`/`Grep` with a Git Bash path (`/g/repos/...`) are refused as "path outside the
    workspace" (the policy resolves it as `G:\g
epos\...`); after Bash the model sees `/g/...`
    paths, so it falls back to Bash. Windows paths and relative paths pass.
  - **Done (home machine):** (a) each write approval says `by: person` and `client` (tab id
    from `editor/src/tab.ts` + browser) in decisions.jsonl, gate decisions say `client`;
    (b) approvals, gate decisions and hold need `Sec-Fetch-Site: same-origin` (only the editor
    page in a browser; curl and scripts get 403) and Bash that calls the studio's API
    (`X-Flow-Editor`, `/api/runs/…/approvals|decision`, `studio.json`) is denied, even in `auto`
    — instead of a random token, which a local process could read as easily; (c) `Read`/`Grep`
    with `/g/...` tell the model the Windows path. Next: items 4–5, and on the work machine find
    the source of the 47 approvals (the next run's decisions.jsonl shows the tab and browser).
  - **User (2026-12-02): the approvals were fine** (what needed approval was asked); the problem
    is only the slowness. Measured on the home machine: the guard hook costs 0.35 ms per Bash
    call and Git Bash starts in ~100 ms, so neither explains 5–20 s. **Done:** (4) agents with
    `workspace.*` tools are told which tool for which job (`compile._tool_use_text`); (5) the
    step's "Time:" row (`runSteps.timeSplit`): model · each tool (time, calls, failures) · waits
    for approval. **Next, on the work machine:** run the coder again and read its "Time:" row;
    time Git Bash there (`Measure-Command { & "C:\Program Files\Git\bin\bash.exe" -c "sed -n
    1,5p README.md" }`): seconds instead of ~0.1 s = antivirus/EDR on each new process.
    **Measured by the user on the work machine: Git Bash starts in 612 / 2685 / 2351 ms** (vs ~100 ms
    here): each process a Bash command starts costs seconds there (antivirus/EDR), so a command
    with several sed/grep takes 5–20 s. The tool guidance avoids Bash for reads and edits.
  - **Run panel (user: "logs and results, you get lost"; the time covered the first word).**
    Done, reviewed by the designer and the end user (rounds 1–3): Steps · Log · Results views;
    the write card whole where you read; log times short, sized, blank when repeated; the Time
    row with separators, largest first; one Files group; a long step folded with Show all /
    Open in Log; the log's controls in one row (search · Filters ▾ · ⋯) with chips for the
    filters that are on.
- **TO DO next:** merge the branch into `main` (a pull request, or a direct push by the owner);
  then try with the real model: answers in the plan window at a gate, ask for more after fixing a
  step's tools, the approval card while reading the log.

## Where we stopped (2026-11-30, home machine / account B)
- **Library agent assistant** (asked by the user: "describe the new agent I want and an assistant
  helps me create it"; generic agents first, then flows that reuse them). Done and reviewed by
  DevOps, designer and end user (design in
  `docs/superpowers/specs/2026-11-30-library-agent-assistant-design.md`, plan in
  `docs/superpowers/plans/2026-11-30-library-agent-assistant.md`), committed and pushed (with the agent icon fix: an `eye` icon, unknown icon names refused):
  - an Assistant panel in the Agent library window (`lib_assistant.py`, `POST /api/assist/library`,
    chat `@library`): it checks the library for overlap, proposes generic agents (inputs for the
    knobs, tools with reasons, structured prompts), "Fill the form" + Save by the person;
  - one proposal check for both assistants (`library_proposal.py`, all problems at once);
  - `library.check` now refuses secret-like text and an unknown provider prefix; typed definitions
    refuse YAML aliases;
  - the window: problems under their field once touched, a draft row, "Discard draft", "Replaces"
    cards that list the changes, "☆ Save as command" and Send beside the text box in every chat.
- **Next (library assistant):** try it with the real model on two or three agents; maybe a
  `choice` type with options for library inputs; maybe buttons for the overlap question.
- **Steps 1 and 2 of the token plan are committed and pushed** (05b38de, 22174a0).
- **Token use of the workspace context, step 1 of 2** (asked by the user: the context and the
  history must not go whole in every prompt). Done and reviewed to 10/10 by DevOps, designer and
  end user (3 rounds), committed (05b38de):
  - `context` per flow and per agent: `index` (the new **default**: one line per section with its
    size and headings) · `full` · `none`; `context_roots` per agent. **Behaviour change:** existing
    workspace flows go from the full text to the index.
  - On-demand tools `context.read` / `context.search` (MCP `context`), only the agent's roots,
    masked, counted.
  - The context goes first in the prompt (prompt cache).
  - The Run panel's step facts: prompt at the start in tokens, the context part, what the full
    text would be, parts read on demand, tokens cached.
- **Token use, step 2 of 2** (done, reviewed by the three reviewers, committed in 22174a0):
  - the history is short lessons, each with a pointer to its source session
    (`[session 1a2b3c4d]`);
  - `context.source` reads an excerpt only when needed, masked;
  - skills: `skills/` of the workspace plus each root's `.claude/skills` (`Root.skills: false`
    turns them off); the prompt lists names and descriptions, `context.skill` reads one;
  - the board can create, edit and open skills, and lists each draft's sources with "Open in
    Claude Code";
  - the learning deletes its copies (session text, step folders, their transcripts) when the
    draft is saved, discarded, fails or is stopped;
  - the step facts say which skills a step read.
- **Next:** compare one real workspace flow in `index` and `full` mode (cost and quality); try
  Learn on a real root and check that the lessons point to the right sessions; maybe fold the
  long context panel (a jump list).

## Where we stopped earlier (2026-11-28, evening, home machine / account B)
- **Scheduler, stage 1 of 3** (decided with the user: 3 stages, each reviewed by the three
  reviewers and committed). A flow runs by itself at set times **while the studio is open**:
  daily, on chosen weekdays, or every N minutes/hours (at least 5 min). Schedules live on this
  machine (`~/.agent-flow-studio/schedules/<workspace>.yaml`, `AFS_SCHEDULES_DIR`), never in the
  flow; their state in `runs/@<ws>/.schedules/state.json`. The queue clock fires due times (start,
  or queue behind a hold; never a second run of the same schedule); times that passed while the
  studio was closed are **never run by themselves**: "Missed" cards (Run once now / Skip all) in
  the Run panel, the Board and the window. A failed start and a scheduled run that did not end well
  stay as cards until dismissed; "Tell me" = problems · always · never. Inputs: a fixed value or
  the last finished run of another flow (hand-off); files not yet; a flow that must compute its
  inputs starts with an action/agent step (the UI says so). `auto` flows are refused. Editor:
  Schedules window (`Schedules.tsx`), "⏱ Schedule…" on New run (prefilled), Flow ▾ "Schedules…",
  the Schedules line in Flow properties, the Board ("All schedules…", Next scheduled runs, ⏱ chip
  on cards, missed rows), History tag "⏱ scheduled" + "Started by" filter. Reviewed to 10/10 by
  DevOps, designer and end user (4 rounds).
- **Scheduler, stage 2 of 3** (done, reviewed to 10/10 by the three reviewers): **cron**
  (`cron.py`, a pure 5-field parser; said in words where it is common — "Weekdays at 9:00 AM",
  "Every 30 minutes, 8:00 AM–6:59 PM, Mon–Fri" —, else "Custom rule (cron …)"; at least 5
  minutes between runs); an input **read with a connector** just before the run (a read action,
  fixed params, a field path, an optional pattern; no model; time limits; "Test the read";
  audited with names only; error text masked); an optional **Windows notification** while the
  studio is open (missed / did not start / ended, at most once an hour for the same notice; fixed
  texts, never the reason; "Send a test notification").
- **Scheduler, stage 3 of 3** (done, reviewed to 10/10 by the three reviewers): "Where it runs" —
  **also with the studio closed**: one Windows Task Scheduler task per schedule
  (`\AgentFlowStudio\<ws>-<id>`, as the person, least privilege, registered only after "Review
  before saving" → "Save and allow"; Pause/Delete/back to the studio remove it; a task changed or
  deleted outside the studio shows "⚠ no Windows task" and under Needs you). The task runs
  `pythonw -m agent_flow_studio.scheduled`: it hands the run to the open studio, or runs it alone
  (writes needing approval refused; a human gate stops the run for later; one such run at a time,
  and it holds the studio). The XML was checked on this machine's real Task Scheduler (a disabled
  test task, deleted). A **pre-approved message** with a connector after a run (only that action
  and those texts; HMAC with a keyring key over the message, schedule, workspace and the action's
  definition: any change needs a new approval). Desktop notices open the studio when clicked and
  use the language saved with the schedule.
- **Next:** try a real schedule end to end with the studio closed (a real flow, then reopen the
  studio); maybe stage 4 ideas: macOS/Linux (launchd/cron), a schedule per environment chooser on
  the Board.
- Also committed earlier today (not pushed): the split of the largest editor files
  (`appParts/layoutHelpers|canvasHandlers|shortcuts`, `connParts/`, `RunPanelParts.tsx`, styles
  in `css/` by area).

## Where we stopped earlier (2026-11-27, home machine / account B)
- **Backend split** (no behaviour change): `editor/server.py` (1895 lines) → the app + routers
  in `editor/api/`; `editor/runner.py` (2112 lines) → the `Runner` + mixins and helpers in
  `editor/runs/`. Same 106 API routes; all tests pass; a new test caught and keeps fixed the
  built editor path (`api/common.STATIC`).
- **CI** (GitHub Actions, `.github/workflows/ci.yml`): ruff + core tests on Linux (Python 3.10,
  3.13) and Windows (3.12), editor typecheck + tests + build, on every push to main and every
  pull request.
- **Frontend split** (no behaviour change): `App.tsx` 1139 → 634 lines (hooks in
  `editor/src/appParts/`), `Inspector.tsx` 964 → 49 (panels in `editor/src/inspectorPanels/`);
  three more E2E tests cover the moved parts (node menu: duplicate, rename, undo; a library
  agent; a new blank flow in graph mode).
- **Orchestrator limited to short flows** (decision, replaces backlog 13): a warning above 3
  agents, and "Convert to the graph engine…" in Flow properties shows what works differently
  (agents with no typed inputs/outputs, conditions in words, the orchestrator prompt) before it
  changes the draft; go-on conditions like `when: finished` are cleared (the graph router
  would be asked about them — new blank flows no longer have one).
  The window (`inspectorPanels/ConvertDialog.tsx`) was reviewed by a strict design critic
  (subagent) over 4 rounds to 10/10: verdict + gains first, grouped sections, long lists
  collapse ("Show all"), focus and footer shadow checked with Playwright; the dark theme's
  `--on-accent` is now dark (#0f1218) for AA contrast on all primary buttons.
- **Building a first flow made easier** (backlog 8) and the building panels reviewed, with the three
  reviewers: New flow with start cards (describe it to the assistant, a blank flow with one
  working step, templates incl. the new `watch-value`: a connector action, a decision on the last
  run's value, three stops, no model); a "Get started" guide on new flows; a click adds a step under
  the selected one and links it; problems as badges on the cards, in plain words; the run inputs
  as a card on the canvas; "Save and run"; agent and flow properties grouped; Providers like
  Connectors; chat accessible names and a "Build this flow for me" start. Not done: a scheduler
  (Run settings says how to run a flow on a schedule with the CLI today).
- **Connectors, Agent library and Run history redone** with the three reviewers (DevOps brief →
  designer spec → end user, 2 rounds): one window shell (`Modal.tsx`: focus, Escape, "Discard
  your changes?" for unsaved edits, the editor's shortcuts off behind it). Connectors: state and
  access tags, a type picker, a status card first (secret, sign-in, Test — off without a secret
  or with unsaved edits), rare settings folded. Library: palette words (Built-in/Local…), the
  definition checked while typing (`POST /api/agents/check`, translated), Save in place then
  move, built-in agents say why Delete is off. History: plain causes, "Resume…/Run again" and
  "Automatic retry is off" on failed rows, unpriced runs counted, Compare with one run picker.
  Also: `/api/board` scans the runs once (a 44-flow board with 40 runs opens in ~0.2 s; E2E
  timing test); the tests no longer touch the machine (temporary local/public connectors and
  providers, in-memory keyring — a screenshot script had written test connectors into the local
  `connections.yaml`; removed). README rewritten short (ASD-STE100); the full reference moved to
  `docs/guide.md`. New E2E: `tests/e2e/test_windows_e2e.py`.
- **Workspace Board redesigned** with the same three reviewers (3 rounds; DevOps 10, end user and
  designer to 10/10): cards like the editor's nodes (type tags, run state as a shape) with Open,
  ▶ Run and ⋯ on each; the last run in words with its tone ("✕ Failed 3 minutes ago · View run",
  "? Waiting for you · Answer"); a flow that does not load says why and offers "Fix in editor"
  (`/api/board` gives `error` with its code and `last_run.waiting`); links attach to the
  input/output rows, readable labels, subflow arrows go caller → called; chains laid out with
  dagre and real card sizes, the other flows in a "Not linked" row, hand-moved cards never covered;
  a side panel that leads with "Needs attention" and "Other recent runs" (Settings & context and
  Assistant in the other views); every Run button says "Run in prod" in a prod environment
  (`envKind.tsx`); Enter / Shift+F10 on a card. Bugs fixed on the way: "Duplicate here" called
  Copy, the bar's right zone could shrink (a `:last-of-type` rule never matched), unknown
  `{vars.x}` showed a flow as valid. New E2E: `tests/e2e/test_board_e2e.py` (17 tests, also the
  widest top bar in en/pt/es).
- **Whole-editor redesign** with three reviewers (DevOps technical brief → designer spec → end user
  feedback, 6 rounds until all three gave 10/10): a one-row top bar with Undo/Redo next to Save and
  a clear dirty state, "Run flow" in the bar (follows the run: Running / Needs you), one status
  vocabulary (✓ valid / ⚠ warnings / ✕ problems), "View" popover (language, theme, node style,
  panels), Connections menu in small windows, Flow ▾ menu (Delete is there), a tile sidebar,
  readable node cards (name in the head, type tags in words with colors, run state as a shape),
  bottom panel collapsed by default, a first view that shows the flow. Bugs found on the way: the
  status said "valid" before validating, "Needs you" missed write approvals, a big flow could open
  off-screen (React Flow's fitView ran after ours). New E2E: small window, 5 themes, 40-agent flow
  (opens in ~0.3 s, an edit in ~50 ms).
- **Run panel cards redesigned** (`RunAttention.tsx`, same design critic, 4 rounds to 10/10): one
  shell (`Card`) whose left border says what it is (--human your decision, --bad failed,
  --accent paused), one header row + one "ask" line, one primary, destructive actions on the
  right; the gate shows its report with a fade and "Open report", Stop is in its More menu; the
  write card shows the content (6 lines); the retry card says the cause in plain words, that
  nothing is needed, and links to the Retry setting; a visible "Needs you · N". New E2E test
  for the retry card (`FakeModel.fail`).
- **E2E for writes**: the agent's Write goes through the real guard hook; the write card shows
  the file and content, Approve writes it, Reject (after a confirmation) never writes and the
  agent gets the comment, and autonomy `auto` saved while a write waits lets it through.
  Every E2E test now starts on a loaded flow (a click before the load was a flaky test).
- **E2E tests** (`tests/e2e`, Playwright, fake model): open a flow, run to the gate and approve
  (with the Markdown table), pause and go on, stop, add a provider from the model field, change
  the language; a CI job runs them on Linux (required, screenshots on failure). Next suggested:
  a real provider check (e.g. LiteLLM in front of a local Ollama), more E2E paths (write
  approvals, resume after an error, the Board).
Notes from real use on the work machine (a PBI flow: analyse, plan, implement, test, review),
three fixed (not committed when this was written; see the Log):
- **Markdown tables** in the output viewer and on gates: a table right after a line of text (no
  blank line), single-dash separators, no outer pipes, `\|` and pipes in code. The parser is now
  `editor/src/markdownParse.ts` (tested in `editor/tests/markdown.test.ts`).
- **Autonomy changes reach the runs**: saving the flow updates the write policy of its runs in
  memory (also mid-step: `Runner.refresh_autonomy`), continue and gate decisions take it too, and
  a waiting write approval the new autonomy no longer asks for is approved (logged "by autonomy").
  Resume and re-run already reloaded the flow. **The likely cause of what was seen**: the agents
  had their *own* autonomy, which wins over the flow's — Properties now lists them with
  "Use the flow's autonomy for all".
- **workspace.git** when the workspace folder is not a repository: it uses the repositories one
  level down and the workspace roots that are repositories; `repo` (a root name or a sub-folder)
  chooses when there are several (the error lists them).
- **Pause** (backlog 14, done): Pause in the Run panel header (all running agents) or "Pause this
  step" in a running step's ⋯ menu (graph runs). The agent's session stops where it is, its
  outputs so far stay, the other branches go on, and the run ends `paused` with a "Paused by you"
  card. Go on resumes each paused agent in its own SDK session (`resume`) with a short "go on from
  where you stopped" message, with the flow as it is now (autonomy refreshed). Works after an
  editor restart (`_restore_engine`). Not for action or subflow nodes, nor orchestrator runs.
  Not tried yet with a real model.
- **Execution modes are explained** in Flow properties: both modes side by side, what only the
  graph engine has (resume, run from a step, retry, pause, action/subflow nodes) and when the
  orchestrator fits. New blank flows and the chat assistant now default to `graph` (templates
  already did); flows without `execution` still mean orchestrator.
- **Other models and providers** (backlog 15, step 1 done): `providers.yaml` (see
  `providers.example.yaml`), models `<provider>/<model>`, the session env per agent (Bedrock,
  Vertex, Foundry through the CLI switches; anything else through an Anthropic-API gateway such as
  LiteLLM), keys only `${VAR}`/keyring, the machine's Anthropic key blanked for other providers,
  unknown cost on a gateway, the picker and a note in Properties; CLI `providers` and
  `provider-key`; the **Providers window** (from "Providers…" under every model field: add,
  change, check, delete, key in the keyring or an env var) and the assistant's catalog. **Not
  tried with a real provider yet.** Not done: opening a provider session in Claude Code
  (`claude --resume` uses the default sign-in), the assistants and the `when` router stay on the
  default model.

## Where we stopped earlier (2026-11-26, night, home machine / account B)
**Reviewing runs like in Claude Code** (on top of the Run panel rewrite, commit `51b16fc`). After
you pull: stop the editor, `pip install -e ".[dev,web]"` (new entry point `agent-flow-studio-mcp`;
`mcp>=2` was already there through the SDK), `cd editor; npm run build`, restart the editor.
- **Changes**: what a run changed in its workspace's git roots (Current → *Changes*, and on a
  gate); a snapshot at the start, read only.
- **Previews**: run files (images, video, code) in the Run panel; image outputs shown as images.
- **Game preview**: workspace setting `preview.url` (localhost) → *Preview* tab; tool
  `preview.screenshot` for agents (headless Chrome/Edge with WebGL, PNG + console errors).
- **Claude Code ↔ studio**: step ⋯ → Continue in Claude Code (`claude --resume` in a terminal);
  `claude mcp add` (see operations.md) drives the studio from Claude Code
  (no tool decides gates or writes).
- **Checked**: 627 backend tests (`tests/test_changes.py`, `test_run_files.py`,
  `test_preview.py` with a real headless browser, `test_claude_code.py`), 31 editor tests, the
  browser on the check server (Changes on a gate, the sprite preview, the Preview tab).
  **Not tried for real**: the MCP server inside Claude Code, the terminal button on this machine,
  `preview.screenshot` on the real game.
- **Next**: a species flow for "Bugs in the Box" in the game's own workspace (outside this repo):
  a planner, a writer with workspace write tools (approve), a checker with `preview.screenshot`,
  a human gate with the Changes.

## Where we stopped earlier (2026-11-26, later, home machine / account B)
**Run panel rewrite** (not committed when this was written; see the Log). Twelve review rounds by
three critic agents (AI automation, DevOps, developer) until all scored ≥ 9.8. After you pull:
`pip install -e ".[dev,web]"` (stop the editor first), `cd editor; npm run build`,
restart the editor. New: `npm test` in `editor/` (Node 23.6+ runs the TypeScript tests directly; no new packages).

- **Panel**: views New run / Current / History; a header that folds on scroll; the run in the URL
  (`#flow=&run=&step=`); one count of what waits for you (`attention.ts`: Run tab badge, page
  title, notifications); a popover of the other waiting runs (older than a day or dismissed apart)
  and of the queue.
- **Steps / Log / History**: what each step received, attempts, live tokens and a "≈ $" estimate
  (`pricing.py`), tool calls read on demand from the local session (never stored), recovered
  failures in amber; a compact log (one row per event where it fits, toggles kept); History totals
  per period (7/30 days/all) with the period before, Compare with a run picker, deltas and steps.
- **Retry** (`retry: {transient: 2, wait: 15}` in a graph flow, Properties → Retry): model API
  errors only; never after a write that ran; cancel or run now from a card.
- **Queue** (`runs/.queue.json`): one run at a time; a new run waits until no run goes or waits
  for you; "Start anyway"; marked "from the queue" in History.
- **Decisions never refused**: while another run goes a decision is kept (status `decided`, kept
  across restarts) and goes on first; it can be changed (the run is held up to 15 min, a
  superseding record in decisions.jsonl).
- **Checked**: 617 backend tests, 31 in `tests/test_run_history.py`; 30 editor tests; the browser
  on a check server with a fake model. **Not tried with the real model**: retries on a real 529,
  the live cost estimate against real prices, the queue with real runs.
- **Known limit (by design)**: one run at a time across the studio — the engine activates one
  flow's io/artifact registry at a time; per-workspace slots need that registry per run first
  (backlog).

## Where we stopped earlier (2026-11-26, work machine / account A)
The commit after `eeab0e5` holds this session (pushed). It builds on the home machine's two commits
(history from past Claude Code sessions, the model on agent cards).

**After you pull on the other machine**
1. **Stop the editor first**, then `.\.venv\Scripts\python -m pip install -e ".[dev,web]"` (a
   running `agent-flow-studio-editor.exe` is locked on Windows: pip stops halfway; if the package
   disappears from the venv, delete `.venv/Lib/site-packages/~gent_flow_studio-*` and install
   again). No new dependencies.
2. `cd editor; npm run build; cd ..` and **restart** `agent-flow-studio-editor` (new routes:
   `/api/runs/<id>/resume-plan`, `/resume`, `/title`, run mode `from`).
3. `.\.venv\Scripts\pytest` — all pass. `tests/test_learn_sessions.py` **skips** 5 tests when the
   Windows temp path is too long (long paths disabled: the fake session file goes over 260
   characters); with a short `--basetemp` (e.g. `D:\ptmp`) all 10 pass. Not a studio limit.

**What this session added (2026-11-26)**
- **Resume a run** that ended with an error or was stopped (graph mode): a Run panel card lists
  what is kept and what runs again (the failed/interrupted step and what depends on it); works on a
  run opened from "Past runs" after a restart. Each finished step records a fingerprint (`fp` in
  `agent_done`): steps edited since they ran are flagged and repeated, unless you tick "keep".
  A failed attempt does not count for `max_runs`.
- **Run from here** (node context menu, or mode *From a step* in the Run panel): continue a saved
  run, even a done one, from any step; that step and everything after it run again, the earlier
  steps keep their work (same run folder and log). The step's inputs: use what the earlier steps
  saved (shown as a short list) or define them by hand (prefilled). Waiting gates are dropped.
- **Rename runs**: ✎ in "Past runs" (a name only, `runs/<id>/run_meta.json`; folder and id stay).
- **Human gates (graph mode)**: *Answer and continue* with no matching link now asks the gate
  again with a reason (it used to end the run `done` with everything after the gate skipped); a
  reject with no link still ends the run. An agent input can be `from: <human gate>.comment` (or
  `.decision`): empty until asked, never "missing" — so a loop back to a planner gets the answers.
- **Unused flow inputs**: the validation returns **warnings** (⚠ in the Problems tab, not
  blocking) for a flow input that no agent declares (`inputs: {x: {from: input.x}}`) and the task
  does not name; `propose_flow` refuses such a flow; both assistant prompts state the rule.
- **Run panel layout**: the setup area scrolls on its own (max 60% of the panel) with the run id
  and **Run** button always on top, so long agent-input forms no longer cover the log.

**How it was checked**: unit/API tests (`tests/test_resume.py`, `tests/test_gate_answer.py`,
warnings in `tests/test_assistant.py` / `tests/test_ws_assistant.py`) and the browser on seeded
saved runs (resume card, run-from form, rename). **Not tried with the real model yet**: resume,
run from here, the gate that asks again, the `feedback` loop.

**Found with real use (work machine, local flows outside git)**: a PBI-implementation flow made
by the workspace assistant had (a) a flow input no agent received, (b) a gate whose links did not
handle *answer*, (c) a planner prompt using an undeclared artifact — all fixed in that local flow
and, for (a) and (b), in the studio. The Azure DevOps connector there showed the next bug below.

**Known bug, not fixed yet**: connector `allowed_paths` are plain prefixes — a `*` is taken
literally (so `/<project>/_apis/wit/*` allows nothing), and "Test connection" fails with "path not
allowed" when the type's test path (Azure DevOps: `/_apis/projects`) is not in the list. The studio
should refuse `*` (or treat it as one path segment) and say which path the test used. Backlog 12.

**Next suggested task**: on the work machine, run the PBI flow with the real model and use
**Run from here** / **Resume** on it; then fix backlog 12. Still open from the home machine: try
Board → Context → **Learn** and the workspace assistant with the real model.

**Earlier hand-overs (summary; details in the Log)**: 2026-11-20 agent library, assistant
commands/history, connector actions and website connectors, local/extension/public locations;
second machine: run links on the canvas, server messages in the UI language, action recording,
decision/stop-message nodes, `previous.*`; 2026-11-22 studio workspaces (roots, vars,
environments, Board, hand-off, subflows, Copy to…, workspace context); 2026-11-24 images and
videos for agents; 2026-11-24/25 workspace assistant, 60 assistant turns with Continue, Board top
bar fixes, workspace name rules, workspace connectors; 2026-11-25/26 (home machine) history from
past Claude Code sessions (Board → Context → Learn, draft saved by the person), the model on agent
cards and in the node context menu.

## Current state
Works and is tested (`pytest`: core 583 tests without extensions (567 pass, 16 skip) — some skip without the `media` extra or with long temp paths; `ruff` clean; `npm run build`):
- **Repository in English**: code, messages, prompts, flows, tests and docs. Only the chat with the
  user is in Portuguese (rule in `CLAUDE.md`).
- **Multilingual editor UI** (`pt`, `en`, `es`): selector in the toolbar, saved in the browser
  (`afs.lang`). Strings in `editor/src/i18n/<lang>.ts` (`en.ts` is the reference; `tsc` fails if a
  language misses a key). The assistant replies in the UI language. Backend messages are English text plus a code and
  parameters (`messages.py`: `msg(code, template, …)`, `MsgError`); the editor shows them in the UI
  language with `editor/src/i18n/server.<lang>.ts` (English: the server text). A new message = a
  `msg()` call + a line in each `server.<lang>.ts` (`tests/test_messages.py` checks it).
- **Editor themes**: System, Light, Dark, Sepia, Ocean, High contrast (`afs.theme`). Colors only
  through CSS tokens in `editor/src/styles.css`; `editor/public/theme-init.js` avoids a flash.
- **Node styles**: Cards, Compact, Avatars (toolbar, `afs.nodeStyle`); each agent can have an
  `icon` (20 built-in icons in `editor/src/icons.tsx`, or an emoji).
- **In-app dialogs** (`editor/src/Dialog.tsx`), no native `alert/confirm/prompt`.
- **Context menu** (`editor/src/ContextMenu.tsx`) on nodes, links and the canvas; Shift+F10 /
  context-menu key; Ctrl+C / Ctrl+V / Ctrl+D / F2 on the selected node.
- **Flows in YAML** (`flows/<name>/flow.yaml`): agents, gates (human approval / stop), links with
  conditions, artifacts with contracts, approved external MCPs, workspace and autonomy.
- **Typed inputs/outputs**: flow `inputs` (text, markdown, number, integer, boolean, date,
  datetime, url, path, file, choice, json) → a form in the Run panel; the run id is separate and
  generated. Agent `inputs` (`from: input.x` / `<agent>.<output>`) and typed `outputs`, checked on
  save (`io.set_output`), stored in `runs/<id>/io/`. Typed ports and dashed data links on the
  canvas (drag an output to an input), IO editors in the properties panel.
- **Two execution modes per flow**: `orchestrator` (an LLM follows the graph) and `graph`
  (`engine.py`: one session per agent, parallel branches up to `max_parallel`, joins all/any, skip
  propagation, loops with `max_runs`, human/stop gates). Edge conditions: `if` (safe expression,
  `builder/expr.py`) and/or `when` (text; a small router call in graph mode).
- **Run** in the editor: typed run form; modes full / step by step / until an agent / single agent
  (one form with that agent's inputs and where each value comes from; flow inputs optional there);
  live trace; run state on the canvas (filled green dot + "running" badge + moving bar while an
  agent runs, hollow dot when stopped, red-bordered when interrupted by Stop); links followed in
  the run are green with `✓` (moving while their target runs), links not followed are faded with
  `✗`, a failed `if` is red (graph mode: the engine's `edge` events; orchestrator mode: worked out
  from the order of the agents and gates); outputs view;
  artifacts; gates with a decision; live write approvals; a card with the `claude` → `/login`
  steps when the CLI is not signed in.
- **Resume / run from a step / rename runs** (graph mode): Resume a run that failed or was stopped, Run from here (any step of a saved run, even done; inputs from the saved outputs or by hand), a name per saved run.
- **Gates**: *answer* with no matching link asks again; agents can read `<gate>.comment|decision`.
- **Validation warnings**: flow inputs that no agent receives (⚠, not blocking).
- **Workspace assistant** in the Board (Assistant tab): reads the workspace and proposes settings,
  new flows and connectors as cards the person applies; never writes.
- **Assistant limits**: 60 turns per message, turn counter, Continue at the limit (both assistants).
- **Chat assistant** in the editor: builds/changes the flow in a draft (never saves on its own);
  knows typed IO, `if` conditions, execution modes, icons, the agent library (copy, update,
  propose new/edited library agents) and the connectors' instructions and actions. Saved
  commands (message + instructions, favorites), conversation history per flow (`runs/chats/`,
  resumable), Markdown replies.
- **Connectors**: HTTP API, Azure ARM, Azure DevOps, Microsoft Graph, GitHub, GitLab, Atlassian
  Cloud and **Website** (your sign-in in a browser, Playwright optional); secrets in the keyring or
  `${VAR}`; test connection; `http_get`/`http_write` per agent; **instructions** for the agents;
  named **actions** with typed params (`run_action`, checked by the policy; "only these actions";
  website actions run declared steps or `get_json`, `redact` for phones/emails; **Record**
  writes a draft action from your clicks in a visible window).
  **Sign-in on a page** (OAuth 2 + PKCE, tokens only in the keyring) with presets for Facebook,
  Instagram, Threads, WhatsApp Business, Reddit; **Azure managed identity**. Tested with mocked
  providers only.
- **Writes with autonomy** (`approve` / `approve_prod` / `auto`) and a confined workspace; the hook
  denies paths outside the workspace, force pushes/pushes to protected branches and destructive
  commands. **`workspace.git`**: read-only git.
- **Where things live**: local by default (`flows/*` ignored by git, `agents/`, `connections.yaml`,
  `assistant_commands.yaml`, `runs/`); an extension (`extensions/<name>/flows`, `agents`,
  `connections.yaml`) or, explicitly, **public (git)** (`publish.py`); the location tag next to the
  flow picker moves a flow; `private_terms.txt` blocks anything public that names those words.
- **Editor**: resizable and hideable panels (Ctrl+B / Ctrl+J / Ctrl+Alt+B), last open flow
  remembered, save with problems after a confirmation, `show_if` fields in the run form.
- **Agent library**: generic agents (`builder/library.py`; core in `src/agent_flow_studio/agents/`,
  extensions in `extensions/<name>/agents/`, local in `agents/`) copied into flows with an `origin`;
  the editor shows changed-here / newer-in-library and can update, detach or save to the library;
  the library window (palette → Manage) edits, duplicates, moves and deletes agents.
- **Flow templates** (New → "Start from", or `agent-flow-studio-flows new --template`):
  `code-review`, `test-runner`, `fix-and-pr`, `ticket-triage` (typed IO, graph mode); extensions can
  add templates.
- **Local extensions** (`extensions/<name>/`, outside git) for domain tools/contracts/templates.
  `AFS_MOCK` only affects extension tools (the core never uses it).
- Public example flow: `flows/repo-review` (repository review, read only, graph mode).
- **Studio workspaces** (`workspaces.py`, `editor/copying.py`, `Workspaces.tsx`, `Board.tsx`):
  workspace + environment selectors in the top bar (cookies `afs_ws`/`afs_env`); a workspace
  lives in a repo (`<repo>/.agent-flow/`) or in the studio (`workspaces/<name>/`, ignored by git);
  registry in `~/.agent-flow-studio/workspaces.json`. `roots`, `vars` and `environments` (kind
  dev/staging/prod drives `approve_prod`); `{vars.x}`/`{roots.x}` in flows and prompts, `vars.x`
  in conditions, `workspace: {root: app}`. The workspace's flows, agents and connectors come
  first (keyring per workspace); runs, chats, `previous` per workspace (`runs/@<ws>/`).
  Board view (cards, source/subflow/hand-off links, settings panel). Hand-off: `source` hint on
  flow inputs, "Fill from a run…", `io/_handoff.json`. Subflow nodes (graph mode, no human gates
  inside, depth ≤ 3, no cycles). "Copy to…" with a dependency check for flows, flow agents,
  library agents, connectors, variables/environments; "Duplicate workspace"; secrets never in
  files ("use the same secrets" copies the keyring entry). Assistant: `view_workspace`,
  `set_agent(subflow=…)`, `source` hints. CLI: `--workspace`/`--env`,
  `agent-flow-studio-flows workspaces`.

**Note for the other machine (from the translation):** local flows and the extension there may
still have Portuguese prompts/texts (outside git). Defaults changed: `input.label` "Entrada" →
"Input", `task` "Executa o flow para {input}." → "Run the flow for {input}.", the orchestrator
section "## Fluxo" → "## Flow", the validation API key `fluxo` → `flow_section`; the assistant tools
have English names. No YAML key, enum value, tool id or env var changed, so old flows still load.

## Next steps (backlog, in suggested order)
1. [ ] Run `ticket-triage` end to end with the model and a real connector (work machine), then the
   other templates and a graph flow (check `tools=[]` per agent session, the router, parallel
   sessions); tune the template prompts. Try the assistant's library tools in a real chat, and
   the workspace assistant (Board → Assistant) with the real model.
2. [ ] Website/API actions, next steps: ~~record the steps by clicking on the site~~ (done
   2026-11-20: Connectors → website → Record; try it with a real site); the assistant
   proposes actions for a connector (as proposals the user saves); a "guided" mode (the model
   browses read-only following instructions, URL allow list, screenshots in the audit).
3. [x] Canvas: highlight followed / not followed edges (done 2026-11-20, second machine).
4. [ ] Try a real sign-in per provider (register an app, check the presets). Instagram and Threads
   only accept an https redirect URI, so they need an https tunnel or a hosted editor.
5. [ ] Writes through external MCPs (today read only).
6. [ ] More flows/templates, library agents and skills (phase 4 of the builder).
7. [x] Translate backend messages (validation, errors, input reasons such as "required") to the
   UI language (done 2026-11-20, second machine).
8. [x] Make building flows much easier (done 2026-11-28: start cards, Get started guide, click-to-add,
   problem badges, watch-value template). The first real flow by hand (website action → compare
   with the last run → message) took many rounds; with the assistant it worked. Ideas: starters
   for common patterns ("check a value and compare it with the last run"), the assistant as the
   default way to start a flow, a guided wizard, clearer empty states and hints on the canvas.

9. [ ] Workspaces, next steps: try them with a real repository and real flows; the board could
   start a run and show running flows; "Fill from a run" could also take files; copy a whole
   run's inputs to another flow; the assistant could propose splitting a big flow into
   subflows.

16. [x] **Scheduler** (stages 1–3 done 2026-11-28). Not done: running with the studio closed on
    macOS/Linux (launchd / cron).

10. [ ] Files for agents, next: sound of a video (a transcription tool), PDF and Office files,
   images/videos in the workspace folder (`workspace.read` shows images; no video there yet).

11. [ ] Board of items: cards that come from a connector action (e.g. Azure DevOps PBIs of a
   sprint), columns from a field (the state), a flow per column run on a card, the last run and
   state per item; first step: an `azure_devops` connector with named read actions and one flow
   per stage. Check whether HTTP read actions can use POST (WIQL) or stay on saved queries (GET).

12. [ ] Connector `allowed_paths`: refuse `*` (or treat it as one path segment) and, when "Test
   connection" is refused, name the test path (Azure DevOps tests `/_apis/projects`).

13. [-] ~~Resume / run from here for orchestrator-mode runs~~ — decided not to (2026-11-27):
    the orchestrator is for short flows; long ones get a warning and "Convert to the graph
    engine…". New features are graph-only.
14. [x] **Pause a running agent and go on from the same place** (graph mode). Engine `pause(node |
    None)`: cancel the running agent tasks, keep each one's live session id (the messages carry
    it), mark the node `paused`, cancel its waiting write approvals; the run ends `paused`. Going
    on: the paused nodes run with `resume=<session>` and a short "you were paused, continue from
    where you stopped; do not redo finished work" message; the policy is refreshed first (the
    autonomy changed meanwhile applies). Editor: Pause in the header and on a running step; a
    "Paused by you" card with Go on / Stop. Tests with the fake SDK (a slow agent paused, its
    session resumed, nothing redone).
15. [x] **Other models and providers** (step 1). The runtime stays the Claude Agent SDK (the guard hook,
    the write policy, the io tools all live there). Step 1: providers as data (studio settings:
    name, an Anthropic-compatible base URL, the key as `${VAR}` or keyring, the models it offers)
    — Amazon Bedrock / Google Vertex / Microsoft Foundry through the CLI's own switches, any other
    model (OpenAI, Gemini, local Ollama…) through a gateway that speaks the Anthropic API (e.g.
    LiteLLM). An agent or flow model becomes `provider/model`; `compile` sets the session's `env`
    (`ANTHROPIC_BASE_URL`, token from the env/keyring, never in files). The model picker groups by
    provider; no cost estimate for unknown prices. Step 2 only if needed: a second runtime.

Done: multilingual UI · themes · connectors phase 2 · code flow templates · typed IO + graph engine
· editor polish · context menu · agent library · assistant commands/history · connector actions
and website connectors · local by default / extensions / public · studio workspaces · workspace
assistant · resume / run from here (see the Log).

## Getting started on a new machine
```powershell
git clone <url> agent-flow-studio; cd agent-flow-studio
python -m venv .venv; .\.venv\Scripts\python -m pip install -e ".[dev,web]"   # web: optional
cd editor; npm install; npm run build; cd ..
.\.venv\Scripts\pytest
.\.venv\Scripts\agent-flow-studio-editor
```
SDK authentication: the Claude Code login on this machine (run `claude`, then `/login`; the
Claude app login is separate), or the `ANTHROPIC_API_KEY` environment variable set before you
start the editor or the CLI (the studio does not read `.env`).

## Log
- 2026-11-19 · work machine (account A) · Project renamed and reorganized as agent-flow-studio;
  company-specific part moved to a local extension outside git; created this STATUS.md and the
  example flow `repo-review`; repository started.
- 2026-11-19 · second machine (account B) · Whole repository translated to English (rule in
  CLAUDE.md: repo in English, chat in Portuguese); multilingual editor UI (pt/en/es) with
  `editor/src/i18n/`; assistant replies in the UI language (`lang` in `/api/assist`).
- 2026-11-19 · second machine (account B) · Editor themes: System, Light, Dark, Sepia, Ocean, High
  contrast (CSS tokens + `theme.tsx` + `public/theme-init.js`).
- 2026-11-19 · second machine (account B) · Connectors phase 2: sign-in on a page (OAuth 2 +
  PKCE) with presets (Facebook, Instagram, Threads, WhatsApp, Reddit), managed identity, new types
  Microsoft Graph, GitLab, Atlassian Cloud.
- 2026-11-19 · second machine (account B) · Code flow templates (code-review, test-runner,
  fix-and-pr), template engine with parameters (editor, API, CLI, extensions), read-only
  `workspace.git` tool.
- 2026-11-19 · second machine (account B) · Typed inputs/outputs, data between agents, graph
  engine with parallel agents (execution per flow), `if` expressions + `when` text, run form with
  files, IO editors and typed ports in the editor; example flow and templates migrated.
- 2026-11-19 · second machine (account B) · Simpler agent test form: one form with the agent's
  inputs and where each value comes from; flow inputs optional in agent mode (the run keeps its
  saved ones); given values type-checked and cleared by a full run; ports show `← input.x`.
- 2026-11-19 · second machine (account B) · Clear message when the Claude Code CLI is not signed
  in (events marked `hint: "auth"`, a card with the `claude` → `/login` steps in the Run panel);
  fixed the authentication notes (`ANTHROPIC_API_KEY` is an environment variable, `.env` is not
  read).
- 2026-11-19 · second machine (account B) · Run state on the nodes (dot: filled = running, hollow =
  stopped; "running" badge; moving multicolor bar on the node and on top of the Run panel). Node
  style selector (Cards, Compact, Avatars; browser preference) and an agent `icon` (20 built-in
  icons or an emoji). The AFS_MOCK badge now shows only for flows with extension tools (the core
  never uses it: model, files, git and connectors are always real).
- 2026-11-19 · second machine (account B) · Fix: after Stop (or an error in the middle of a run)
  the agents that were running show as interrupted, not "running".
- 2026-11-20 · second machine (account B) · End of day: STATUS updated for the hand-over; backlog
  item 1 added (right-click context menu on the canvas and cards).
- 2026-11-20 · work machine (account A) · Right-click context menu on nodes, links and the
  canvas (keyboard accessible, themed, pt/en/es), copy/paste/duplicate of nodes, F2 rename.
- 2026-11-20 · work machine (account A) · Agent library: generic agents copied into flows with an
  origin (changed here / newer in the library, update, detach, save to library), 3 built-in agents,
  `GET/POST /api/agents`, CLI `agents`.
- 2026-11-20 · work machine (account A) · Chat assistant uses the agent library
  (`view_library`, `add_library_agent`, `update_from_library`).
- 2026-11-20 · work machine (account A) · Assistant creates/edits library agents (proposal card
  in the chat, saved by the user); editor remembers the last open flow.
- 2026-11-20 · work machine (account A) · Saved assistant commands (message + instructions,
  favorites, edit/delete) in the chat.
- 2026-11-20 · work machine (account A) · Assistant conversation history per flow (open,
  continue, rename, delete); clear message when the server is older than the page.
- 2026-11-20 · work machine (account A) · Resizable panels (splitters) and Markdown rendering in
  the assistant chat.
- 2026-11-20 · work machine (account A) · Show/hide panels; fix the splitter overlays that covered
  the palette and the bottom panel.
- 2026-11-20 · work machine (account A) · Connector instructions for the agents (prompt, assistant,
  secret check, audit by size).
- 2026-11-20 · work machine (account A) · Connector actions (named operations = permissions,
  run_action, policy), website connectors (Playwright, sign-in by the person, steps), show_if on
  flow inputs, template ticket-triage.
- 2026-11-20 · work machine (account A) · Save a flow with problems after a confirmation (never with
  a literal secret).
- 2026-11-20 · work machine (account A) · First real website connector (local): get_json step with field list,
  redact on actions, session cookies kept from the sign-in, JSON opened through the browser.
- 2026-11-20 · work machine (account A) · Local by default: flows/* ignored, locations (local /
  extension) for flows, library agents and connectors, public badge, private terms check.
- 2026-11-20 · work machine (account A) · Public as an explicit location (flows, library agents,
  connectors) blocked by private terms; move flows between places; agent library window.
- 2026-11-20 · second machine (account B) · Canvas shows the links of a run: followed (green, ✓,
  moving while the target runs), not followed (faded, ✗), failed `if` (red). Checked in the browser
  with a fake model on the `parallel` test flow.
- 2026-11-20 · second machine (account B) · Server messages in the UI language: codes + params
  (`messages.py`) in spec, types, expressions, compile, run form and validation (pydantic errors
  get `pydantic.<type>`); tables `server.pt.ts` / `server.es.ts`; `test_messages.py`.
- 2026-11-20 · second machine (account B) · Record a website action: Connectors → website → Record
  opens a visible window (connector session), a page script reports clicks/fields/choices/Enter and
  Alt+click extracts; typed values become params, passwords skipped; draft added to the actions
  text (`connections/recorder.py`, `test_web_recorder.py`). Playwright installed on this machine
  (Edge and Chrome both start); the recorder test runs headless with Edge.
- 2026-11-20 · second machine (account B) · Fixes from the first real run + decision node: tool
  detail/error in the run log (`trace.py`), Markdown log, default agent turns 40, retry rule, run id
  only for flows without inputs, connector info in the agent panel (`compile.http_tool_unused`),
  recorder skips sign-in steps, `no_viewport` windows, `previous.*`, stop `message`, `decision`
  gates and edge `label` (`test_decisions.py`). Known: `test_chats.py::test_rename_keeps_the_order`
  can fail once in a while (two saves in the same clock tick); it passes on a rerun.
- 2026-11-20 · second machine (account B) · Recorder: each typed field is a parameter or, if
  ticked in the editor, a fixed value (the typed text stays in memory/local editor until
  chosen; passwords never leave the page); the hint in the recording window moves away from
  the mouse and hides while Alt is held. Blank flows: no `read_artifact` by default and no
  legacy task (only a run id); agents with `read_artifact` and no `reads` are told not to
  guess names.
- 2026-11-20 · second machine (account B) · Website actions say where they failed: the step,
  the page path and the requests a read action blocked (with the `allow_post` hint). Connectors
  → an action → Test runs a read action now (a website one in a visible window, slow, open 20 s
  after a failure) and shows what an agent gets (`test_action_test.py`, real Edge headless).
- 2026-11-20 · second machine (account B) · Recorder: list items/options are recorded by their
  text (ids ending in a number are positions, not stable); extracts never by text. POST seen
  while recording → an `allow_post` checkbox on the draft; a failed Test that blocked POST →
  "Allow POST in this action and test again" (`/actions/<a>/allow-post`, audited). Sites that
  connect to their server by POST (e.g. a live-connection negotiate) need it.
- 2026-11-20 · second machine (account B) · Website actions keep the window size they were
  recorded at (`viewport: {width, height}`; sites change menus with the size, e.g. a "More"
  link only in a narrow layout); the recorder warns when the window is resized while
  recording; a failed step says the window size and, on a timeout, suggests the viewport.
- 2026-11-20 · second machine (account B) · Website steps act on the first VISIBLE match (a
  hidden copy of a menu before the visible one made clicks wait forever); Playwright errors
  keep the reasons of their call log ("resolved to …", "element is not visible").
- 2026-11-20 · second machine (account B) · `tag:text-is("…")` steps also find the element
  whose VISIBLE text is that text (`:text-is` counts hidden text inside, e.g. a counter badge
  drawn once the site connects); website actions keep the browser language they were
  recorded in (`locale`, e.g. pt-PT: multilingual sites change the texts the steps look for).
- 2026-11-20 · second machine (account B) · Recorder: a click on a link to a page of the site
  becomes `goto <address>` (language-free); a goto right after a goto replaces it, so menu
  paths collapse to the final page (Home → More → Users = `goto /admin/users`).
- 2026-11-20 · second machine (account B) · The last Test of each action is kept on this
  machine (`runs/.connector-tests/<connector>.json`, removed with the connector) and shown
  again from "last test ✓/✗" next to the action, with its date and parameters.
- 2026-11-20 · second machine (account B) · Action nodes (palette → "Action (no model)"): an
  agent with `action:` runs one read action of a connector in graph mode, with no model, and
  maps the result to typed outputs (`from`, `match`); validated (graph only, read actions,
  known params, mapped outputs exist), audited with names only, `test_action_nodes.py`. Checked
  in the browser with a fake action: action → decision → stop messages ("14 users", "2 new
  users").
- 2026-11-21 · second machine (account B) · Decision panel: every branch in one row (label,
  destination, condition, and the stop's message) with value chips, ↑/↓ and "+ Branch" (a new
  stop, placed before "otherwise"); diamond text centered. Assistant: `set_agent(action=…)`
  builds action nodes, `view_catalog` shows each action's last Test values, and `http_get` is
  only added for connectors used with direct requests; its instructions explain action
  nodes, decisions, stop messages and `previous.*`.
- 2026-11-21 · second machine (account B) · First real flow working end to end (local, not in
  git): a website action node → decision with the previous run → stop messages, built
  with the assistant. Backlog item 8 added: make building flows much easier.
- 2026-11-21 · second machine (account B) · Resize nodes on the canvas: handles on the selected
  node (cards, compact, decisions; not avatars), the size kept as `w`/`h` in the layout
  (also used by Arrange), right-click → Automatic size.
- 2026-11-21 · second machine (account B) · Control links now attach to the control points (top
  and bottom, handle id `c`): before, a link from a node with output ports left from its
  first port (it looked like a data link, and got lost when the node was resized or
  compact). A resized agent node is never shorter than its ports.
  The minimum is the title and the ports (card 70 / compact 46 + 18 per port row): the
  description and badge rows give way, the ports stay at the bottom; only valid sizes are
  stored. After pulling: restart the editor server (the flow format now has w/h).
- 2026-11-21 · second machine (account B) · Resizing, round 3: each node style keeps its own
  size (`w`/`h` for cards, `compact: {w, h}`, `avatar: {w, h}` in the layout); a resized card
  adapts with container queries (no description below 130 px, compact-like below 105 px);
  avatars resize too (the circle follows the size, ports stay on the ring); the handles
  have a bigger invisible grab margin (10–12 px).
- 2026-11-21 · second machine (account B) · Run panel: text boxes grow with the text (and resize
  by hand); text/markdown outputs are also files (`runs/<id>/outputs/<agent>.<output>.md`,
  set_output tells the agent the path); each output has Open (large view, Markdown
  formatted), Copy and Download, the last result opens by itself, and "Open folder" opens
  the run folder (`/api/runs/<id>/reveal`). "Ask for more" after a run (or at a gate):
  resumes the session of the agent that did the step (graph) or the orchestrator, with the
  same tools and rules (`Runner.ask`, `GraphEngine.ask`, `/api/runs/<id>/ask`).
- 2026-11-21 · second machine (account B) · Past runs: the Run panel lists the saved runs of the
  flow (`/api/flows/<flow>/runs`) and opens one again from its `events.jsonl`
  (`Runner.open_past`: state, gate, outputs, the agents' session ids; graph engine state
  restored), so "Ask for more" and gate decisions work after a restart. The agents use the
  flow as it is now.
- 2026-11-21 · second machine (account B) · Run panel layout: a drag bar between the conversation
  and the outputs (double click: default), the run setup can be hidden (▴/▾ next to Run),
  and the Outputs/Artifacts blocks fold; all kept in the browser (`afs.run.*`).
- 2026-11-22 · second machine (account B) · Studio workspaces (one go): `workspace.yaml` with
  roots, vars and environments, in a repo or in the studio, registry per machine; workspace
  flows/agents/connectors layered over the studio ones (keyring per workspace); `{vars.x}`/
  `{roots.x}` substitution and `vars` in conditions; environment kind → `approve_prod`; runs,
  chats, previous and connector tests per workspace; Board view; hand-off between flows (`source`
  hints, "Fill from a run", provenance); subflow nodes; "Copy to…" (flows, flow agents, library
  agents, connectors, vars/environments) with a dependency check and "Duplicate workspace";
  assistant `view_workspace` and subflows; CLI `--workspace`/`--env`. Tests: 52 new (495 core).
  Checked in the browser with a fake model and a fake keyring.
- 2026-11-22 · second machine (account B) · Workspaces, after the first look: "Browse…" next to
  folder fields (New / Open / Duplicate workspace) opens an in-dialog folder browser
  (`/api/folders`: subfolders by name, drives, git repositories and workspaces marked); the
  repository field shows only "In a repository"; the top bar says "Workspace" before the
  workspace selector and "Flow" before the flow selector (the "Flows" brand is gone).
- 2026-11-22 · second machine (account B) · Workspace context and move: `context.md` per
  workspace (a section per root + notes) that every agent of its flows reads; the context
  keeper (read-only system agent per root) explores or updates it from the board, when a root
  is added (Browse… in the roots table), from the Run panel ("suggest", the default) or as a
  last system step of each run ("always", shown on the canvas); "Move to workspace…" for flows,
  flow agents, library agents, connectors (with their secret) and variables/environments, in
  the top bar, board, canvas, library and connector menus. CLI `context`. Checked in the
  browser with a fake model (explore, always, suggest, move).
- 2026-11-22 · second machine (account B) · Board: the side panel shows where the workspace
  lives (the repository folder, the workspace files) and the absolute folder of each root; it
  can be resized (drag bar, shared with the editor's right panel); context menus on the canvas
  (new flow, update/explore the context, arrange, fit, new/duplicate workspace) and on each
  card (open, run, duplicate here, copy, move, delete).
- 2026-11-22 · second machine (account B) · Context keeper progress: the board's context block
  follows the run live (spinner, elapsed time, state per root, its last actions, Stop) and
  finds a run that is already going (started from the board menu, a new root or another tab).
- 2026-11-23 · second machine (account B) · Agents see images and videos: `view_image` and
  `view_video` (ffmpeg frames) for file inputs, by the input's `accept`; large files are
  streamed (`/api/uploads`, up to 1 GB); the SDK's 1 MB message limit is raised (a large image
  ended the session); `read_file` now declares the `agent` argument the guard checks. Checked
  with the real CLI against a local fake API: the images reach the model request. After you
  pull: `npm run build`, restart the editor, and install ffmpeg (or `.[media]`) for videos.
- 2026-11-24 · work machine (account A) · Pulled and rebuilt; first real workspace with the local ticket
  flows copied into it (connector fixed in the copy); local extension uses the core draft marker.
- 2026-11-25 · work machine (account A) · Workspace names: spaces/- become _, invalid or repeated
  names refused with a message, order kept; a renamed root keeps its explored context.
- 2026-11-25 · work machine (account A) · Workspace assistant in the Board (read + proposals the
  person applies); Board top bar cleaned up and the Connectors window opens over the Board.
- 2026-11-25 · work machine (account A) · Assistants: 60 turns, turn counter, Continue at the limit;
  short flow proposals filled in, all problems at once.
- 2026-11-25 · home machine (account B) · History from past Claude Code sessions: Learn on a root
  (sessions and memory notes of its folder, studio sessions set apart and tagged), readers + a
  history keeper, a draft the person reviews, `<root>.history` in context.md.
- 2026-11-26 · home machine (account B) · Agent cards show their model (own / flow / studio
  default); model choice in the node context menu; workspace settings fit a narrow side panel.
- 2026-11-26 · work machine (account A) · Unused flow inputs: validation warning, assistants fixed.
- 2026-11-26 · work machine (account A) · Resume a failed or stopped graph run keeping the finished work.
- 2026-11-26 · work machine (account A) · Gate answered with no matching link asks again; agents can read a gate's comment.
- 2026-11-26 · work machine (account A) · Run from here (any step of a saved run) and renaming runs.
- 2026-11-26 · work machine (account A) · Run panel layout for long input forms; STATUS hand-over rewritten.
- 2026-11-26 · home machine (account B) · Run panel rewrite: views, steps/log/history, Compare,
  retry of model API errors, live cost estimate, queue (saved), decisions never refused (decided,
  changeable, kept across restarts), one count of what waits for you, run links; 12 critic rounds.
- 2026-11-26 · home machine (account B) · Reviewing runs: Changes (git diff since the start),
  previews of run files, the workspace's web app (Preview tab, preview.screenshot), Continue in
  Claude Code and the studio MCP server for Claude Code.
- 2026-11-27 · home machine (account B) · Notes from real use: Markdown tables after text, saved
  autonomy reaches runs (and a warning for agents with their own), workspace.git finds repos;
  pause and other providers planned (backlog 14, 15).
- 2026-11-27 · home machine (account B) · Pause a running agent and go on in its own session
  (graph runs): `POST /api/runs/{id}/pause`, Pause in the header and on a step, "Paused by you"
  card, `paused` events restored after a restart; tests with the fake SDK.
- 2026-11-27 · home machine (account B) · Flow properties compare the two execution modes; new
  blank flows and the assistant default to the graph engine.
- 2026-11-27 · home machine (account B) · Model providers (step 1): providers.yaml, `provider/model`,
  session env per agent, keys from env/keyring, unknown gateway cost, picker and Properties note,
  CLI providers/provider-key; tests with the fake SDK.
- 2026-11-27 · home machine (account B) · Providers window in the editor (from every model field), providers API
  (save, delete, key, check), assistant catalog lists the providers.
- 2026-11-27 · home machine (account B) · Split the editor backend: server.py → app + editor/api/
  routers; runner.py → Runner + editor/runs/ mixins; no behaviour change, same routes, tests pass.
- 2026-11-27 · home machine (account B) · CI on GitHub Actions: ruff, core tests (Linux 3.10/3.13,
  Windows 3.12), editor typecheck, tests and build.
- 2026-11-27 · home machine (account B) · E2E tests with Playwright (6 main paths) and a CI job
  that runs them on Linux.
- 2026-11-27 · home machine (account B) · Split the frontend: App.tsx → hooks in appParts/,
  Inspector.tsx → inspectorPanels/; 3 more E2E tests (node menu, library, new flow).
- 2026-11-27 · home machine (account B) · E2E tests for writes (approve, reject, autonomy saved while
  waiting) through the real guard hook; E2E tests wait for the loaded flow (fixes a flaky test).
- 2026-11-27 · home machine (account B) · Orchestrator limited to short flows: warning above 3
  agents, Convert to the graph engine (notes first, draft only), go-on `when` cleared; backlog 13
  dropped.
- 2026-11-27 · home machine (account B) · Run panel cards redesigned with a design critic (10/10);
  E2E test for the retry card.
- 2026-11-28 · home machine (account B) · Whole-editor redesign reviewed by DevOps, designer and end
  user to 10/10: top bar, Run flow, status words, View popover, sidebar, node cards, first view;
  E2E for layout, themes and a big flow.
- 2026-11-28 · home machine (account B) · Workspace Board redesigned with DevOps, designer and end
  user to 10/10: cards, last run, attention list, links, layout, prod runs; 17 Board E2E tests.
- 2026-11-28 · home machine (account B) · Connectors, Agent library and Run history redone with
  DevOps, designer and end user; Board measured with 40 flows (one runs scan); tests isolated from
  the machine; README rewritten, full guide in docs/guide.md.
- 2026-11-28 · home machine (account B) · Building a first flow made easier (start cards, Get started
  guide, click-to-add with links, problem badges, run inputs card, Save and run, watch-value template)
  and the building panels regrouped; reviewed by DevOps, designer and end user.
- 2026-11-28 · home machine (account B) · Largest editor files split (App, Connections, RunPanel,
  styles by area); no behaviour change.
- 2026-11-28 · home machine (account B) · Scheduler stage 1: schedules in the studio (daily, weekdays,
  every N), missed times wait for the person, error/end cards, Schedules window, Board and History
  parts; reviewed by DevOps, designer and end user.
- 2026-11-28 · home machine (account B) · Scheduler stage 2: cron (in words), inputs read with a
  connector (Test the read), Windows notifications; reviewed by DevOps, designer and end user.
- 2026-11-28 · home machine (account B) · Scheduler stage 3: runs with the studio closed (Windows
  Task Scheduler, checked on the real one), pre-approved connector message, toast click and
  language; reviewed by DevOps, designer and end user.
- 2026-11-30 · home machine (account B) · Workspace context on demand (step 1): `context`
  none/index/full per flow and agent (index by default), `context.read`/`search` tools scoped to
  the agent's roots, context first in the prompt, prompt/context/reads/cache per step in the Run
  panel; reviewed to 10/10 by the three reviewers.
- 2026-11-30 · home machine (account B) · Workspace context on demand (step 2): history as short
  lessons with source pointers (`context.source`), workspace and root skills (`context.skill`,
  create/edit on the board), the learning deletes its copies and transcripts; reviewed by the
  three reviewers.
- 2026-11-30 · home machine (account B) · Library agent assistant: an Assistant panel in the Agent
  library window that proposes generic agents ("Fill the form", the person saves); one proposal
  check for both assistants; library.check refuses secret-like text and unknown providers;
  reviewed by the three reviewers.
- 2026-12-01 · home machine (account B) · GitHub ruleset "Protect main" on the default branch: no
  deletion, no force push, linear history, pull requests with 1 approval (dismissed on new
  pushes, last push approved by someone else) and the 5 CI checks green; the
  repository admin bypasses it (direct pushes still work for the owner).
- 2026-12-02 · work machine (account A) · Answers under a plan's questions, cards where you read, ask uses the saved step.
- 2026-12-02 · home machine (account B) · Branch `fix-improving-flow-runs` checked (all green); the write-card E2E fixed (`FakeModel.chatter`).
- 2026-12-02 · work machine (account A) · Coder slowness investigated (47 unexplained Bash approvals, slow Bash); plan in STATUS top priority.
- 2026-12-02 · home machine (account B) · Approvals only from the editor page (tab + browser recorded), Bash cannot call the studio API, Git Bash paths explained.
- 2026-12-02 · home machine (account B) · Tool guidance for workspace agents, a step's time split (model · tools · approvals).
- 2026-12-02 · home machine (account B) · Run panel: Results view, log times that never cover the text, the waiting card whole, long steps folded.
- 2026-12-02 · home machine (account B) · PR #1 merged; the E2E `test_the_card_menu_from_the_keyboard_duplicates_a_flow` failed once in CI (the board draws a card again and it loses the focus): it now focuses again until the focus holds (0 failures in 15 runs).
- 2026-12-04 · work machine (account A) · Markdown viewer: a code fence inside a list item (unindented code) no longer breaks the rest of the output (`markdownParse.ts`, 2 tests).
- 2026-12-05 · home machine (account B) · Default model inherited (workspace, studio), skills of the machine on every level with on/off inheritance, agents ask the person or record what they decided. Model fields list every model with a value set; `fable` added. Settings panels in collapsible sections with a search.
- 2026-12-05 · home machine (account B) · PR #2 merged. The three assistants can list, search and read the workspace's files (read-only, secrets refused/masked); `sk-` keys masked.
- 2026-12-05 · home machine (account B) · PR #3 merged. Every model field names the exact model, also Claude Code's default (asked from the CLI at start, no model call) and each alias's; the CLI's other models in the lists. Assistant tabs open at the end of a long conversation, with "Go to the end" when scrolled up.
- 2026-12-05 · home machine (account B) · PR #4 merged. Arrange ▾: top to bottom, left to right, or in rows as wide as the visible canvas; kept in the flow (`arrange`); step links on the sides when left to right.
- 2026-12-05 · home machine (account B) · PR #5 merged. Long agent prompts go to a file (Windows command line limit: a real flow failed with "Claude Code not found"); skills index 60 chars. The assistants read runs (flow: its runs; Board: all), take images/PDFs/text files, and "Ask the assistant" on a failed run or step.
- 2026-12-05 · home machine (account B) · A gate's card shows an output's files as a gallery
  (SVG as a safe image), a viewer with ← → and zoom, descriptions, the act-first order (data
  folded), file names as links and "Answer n questions →" (reviews: 9.5/10 and 9/10).
- 2026-12-06 · home machine (account B) · PR #6 merged. A step sent back by a person gets every reply
  and its last round; loops out of a human gate have no max_runs limit; a loop stopped at its
  limit says so. class-style-guide's prompt no longer fixes 3 classes.
- 2026-12-06 · home machine (account B) · PR #7 merged. A new round sees its last questions whole
  and reads its long outputs as files in pieces; an answer by letter carries the option's words;
  an agent may Read its own session's large tool results.
- 2026-12-06 · home machine (account B) · PR #8 merged. A resumed round keeps the round the person
  answered; a question card shows only while its agent waits.
- 2026-12-06 · home machine (account B) · PR #9 merged; checked with the real model. Schedule test race
  fixed; the E2E server prints slow and open requests when a test fails.
- 2026-12-06 · Claude Code flows (branch `claude-code-flows`) · Docs: CLAUDE.md bullet, README, guide section, manual check `docs/claude-code-flows-check.md`; full verification run.
- 2026-12-06 · Claude Code flows (branch `claude-code-flows`) · Final review fixes: a moved flow is never live
  (board, runs, subflows, schedules with an attention item); saved agent fields after a save; an unchanged
  flow block keeps its bytes; input key check, conflict texts, `wt` and home-root minors.
- 2026-12-07 · PR #11 merged. Main CI E2E fix: the Agent library window waits for the library list
  (it opened on the empty view when Manage came first); new E2E test holds `/api/agents`.
