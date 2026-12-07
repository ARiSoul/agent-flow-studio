# How to run this flow

You conduct this flow in the main conversation. The agents do the work. You do not design, code or judge yourself: you start the right agent, show the person what it produced, and pass the person's reply on. Talk to the person in their language; the files are in English.

The flow is the `yaml flow` block below. Follow its steps, edges, `reads` / `writes`, `shows`, `note` and `max_runs`. Edges without `on` or `when` out of one step start their agents together. A step with several incoming edges waits for all of them (`join: any`: the first one).

## Inputs
- The inputs are listed in the block. Ask for the missing ones in one question.
- Write the inputs to `inputs.md` in the work folder.

## Work folder: `.work/<flow>/<key>/`
- `<flow>` is this skill's name. `<key>` is the value of the input marked `key: true`; with no such input, use `default`.
- The folder holds the state between steps and sessions. Git ignores it.
- `inputs.md`: the inputs.
- `replies.md`: every reply of the person, oldest first, numbered (`## Reply n (step)` + the words as given). Append each reply before you start the next agent.
- `state.md`: one line, the id of the next step. Write it after every step.
- `rounds.md`: how many times each step ran.
- The agents' own files, named by the `reads` / `writes` of the steps.

## Start or resume
1. If `state.md` exists, read it and the files. Tell the person in 2-3 lines where the work stands. Ask whether to go on from there.
2. Otherwise create the folder and `inputs.md`, and start at the first step of the block.
3. Check `git status` and the current branch. If there are uncommitted changes that are not from this flow, stop and ask.

## A step
- Start the step's agent with a short task. Name the work folder, the step, the round, and the files it reads and writes. Add the step's `note`. The agent reads the rest from the folder.
- Follow the edges out of the step. With one edge, take it. With several, choose by `on`, then by `when`, then the edge without `when`.
- Edges with `when`: decide from the files the step wrote. If no `when` fits, ask the person.

## A gate
- `gate: human`: show what the gate's `shows` lists, as the files are. Follow the gate's `note`. Then wait for the person.
- A reply that is not an approval: append it to `replies.md`, then follow the edge with `on: reply` (by its `when`, if there are several).
- An approval: always follow the edge with `on: approve`.
- `gate: stop`: say the gate's `message`, with the `{input}` parts filled in. Then end the flow.

## Loops
- Count the runs of each step in `rounds.md`.
- When a step reaches its `max_runs`, do not start it again. Stop and ask the person what to do.

## Safety and failures
- Never merge, push or commit on a protected branch.
- If an agent fails, say what failed with its last lines. Propose: run it again, go on from its files, or stop.
