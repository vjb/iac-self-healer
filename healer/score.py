"""Score one reply. The stages run in order and the first failure ends it with a score of zero."""

from dataclasses import dataclass, field
from typing import Any

from healer import sandbox, template
from healer.suite import RunJob, Suite
from healer.tools import Tools


@dataclass(frozen=True)
class Hidden:
    """What the hidden tests said. For the run's private record, never for the builder."""

    passed: int
    total: int
    detail: dict[str, Any] = field(repr=False)


@dataclass(frozen=True)
class Score:
    stage: str  # where it stopped: "parse", "lint", "rules", "deploy", "hidden" or "solved"
    public_findings: tuple[str, ...] = ()  # made without the hidden tests anywhere near
    hidden: Hidden | None = None
    simulator_gap: bool = False
    template: dict[str, Any] | None = None

    @property
    def value(self) -> float:
        return self.hidden.passed / self.hidden.total if self.hidden and self.hidden.total else 0.0

    @property
    def solved(self) -> bool:
        return self.stage == "solved"


def score_reply(reply: str, suite: Suite, tools: Tools, run_job: RunJob = sandbox.run_job) -> Score:
    parsed, failed = check_public(reply, tools, run_job)
    if failed is not None or parsed is None:
        assert failed is not None
        return failed

    result = run_job({"mode": "tests", "tests": suite.code, "templates": [parsed]})
    run = result.answer["runs"][0] if result.status == "ok" else {"outcomes": {}, "messages": {}}
    outcomes = run["outcomes"]
    # Compare with the names seen when the suite was validated: a test that vanished counts as failed.
    passed = sum(outcomes.get(name) == "passed" for name in suite.tests)
    detail = {"status": result.status, **run}
    hidden = Hidden(passed, len(suite.tests), detail)
    solved = bool(suite.tests) and passed == len(suite.tests)
    return Score("solved" if solved else "hidden", hidden=hidden, template=parsed)


def check_public(
    reply: str, tools: Tools, run_job: RunJob = sandbox.run_job
) -> tuple[dict[str, Any] | None, Score | None]:
    """Everything that needs no hidden test. Returns the template, or the failing score."""
    try:
        parsed = template.from_reply(reply)
    except template.TemplateError as error:
        return None, Score("parse", (str(error),))
    if errors := tools.lint(parsed):
        return parsed, Score("lint", tuple(errors), template=parsed)
    if broken := tools.guard(parsed):
        return parsed, Score("rules", tuple(broken), template=parsed)
    result = run_job({"mode": "deploy", "templates": [parsed]})
    if result.status != "ok":
        return parsed, Score(
            "deploy", (f"The simulated deployment ended early: {result.status}.",), template=parsed
        )
    deploy = result.answer["deploy"]
    if not deploy["ok"]:
        gap = deploy["simulator_gap"]
        return parsed, Score(
            "deploy", (f"Simulated deployment failed: {deploy['error']}",), simulator_gap=gap, template=parsed
        )
    return parsed, None
