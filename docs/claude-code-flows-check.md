# Claude Code flows: manual check with a real model

CI never runs a real model. Do this check by hand after a change to the rules text, the block
format or the files the studio writes. Use a project that has a skill which conducts a review loop
of several subagents (the test fixture `tests/fixtures/claude_code/skills/review-loop/` has the
same shape).

1. Convert the skill. In the studio, open the flow of that project. Replace the skill's prose with
   the rules and block form: choose **Add** for the conducting rules. Put the old prose in the free
   text or in step notes. Save.
2. Run `claude` in the project root. Check that `/<skill-name>` is listed.
3. Start the skill on work that already exists in `.work/<flow>/<key>/`. Check that:
   - it reads `state.md` and says where the work stands;
   - it starts the right subagent, and names the files from the block's `reads` and `writes`;
   - at the review step it shows the score and the subscores table, then asks you.
4. While it runs, open the flow in the studio. Check that the canvas matches the block. Edit a
   `note`, then Save. Check that Claude Code reads the new note at its next step.

Write the result in `STATUS.md`.
