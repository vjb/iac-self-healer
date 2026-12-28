"""Run the comparison in docs/EXPERIMENT.md and keep the raw record."""

import json
import os
import subprocess
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from healer import sandbox
from healer.fake import FakeBuilder, FakeTestWriter
from healer.loop import compare_arms
from healer.models import Budget, BudgetExceeded, ChatModel, Model, ModelError
from healer.prompts import BUILDER, TEST_WRITER, build_request, test_request
from healer.suite import WRITER_TRIES, write_suite
from healer.tasks import Task
from healer.template import to_json
from healer.tools import Tools
from healer.verdict import judge

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = ROOT / "experiment.toml"


def settings(path: Path = SETTINGS) -> dict[str, Any]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    if data["test_writer"]["model"] == data["builder"]["model"]:
        raise ValueError("The test writer and the builder must be different models.")
    return data


def real_budget(config: dict[str, Any], max_usd: float) -> Budget:
    """The limit asked for, but never above the ceiling in experiment.toml."""
    if not 0 < max_usd <= config["ceiling_usd"]:
        raise ValueError(f"--max-usd must be above 0 and at most {config['ceiling_usd']}, set in experiment.toml.")
    for role in ("test_writer", "builder"):
        if not os.environ.get(config[role]["key_variable"]):
            raise ValueError(f"{config[role]['key_variable']} is not set, so no call was made.")
    return Budget(max_usd, config["max_calls"])


def real_models(config: dict[str, Any], budget: Budget) -> tuple[ChatModel, ChatModel]:
    def make(role: str) -> ChatModel:
        part = config[role]
        return ChatModel(
            part["model"], part["url"], part["key_variable"], part["usd_per_million_input"],
            part["usd_per_million_output"], part["max_output_tokens"], budget,
        )  # fmt: skip

    return make("test_writer"), make("builder")


@dataclass
class Recorded:
    """Saves every request and reply the moment it arrives, so a run that stops early loses nothing."""

    model: Model
    role: str
    save: Callable[[str, dict[str, Any]], None]

    def __post_init__(self) -> None:
        self.name = self.model.name

    def ask(self, system: str, user: str) -> str:
        reply = self.model.ask(system, user)
        usage = getattr(self.model, "usage", None)
        record = {"role": self.role, "model": self.name, "system": system, "user": user, "reply": reply}
        self.save("calls.jsonl", {**record, "usage": usage[-1] if usage else None})
        return reply


def run(
    tasks: list[Task],
    writer: Model,
    builder: Model,
    *,
    fake: bool,
    repeats: int,
    max_attempts: int,
    out: Path,
    budget: Budget | None = None,
) -> dict[str, Any]:
    tools = Tools()
    versions = tools.check_installed()
    trial = sandbox.run_job({"mode": "deploy", "templates": [tasks[0].reference]})
    if trial.status != "ok":
        raise sandbox.SandboxError(f"the sandbox does not work here: {trial.log[-500:]}")
    out.mkdir(parents=True)
    started = datetime.now(UTC)

    def save(name: str, record: dict[str, Any]) -> None:
        with open(out / name, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps({"fake_models": fake, **record}) + "\n")

    solved: dict[str, list[dict[str, bool]]] = {}
    counts = {"attempts": 0, "simulator_gaps": 0}
    stopped = None
    try:
        _run_all(
            tasks,
            Recorded(writer, "test_writer", save),
            Recorded(builder, "builder", save),
            tools, repeats, max_attempts, save, solved, counts,
        )  # fmt: skip
    except (BudgetExceeded, ModelError) as error:
        stopped = str(error)

    if fake:
        judged: dict[str, Any] = {"verdict": "NONE: FAKE MODELS. This run only shows that the checks work."}
    elif stopped:
        judged = {"verdict": f"INCOMPLETE: {stopped}. An unfinished run gives no result."}
    else:
        judged = judge(solved, counts["attempts"], counts["simulator_gaps"])
    summary = {
        "fake_models": fake,
        "started": started.isoformat(timespec="seconds"),
        "seconds": round((datetime.now(UTC) - started).total_seconds()),
        "commit": _commit(),
        "test_writer": writer.name,
        "builder": builder.name,
        "repeats": repeats,
        "max_attempts": max_attempts,
        "tools": versions,
        "network_removed_by_kernel": trial.answer["network_removed_by_kernel"],
        "limit_usd": budget and budget.max_usd,
        "spent_usd": budget and round(budget.spent_usd, 4),
        "calls": budget and budget.calls,
        **counts,
        "solved": solved,
        **judged,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8", newline="\n")
    return summary


def _run_all(
    tasks: list[Task],
    writer: Model,
    builder: Model,
    tools: Tools,
    repeats: int,
    max_attempts: int,
    save: Callable[[str, dict[str, Any]], None],
    solved: dict[str, list[dict[str, bool]]],
    counts: dict[str, int],
) -> None:
    # Every suite is written, checked and frozen before the builder is asked for anything.
    suites = {}
    for task in tasks:
        suite, history = write_suite(task, writer)
        save("hidden_tests.jsonl", {"task": task.id, "sha256": suite and suite.sha256, "tries": history})
        print(f"{task.id}: hidden tests {'accepted' if suite else 'REJECTED, task left out'}", flush=True)
        if suite:
            suites[task.id] = suite

    for repeat in range(1, repeats + 1):
        for task in tasks:
            if task.id not in suites:
                continue
            result, made = compare_arms(task.text, suites[task.id], builder, tools, max_attempts)
            solved.setdefault(task.id, []).append(result)
            for item in made:
                counts["attempts"] += 1
                counts["simulator_gaps"] += item.score.simulator_gap
                save("attempts.jsonl", {"task": task.id, "repeat": repeat, **item.record()})
                print(f"{task.id} {item.arm} {item.number}: {item.score.stage}", flush=True)


def _commit() -> str:
    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)  # noqa: S607
        return done.stdout.strip()

    try:
        return git("rev-parse", "HEAD") + (" with uncommitted changes" if git("status", "--porcelain") else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def dry_run(tasks: list[Task], out: Path) -> dict[str, Any]:
    return run(tasks, FakeTestWriter(tasks), FakeBuilder(tasks), fake=True, repeats=1, max_attempts=4, out=out)


def estimate(tasks: list[Task], config: dict[str, Any]) -> dict[str, Any]:
    """Calls, tokens and dollars before a real run. Makes no calls.

    "Likely" assumes 1.5 tries per test suite, half of first replies wrong, two more tries in each retry
    arm, and replies of `likely_output_tokens`. "Most" assumes every try is used and every reply is as
    long as allowed.
    """
    repeats, extra = config["repeats"], config["max_attempts"] - 1
    chars_per_token = 3.5

    def cost(role: str, calls: float, tokens_in: float, tokens_out: float) -> dict[str, float]:
        part = config[role]
        usd = tokens_in * part["usd_per_million_input"] + tokens_out * part["usd_per_million_output"]
        return {
            "calls": round(calls), "input_tokens": round(tokens_in),
            "output_tokens": round(tokens_out), "usd": round(usd / 1e6, 2),
        }  # fmt: skip

    def tokens(text: str) -> float:
        return len(text) / chars_per_token

    n = len(tasks)
    test_first = sum(tokens(TEST_WRITER + test_request(t.text, "", [])) for t in tasks) / n
    build_first = sum(tokens(BUILDER + build_request(t.text)) for t in tasks) / n
    template = sum(tokens(to_json(t.reference)) for t in tasks) / n
    result = {}
    for name, suite_tries, wrong, more in (
        ("likely", 1.5, 0.5, 2.0),
        ("most", float(WRITER_TRIES), 1.0, float(extra)),
    ):

        def out(role: str, name: str = name) -> float:
            return float(config[role]["likely_output_tokens" if name == "likely" else "max_output_tokens"])

        # A second try also carries the previous reply and up to about 1,500 tokens of findings.
        visible = {"likely": 1.0, "most": 2.0}[name]
        retry_in = build_first + template * visible + 1500 * (visible - 0.5)
        firsts, retries = n * repeats, n * repeats * wrong * more
        writer_calls = n * suite_tries
        result[name] = {
            "test_writer": cost(
                "test_writer", writer_calls, writer_calls * test_first + n * (suite_tries - 1) * 2500,
                writer_calls * out("test_writer"),
            ),
            "builder": cost(
                "builder", firsts + 2 * retries, (firsts + retries) * build_first + retries * retry_in,
                (firsts + 2 * retries) * out("builder"),
            ),
        }  # fmt: skip
    return result
