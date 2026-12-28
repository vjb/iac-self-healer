"""Get hidden tests from the test writer, and refuse them until they prove they can tell right from wrong."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from healer import sandbox
from healer.models import Model
from healer.prompts import TEST_WRITER, test_request
from healer.tasks import Task
from healer.template import extract

EMPTY = {
    "AWSTemplateFormatVersion": "2010-09-09",
    "Resources": {"Placeholder": {"Type": "AWS::CloudFormation::WaitConditionHandle"}},
}
WRITER_TRIES = 3

RunJob = Callable[[dict[str, Any]], sandbox.SandboxResult]


@dataclass(frozen=True)
class Suite:
    """Validated hidden tests. Only score.py may read `code`."""

    task_id: str
    code: str = field(repr=False)
    tests: tuple[str, ...] = field(repr=False)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.code.encode()).hexdigest()


def problems(code: str, task: Task, run_job: RunJob = sandbox.run_job) -> tuple[list[str], tuple[str, ...]]:
    """Why these tests can't be trusted (an empty list means they can), and the test names."""
    faults = list(task.mutants)
    templates = [EMPTY, task.reference, *task.mutants.values()]
    result = run_job({"mode": "tests", "tests": code, "templates": templates})
    if result.status != "ok":
        return [f"The tests did not finish: {result.status}."], ()
    empty, right, *wrong = [run["outcomes"] for run in result.answer["runs"]]
    if not right or not empty:
        return ["No tests were collected. Check the syntax and the imports."], ()
    if "error" in empty.values():
        return ["A test hit an error in its setup instead of failing an assertion."], ()
    found = [
        f"{name} passes on an empty template, so it proves nothing. Assert that the resource exists first."
        for name, outcome in empty.items()
        if outcome != "failed"
    ]
    found += [
        f"{name} rejects a correct template. It is too strict or wrong."
        for name, outcome in right.items()
        if outcome != "passed"
    ]
    found += [
        f"No test notices this fault: {fault}"
        for fault, outcomes in zip(faults, wrong, strict=True)
        if outcomes and all(outcome == "passed" for outcome in outcomes.values())
    ]
    return found, tuple(sorted(right))


def write_suite(
    task: Task, writer: Model, note: Callable[[dict[str, Any]], None], run_job: RunJob = sandbox.run_job
) -> Suite | None:
    """Ask for tests until they hold up, or return None after WRITER_TRIES.

    `note` gets each draft as it arrives and then what was wrong with it, for the private record.
    """
    code, found = "", []  # type: str, list[str]
    for number in range(1, WRITER_TRIES + 1):
        reply = writer.ask(TEST_WRITER, test_request(task.text, code, found))
        code = extract(reply)
        note({"task": task.id, "try": number, "draft": code})
        found, names = problems(code, task, run_job)
        note({"task": task.id, "try": number, "problems": found})
        if not found:
            return Suite(task.id, code, names)
    return None
