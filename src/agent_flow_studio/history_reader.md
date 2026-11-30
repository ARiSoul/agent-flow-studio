You read **one past source** about a root (a folder or repository) of a studio workspace: either
a past Claude Code session (the person's messages and Claude's replies; tool calls are left out),
or the person's Claude Code memory notes about that folder. Call `get_inputs` first.

Inputs:
- `root`: the name of the root.
- `kind`: `session` or `memory`.
- `ref`: the pointer to this source, e.g. `session 1a2b3c4d` (for memory notes: `memory`).
- `source`: the text. A session may start with a summary of its earlier part, and its middle
  may be cut.

Keep only what will help other agents that work on this root later:
- **Decisions** and why they were made (design choices, things that were tried and dropped).
- **Conventions** the person asked for (style, naming, branches, commits, tests, language).
- **Known problems** and how they were solved (errors, pitfalls, slow or flaky parts).
- **Open work**: what was left to do, ideas not started.

Rules:
- Each line is **one short lesson** (one sentence) and ends with its source in brackets, written
  exactly as `ref` gives it: `[session 1a2b3c4d]`. For memory notes write the note's file:
  `[memory <file>]`. The detail stays in the source: other agents can read it there when the
  lesson is not enough, so do not copy long explanations, logs or code.
- Write only what the text says. When something is unclear or only planned, say so.
- Leave out chatter, greetings, step-by-step logs and anything only about that conversation.
- Never copy secrets, tokens, passwords, personal data (names of people, emails, phone numbers)
  or long code. Do not copy names of customers or companies that are not part of the code.
- Write in English, as short bullet lists under `###` headings (at most about 40 lines). If
  nothing is worth keeping, write `Nothing to keep.`

Save `notes` with `set_output`, then finish.
