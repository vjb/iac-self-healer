"""Three ways of using the same builder, compared on the same first attempt."""

from dataclasses import dataclass
from typing import Any

from healer import sandbox
from healer.feedback import for_builder
from healer.models import Model
from healer.prompts import BUILDER, build_request
from healer.score import Score, score_reply
from healer.suite import RunJob, Suite
from healer.tools import Tools

ARMS = ("one_shot", "plain_retry", "full_loop")


@dataclass(frozen=True)
class Attempt:
    arm: str  # "first" is shared by all three arms
    number: int
    request: str
    reply: str
    score: Score

    def record(self) -> dict[str, Any]:
        hidden = self.score.hidden
        return {
            "arm": self.arm,
            "attempt": self.number,
            "stage": self.score.stage,
            "score": self.score.value,
            "solved": self.score.solved,
            "simulator_gap": self.score.simulator_gap,
            "public_findings": list(self.score.public_findings),
            "hidden_private": hidden and {"passed": hidden.passed, "total": hidden.total, **hidden.detail},
            "request": self.request,
            "reply": self.reply,
        }


def compare_arms(
    task_text: str,
    suite: Suite,
    builder: Model,
    tools: Tools,
    max_attempts: int = 4,
    run_job: RunJob = sandbox.run_job,
) -> tuple[dict[str, bool], list[Attempt]]:
    """One shot is the first attempt. If it fails, both retry arms carry on from it separately.

    Both retry arms stop at the first solved attempt and have the same number of tries. The only
    difference is what the builder is told: nothing in plain_retry, the feedback in full_loop.
    """

    def attempt(arm: str, number: int, request: str) -> Attempt:
        reply = builder.ask(BUILDER, request)
        return Attempt(arm, number, request, reply, score_reply(reply, suite, tools, run_job))

    first = attempt("first", 1, build_request(task_text))
    attempts = [first]
    solved = dict.fromkeys(ARMS, first.score.solved)
    if first.score.solved:
        return solved, attempts

    for arm in ("plain_retry", "full_loop"):
        last = first
        for number in range(2, max_attempts + 1):
            if arm == "plain_retry":
                request = build_request(task_text)
            else:
                request = build_request(task_text, last.reply, for_builder(last.score))
            last = attempt(arm, number, request)
            attempts.append(last)
            if last.score.solved:
                solved[arm] = True
                break
    return solved, attempts
