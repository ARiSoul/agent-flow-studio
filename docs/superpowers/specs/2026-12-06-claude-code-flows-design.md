# Flows that live in Claude Code — design

Date: 2026-12-06. Status: draft for review.

## Intent and why

The person designs agent flows in the studio: agents, their models, the steps, the human
approvals, the loops. Running them in the studio's own engine has cost too much: every new
need (rounds through a gate, long outputs, resumes, retries) became engine work, and a real
flow (`class-rules-creator`) stalled in it. The same flow, written by hand as Claude Code
files (four subagents + a conducting skill, in `bugs-in-the-box`), runs well in Claude Code.

The person's decision: **one direction of truth, Claude Code wins.** Claude Code is the
execution engine. It runs the flow, finds inconsistencies, makes corrections and changes, and
its files are the rules. The studio is the reference and the visual view: it shows and edits
those same files, and every change Claude Code makes appears in the studio.

What the person keeps wanting from the studio (their words, earlier in the conversation):
design flows, define agents and their models, optimise token spend, see the flow visually,
reuse flows and agents where only inputs and outputs change.

## Goals

1. A flow has **one copy**: Claude Code files in a workspace root. No `flow.yaml` for it.
2. The studio **reads** those files and draws the flow (steps, agents, models, gates, loops).
3. The studio **writes** those files when the person edits in the canvas or the inspector.
4. A change on disk (by Claude Code, by hand, by git) **reloads** in the studio. When the
   studio has unsaved edits of the same flow, the disk wins: the studio shows what changed and
   offers to discard its edits (never to overwrite the disk silently).
5. Agents are **reusable**: one agent file used by several flows; each flow says per step which
   files the agent reads and writes, so only the inputs and outputs change.
6. An existing studio flow **converts once** to the new form ("Move to Claude Code"), with a
   report of what has no equivalent.

## Non-goals

- Running flows in the studio. Claude Code runs them (`/flow-name` in a Claude Code session).
- The run viewer (per-step state, model, tokens, cost from Claude Code transcripts): the next
  project, designed apart. This design only keeps it possible (fixed work folder, state file).
- Connectors, action nodes, subflows, external MCPs, `auto` autonomy, schedules and
  provider-prefixed models (`bedrock/...`) in the new form. They have no Claude Code equivalent
  today; a flow that needs them stays a studio flow.
- Merging free prose. The studio rewrites only the parts it owns (below); it never rewrites
  text a person or Claude Code wrote around them.

## Anti-goals (a failure even if it works)

- Two copies of a flow that can drift (an export that is edited on both sides).
- The studio silently overwriting a change Claude Code made.
- Generated prose that repeats the flow block in words: it diverges from the block.
- Files that Claude Code cannot use without the studio.

## Constraints

- Claude Code formats (verified with the CLI's `stream-json` init event, which lists the
  `agents`, `skills` and `slash_commands` it found):
  - subagent: `.claude/agents/<name>.md`, frontmatter `name`, `description`, `tools` (comma
    list), `model` (`sonnet` · `opus` · `haiku` · `fable` · `inherit`); body = system prompt.
  - skill: `.claude/skills/<name>/SKILL.md`, frontmatter `name`, `description`; invocable as
    `/<name>`; other files in the skill folder are allowed.
- Repository rules stay: everything in English, public repo (a flow in a public repo is public;
  private flows live in roots outside git or in `extensions/`), no secrets in files, the
  assistant never sets `auto`, rule 7 (guard hook, `dontAsk`, `setting_sources=[]`) for every
  session the studio itself starts.
- The studio's own engine and its current flows keep working (frozen: bug fixes only).

## Approaches

**A — The studio reads and writes the Claude Code files as the only copy (chosen).**
Agents exist only as `.claude/agents/*.md`. The flow is a `SKILL.md` with fixed conducting
rules and a structured flow block that Claude Code reads as it is. The studio keeps apart only
what is visual (positions). Existing flows convert once.
Trade-off: the flow format must be small enough for a model to follow from the block alone, so
some studio features drop out; in return there is nothing to sync and Claude Code's changes are
the truth by construction.

**B — Export and import (rejected).** The studio keeps `flow.yaml` as its copy, exports Claude
Code files, and imports changes back. Two copies, so they drift; an import has to merge prose
Claude Code wrote into a structured file. It goes against "Claude Code is the source of truth".

**C — Claude Code files generated on each run, never edited (rejected in conversation).** Keeps
the studio as the truth; Claude Code's corrections would be lost on the next generation.

The person chose A ("Avança com A").

## The design

### Files of a flow (in one workspace root)

```
<root>/.claude/agents/<agent>.md              one per agent (shared between flows)
<root>/.claude/skills/<flow>/SKILL.md         the flow: frontmatter + conducting rules + flow block
<root>/.claude/skills/<flow>/studio.json      visual only: node positions, arrange, collapsed
<root>/.work/<flow>/<key>/                    run state (written by Claude Code, ignored by git)
```

A flow is "a studio flow in Claude Code form" when its `SKILL.md` has exactly one fenced block
with the info string `yaml flow`. Skills without it are ordinary skills; the studio lists them
as today and does not draw them.

### SKILL.md

```markdown
---
name: class-rules-creator
description: <when to use it — Claude Code picks the skill by this text>
---

<!-- studio:rules v1 — conducting rules, kept by the studio -->
# How to run this flow
...fixed text, the same in every flow (below)...
<!-- /studio:rules -->

<free text: notes for the conductor, written by the person or Claude Code; never rewritten>

```yaml flow
...the flow block...
```
```

The studio owns three parts and rewrites only them: the frontmatter keys `name` and
`description`, the marked rules section, and the flow block. Everything else in the file is
kept byte for byte (other frontmatter keys, the free text, its order). If the file has no rules
section, the studio does not add one on its own; it shows "conducting rules missing" with an
"Add" button.

### The conducting rules (fixed text, versioned)

Written once in the studio (`builder/cc_rules.md`), the same for every flow, so they can be
tested and improved in one place. Content, from what worked in the hand-made skill:

- You conduct in the main conversation; agents do the work; you do not design, code or judge.
- Inputs: ask for the missing ones in one question; write them to `inputs.md`.
- Work folder `.work/<flow>/<key>/` (`key` = the flow block's `key` input, else `default`):
  `inputs.md`, `replies.md` (every reply of the person, numbered, oldest first), `state.md`
  (the next step's id), `rounds.md` (runs per step), and the agents' files.
- Start or resume: if `state.md` exists, say where the work stands and ask to go on.
- A step: start its agent with a short task naming the work folder, the step and the files it
  reads and writes; the agent reads the rest from the folder.
- A gate: show what the gate lists, wait; append the reply to `replies.md`; follow the edge
  that matches the reply. An approval always follows the approve edge.
- Edges with `when`: decide from the files named; with no match, ask the person.
- Loops: count runs per step in `rounds.md`; at the step's `max_runs`, stop and ask.
- Write `state.md` after every step. Never merge, push or commit on a protected branch.
- An agent that fails: say what failed with its last lines; propose run again, go on, or stop.

The version line (`studio:rules v1`) lets the studio offer "Update the rules" when its text is
newer; it never updates them by itself (Claude Code may have edited them — the person decides).

### The flow block

```yaml
version: 1
title: Class rules creator
inputs:
  species: {type: choice, options: [ant, spider, cockroach, bee], key: true,
            description: "The species whose new classes get rules"}
  notes: {type: text, optional: true}
  target: {type: number, default: 9.5}
steps:
  design:
    agent: class-rules-designer
    reads: [inputs.md, replies.md]
    writes: [rules.json, rules_review.md, questions.md, decisions.md, status.md]
    note: "Show questions.md as it is and 3 lines of rules_review.md."
  approve_rules:
    gate: human
    shows: [questions.md, rules_review.md]
  build:
    agent: class-rules-builder
    reads: [inputs.md, rules.json, decisions.md, critic.md, replies.md]
    writes: [round.md, change_summary.md, balance_report.md, test_report.md]
    max_runs: 12
  critic:
    agent: class-rules-critic
    writes: [critic.md]
  review_round:
    gate: human
    shows: [critic.md, change_summary.md]
  finish:
    agent: class-rules-finisher
    writes: [report.md, classes_entry.json]
  review_finish:
    gate: human
    shows: [report.md]
  done:
    gate: stop
    message: "The rules are on branch class-rules/{species}. Nothing was merged or pushed."
edges:
  - {from: design, to: approve_rules}
  - {from: approve_rules, to: build, on: approve}
  - {from: approve_rules, to: design, on: reply}
  - {from: build, to: critic}
  - {from: critic, to: review_round}
  - {from: review_round, to: build, on: reply, label: another round}
  - {from: review_round, to: design, on: reply, when: "the person asks to change the rules"}
  - {from: review_round, to: finish, on: approve}
  - {from: finish, to: review_finish}
  - {from: review_finish, to: finish, on: reply}
  - {from: review_finish, to: done, on: approve}
```

Rules of the block (validated by the studio; Claude Code only reads it):

- `steps` is ordered; the first step is the start. A step is an **agent step** (`agent`) or a
  **gate** (`gate: human | stop`). `decision` gates become edges with `when` on the step before.
- `agent` names a file in `.claude/agents/` of the same root, or `~/.claude/agents/` (user
  level). Model and tools come from the agent file, never from the block.
- `reads` / `writes` are file names in the work folder. They are what makes one agent reusable:
  two flows use the same agent with different files. `note` is a short extra instruction for
  that use.
- Edges: `on` = `approve` or `reply` (only out of a human gate), `when` = natural language,
  `label` = canvas text. Several edges out of a step: the conductor picks by `on`, then `when`,
  then the one without `when`.
- **Parallel branches:** several edges out of an agent step with no `on` and no `when` = the
  conductor starts those agents together (Claude Code runs subagents in parallel). A step with
  several incoming edges waits for all of them (`join: any` = the first). This keeps graph flows
  such as `parallel` movable.
- `note` is allowed on gates too (what to show, what to recommend), so flow-specific conductor
  behaviour lives in the block, not in free text.
- `max_runs` (default 3, max 20) per agent step.
- Inputs: `text · number · choice · bool · path`, `optional`, `default`, `options`,
  `description`; one input may be `key: true` (names the work subfolder).

### Agents

The agent file is the only definition of an agent: the studio's inspector edits its
`description`, `model`, `tools` and body. The tools picker offers the Claude Code tool names
(`Read, Glob, Grep, Edit, Write, Bash`, plus `WebFetch, WebSearch`); the studio's read-only
default is kept as the default selection (`Read, Glob, Grep, Write`, where `Write` is needed
for the agent's own work files). The model field offers the CLI aliases and the fixed ids that
`cli_models` already lists.

Inside a Claude Code flow, the agent picker lists the agent files of the roots plus
`~/.claude/agents/` (the studio's agent library window is unchanged in this project). "Use in
this flow" adds a step that names the agent; "Make a copy" writes a new agent file. Editing a shared
agent shows "used by n flows" before saving.

### The studio as a view and editor

- **Scan:** each root of the current workspace, `.claude/skills/*/SKILL.md` with a flow block,
  plus `.claude/agents/*.md`. These flows appear on the Board and in the flow picker next to
  the studio flows, with a "Claude Code" tag.
- **Draw:** steps → nodes (agent nodes show the agent's name and model from its file; gates as
  today), edges with their labels, `max_runs` on looping steps. Positions from `studio.json`;
  missing positions come from the auto layout.
- **Edit:** canvas and inspector changes write the owned parts of the files on Save (agent
  files and SKILL.md together). The YAML writer keeps the block's key order and comments where
  it can (ruamel round-trip).
- **Watch:** the server watches the files of the open flow (polling the mtime every 2 s is
  enough). A change reloads the flow. With unsaved studio edits, the editor shows "Changed in
  Claude Code" with the diff of the owned parts and two buttons: "Discard my edits" (default)
  and "Keep mine and save over it" (asks again, names what will be lost).
- **Validate:** agent files exist and parse, tool names are known, models are known, every
  edge names a step, a human gate has an `approve` edge, no step is unreachable, `key` on at
  most one input. Problems show as today (badges, Problems tab). A file Claude Code broke shows
  as one problem with the parse error; the flow is drawn from the last good read, read-only.
- **The assistants:** the flow assistant proposes changes to the block and the agent files (as a
  draft, the person saves), never `auto`, the same as today.
- **Run:** "Run in Claude Code" copies `/<flow> <inputs>` and, where the studio can, opens a
  terminal in the root with `claude` (`claude_sessions.open_terminal`). The studio does not run
  the flow.

### Converting an existing studio flow ("Move to Claude Code")

From the Flow menu. A plan first (nothing written), then the person confirms:

- each agent → `.claude/agents/<flow>-<agent>.md` (prompt body, `model` from the model chain
  as an alias where possible, tools mapped: `workspace.read|glob|grep` → `Read|Glob|Grep`,
  `edit|write` → `Edit|Write`, `bash` and `git` → `Bash`, `io.*` → work-folder files);
- the agent's typed `inputs`/`outputs` → `reads`/`writes` file names (`<name>.md`, or `.json`
  for object types), with the types listed in the step `note`;
- gates → gate steps; `decision` → `when` edges; `if` expressions → `when` text (shown in the
  plan for the person to check); `max_runs` kept;
- unsupported parts listed in the plan: connectors, action nodes, subflows, external MCPs,
  `auto`, provider models, `show_if`, retry, context modes, schedules. A flow with any of them
  can still be moved, but the plan says what is lost; or it stays a studio flow.
- the old `flow.yaml` stays where it is, marked `moved_to: <root>/.claude/skills/<flow>`, and
  the studio opens the new form from then on.

### Golden test

The hand-made `class-rules-creator` in `bugs-in-the-box` (four agents + skill, commit 3630da9)
is the reference: its agents are already in the target form; its `SKILL.md` is rewritten into
the rules + block form above, and a Claude Code session must run it the same way (design →
approve → build → critic → round → finish → review). The real-model run is a **manual
acceptance check** (a checklist in the plan), never in CI. Its flow-specific behaviour (start the
builder again once if a report is missing, recommend approval at the target, check
`git status` first, show the subscores table) goes into step and gate `note`s or the generic
rules where it is generic. Unit tests check that reading and writing the files keeps the free
text byte for byte.

### User-level agents

Agents in `~/.claude/agents/` are shown and usable but **read-only** in the studio (they are
outside every workspace). "Make a copy" writes a project agent. A project agent with the same
name shadows the user one (as in Claude Code); the studio shows "shadows a user agent".
"Used by n flows" counts the flows of the current workspace only.

## Decided by the person after the review

- **Safety:** the person's own Claude Code permissions plus the conducting rules. The studio
  generates no `settings.json` and no hook. CLAUDE.md rules 1, 6 and 7 apply to the studio's
  own engine and the sessions it starts; the docs say so, and the Move plan warns that the
  studio's approvals and autonomy do not travel with the flow.
- **Scope of this project:** only flows moved with "Move to Claude Code" (see, edit, watch,
  validate, move). New flow, templates, the agent library window and the assistants'
  `propose_flow` stay as they are; making the Claude Code form the default is a later project.
- **Where:** only workspaces with roots. With several roots, the person picks one in the Move
  plan. The scan also reads `extensions/<name>/.claude/`. A save into a root that is a public
  repo (the studio's own) runs the `private_terms.txt` check (rule 8).

## Calls I made (to check)

- The file layout, the `yaml flow` block format, the marked rules section and `studio.json`.
- Agents keep model and tools in their file only; the block never repeats them.
- `reads`/`writes`/`note` per step as the reuse mechanism.
- Disk wins on conflict, "Discard my edits" is the default.
- Converted agents are named `<flow>-<agent>` to avoid clashes in `.claude/agents/`.
- Polling every 2 s instead of a file-system watcher library.
- The studio engine is frozen, not removed.
- Parallel branches and joins in the block; `note` on gates; the `review_finish` gate.
- The golden test is a manual check with a real model, out of CI.
- User-level agents are read-only in the studio.

## Left to the builder

- The exact text of the conducting rules (start from the hand-made skill; test with a real
  session).
- YAML round-trip details, the diff view, the polling code, where the scan is cached.
- How the Board shows Claude Code flows next to studio flows.
