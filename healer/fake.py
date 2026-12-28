"""FAKE models for the dry run. They replay prepared text, so a dry run says nothing about real models.

They exist to push every stage of the real checking code. Both retry arms are scripted to do equally
well, so that the output can't be mistaken for a finding.
"""

import json
from pathlib import Path

from healer.tasks import Task

SAMPLES = Path(__file__).resolve().parent.parent / "samples" / "hidden_tests"

# What the first reply looks like for each task. Tasks not listed are right first time.
FIRST_REPLY = {
    "02_orders_queue": "hidden",
    "03_sessions_table": "rules",
    "04_alerts_topic": "lint",
    "05_nightly_report": "prose",
    "06_two_zone_network": "never",
    "07_web_firewall": "hidden",
    "08_reader_role": "hidden",
    "09_upload_events": "rules",
}


class FakeTestWriter:
    name = "FAKE-test-writer"

    def __init__(self, tasks: list[Task]):
        self.tasks = tasks

    def ask(self, system: str, user: str) -> str:
        task = next(task for task in self.tasks if task.text in user)
        return f"```python\n{(SAMPLES / f'{task.id}.py').read_text(encoding='utf-8')}```"


class FakeBuilder:
    name = "FAKE-builder"

    def __init__(self, tasks: list[Task]):
        self.tasks = tasks
        self.calls: dict[str, int] = {}

    def ask(self, system: str, user: str) -> str:
        task = next(task for task in self.tasks if task.text in user)
        self.calls[task.id] = self.calls.get(task.id, 0) + 1
        kind = FIRST_REPLY.get(task.id, "right")
        if kind == "right" or (self.calls[task.id] > 1 and kind != "never"):
            return _fenced(task.reference)
        if kind == "prose":
            return "Here is how I would approach it. First, think about the requirements."
        if kind in ("hidden", "never"):
            return _fenced(next(iter(task.mutants.values())))
        extra = {"Type": "AWS::S3::Bucket"}
        if kind == "lint":
            extra = {"Type": "AWS::S3::Bukkit"}
        return _fenced({**task.reference, "Resources": {**task.reference["Resources"], "Extra": extra}})


def _fenced(template: dict[str, object]) -> str:
    return f"```json\n{json.dumps(template, indent=1)}\n```"
