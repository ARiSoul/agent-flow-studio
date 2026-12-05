"""An agent's questions to the person and its assumptions (`io.ask_person`, `io.note_assumption`).

The guard hook calls the run's asker: a question waits in the Run panel like a write approval
(event `question`; the answer is event `answer` and a line in decisions.jsonl, by the person).
With the studio closed (headless) nobody can answer: the agent is told so at once. Pause cancels
the questions of the paused agents, Stop every question. An assumption is event `assumption`.
"""
from __future__ import annotations

import asyncio
from typing import Any

from ...policy import Asker, QuestionRequest
from ...tools.ask import DECIDE
from .model import Run, RunError


class QuestionsMixin:
    runs: dict[str, Run]

    def _asker(self, run: Run) -> Asker:
        runner = self

        class _RunAsker(Asker):
            async def ask(self, req: QuestionRequest) -> str | None:
                ev = {"id": req.id, "agent": req.agent, "question": req.question,
                      "options": req.options, "why": req.why}
                if getattr(runner, "headless", False):  # a scheduled run with the studio closed
                    runner._emit(run, {"type": "question", **ev})  # type: ignore[attr-defined]
                    runner._emit(run, {"type": "answer", "id": req.id,  # type: ignore[attr-defined]
                                       "agent": req.agent, "by": "nobody"})
                    return None
                fut: asyncio.Future[str] = asyncio.get_running_loop().create_future()
                run.questions[req.id] = (req, fut)
                runner._emit(run, {"type": "question", **ev})  # type: ignore[attr-defined]
                try:
                    return await fut
                finally:
                    run.questions.pop(req.id, None)

            def note(self, agent: str | None, decision: str, evidence: str) -> None:
                runner._emit(run, {"type": "assumption", "agent": agent,  # type: ignore[attr-defined]
                                   "decision": decision, "evidence": evidence})

        return _RunAsker()

    def answer_question(self, run_id: str, qid: str, answer: str, decide: bool = False,
                        client: dict[str, str] | None = None) -> Run:
        """The person answers (or lets the agent decide)."""
        run = self.get(run_id)  # type: ignore[attr-defined]
        item = run.questions.get(qid)
        if item is None:
            raise RunError(404, "the question does not exist or was already answered")
        req, fut = item
        text = answer.strip()
        if not decide and not text:
            raise RunError(422, "write an answer, or let the agent decide")
        by = "agent" if decide else "person"
        self._log_decision(run, {  # type: ignore[attr-defined]
            "type": "question", "agent": req.agent, "question": req.question,
            "answer": None if decide else text, "decision": "decide" if decide else "answer",
            "by": "person", **({"client": client} if client else {})})
        self._emit(run, {"type": "answer", "id": qid, "agent": req.agent,  # type: ignore[attr-defined]
                         "by": by, **({} if decide else {"answer": text})})
        if not fut.done():
            fut.set_result(DECIDE if decide else text)
        return run

    def _cancel_questions(self, run: Run, agents: set[str] | None, why: str) -> None:
        """Questions that end unanswered (the step was paused, the run stopped)."""
        for qid, (req, fut) in list(run.questions.items()):
            if (agents is None or req.agent in agents) and not fut.done():
                fut.cancel()
                self._emit(run, {"type": "answer", "id": qid, "agent": req.agent,  # type: ignore[attr-defined]
                                 "by": "nobody", "note": why})

    def _questions_waiting(self, run: Run) -> list[dict[str, Any]]:
        return [{"kind": "question", "dismissed": False, "label": req.question[:120]}
                for req, fut in run.questions.values() if not fut.done()]
