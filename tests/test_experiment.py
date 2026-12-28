import json

import pytest
from conftest import TASKS

from healer import experiment
from healer.models import Budget, BudgetExceeded, ChatModel
from healer.verdict import judge, sign_flip_p


def solved(first, plain, loop, tasks=10):
    """Three repeats a task; each argument is how many tasks that arm always solves."""
    return {
        str(n): [{"one_shot": n < first, "plain_retry": n < plain, "full_loop": n < loop}] * 3
        for n in range(tasks)
    }


def test_sign_flip_by_hand():
    assert sign_flip_p([1, 1, 1]) == 1 / 8
    assert sign_flip_p([0, 0]) == 1.0
    assert sign_flip_p([-1, -1]) == 1.0


@pytest.mark.parametrize(
    ("data", "gaps", "verdict"),
    [
        (solved(2, 3, 8), 0, "PASS"),
        (solved(2, 3, 7), 0, "NOT SHOWN"),  # four tasks better: p = 1/16
        (solved(2, 5, 5), 0, "NOT SHOWN"),
        (solved(2, 8, 3), 0, "NOT SHOWN"),
        (solved(0, 3, 8), 0, "INCONCLUSIVE"),
        (solved(10, 10, 10), 0, "INCONCLUSIVE"),
        (solved(2, 2, 7, tasks=7), 0, "INCONCLUSIVE"),
        (solved(2, 3, 8), 10, "INCONCLUSIVE"),
        ({}, 0, "INCONCLUSIVE"),
    ],
)
def test_pass_mark(data, gaps, verdict):
    assert judge(data, 100, gaps)["verdict"] == verdict


def model(budget, answers):
    made = ChatModel("m", "https://example.invalid", "KEY", 1.0, 1.0, 1000, budget)
    made._post = lambda body: answers.pop(0)
    return made


ANSWER = {"choices": [{"message": {"content": "hi"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 20}}


def test_spending_stops_before_the_limit():
    budget = Budget(max_usd=0.0015, max_calls=10)
    chat = model(budget, [ANSWER, {**ANSWER, "usage": None}, ANSWER])
    assert chat.ask("", "") == "hi"
    assert budget.spent_usd == pytest.approx(30 / 1e6)
    chat.ask("", "")  # no usage given, so the dearest case is assumed
    with pytest.raises(BudgetExceeded):
        chat.ask("", "")
    assert budget.calls == 2


def test_calls_are_limited():
    with pytest.raises(BudgetExceeded):
        model(Budget(100, 0), []).ask("", "")


def test_the_two_models_must_differ(tmp_path):
    text = experiment.SETTINGS.read_text(encoding="utf-8")
    path = tmp_path / "same.toml"
    path.write_text(text.replace("anthropic/claude-haiku-5.5", "openai/gpt-5.6-terra"))
    with pytest.raises(ValueError, match="different"):
        experiment.settings(path)


def test_estimate_counts_the_most_calls_possible():
    most = experiment.estimate(TASKS, experiment.settings())["most"]
    assert most["test_writer"]["calls"] == 10 * 3
    assert most["builder"]["calls"] == 10 * 3 * (1 + 3 + 3)


def test_dry_run_is_labelled_fake_and_claims_nothing(tmp_path, monkeypatch, tools):
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: pytest.fail("a dry run must not call out"))
    summary = experiment.dry_run(TASKS[1:3], tmp_path / "run")
    assert summary["fake_models"] is True
    assert "FAKE" in summary["verdict"]
    assert "gain_over_plain_retry" not in summary
    lines = (tmp_path / "run" / "attempts.jsonl").read_text(encoding="utf-8").splitlines()
    assert all(json.loads(line)["fake_models"] is True for line in lines)
    assert [json.loads(line)["stage"] for line in lines] == [
        "hidden",
        "solved",
        "solved",
        "rules",
        "solved",
        "solved",
    ]
