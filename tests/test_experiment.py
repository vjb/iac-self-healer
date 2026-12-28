import http.client
import json
import urllib.error

import pytest
from conftest import TASKS

from healer import experiment
from healer.fake import FakeTestWriter
from healer.models import Budget, BudgetExceeded, ChatModel, ModelError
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
    """A real ChatModel at $1 a million tokens, with stand-in answers. An exception in the list is raised."""
    made = ChatModel("m", "https://example.invalid", "KEY", 1.0, 1.0, 1000, budget)

    def post(body):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    made._post = post
    return made


ANSWER = {"choices": [{"message": {"content": "hi"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 20}}
WORST = (200 + 1000) / 1e6  # empty texts: the allowance for wrapping, and the longest reply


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


def test_the_price_the_service_states_wins_if_higher():
    budget = Budget(1, 10)
    model(budget, [{**ANSWER, "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.5}}]).ask("", "")
    assert budget.spent_usd == 0.5


@pytest.mark.parametrize("lost", [TimeoutError(), http.client.IncompleteRead(b"{"), ValueError("not JSON")])
def test_a_lost_connection_is_charged_in_full_and_ends_the_run(lost):
    budget = Budget(1, 10)
    with pytest.raises(ModelError):
        model(budget, [lost]).ask("", "")
    assert budget.spent_usd == pytest.approx(WORST)


def test_the_worst_case_counts_bytes_not_characters():
    text = "\u6f22" * 1000 + "\ud800"  # three bytes each, and half a character, which a reply can contain
    worst = (3003 + 200 + 1000) / 1e6
    with pytest.raises(BudgetExceeded):
        model(Budget(worst * 0.999, 10), [ANSWER]).ask("", text)
    assert model(Budget(worst * 1.001, 10), [ANSWER]).ask("", text) == "hi"


@pytest.mark.parametrize("bad", [None, -1, "12", True, float("nan"), float("inf"), 10**400, [1]])
@pytest.mark.parametrize("name", ["prompt_tokens", "completion_tokens", "cost"])
def test_figures_that_make_no_sense_count_at_the_worst_case(name, bad):
    budget = Budget(1, 10)
    assert model(budget, [{**ANSWER, "usage": {**ANSWER["usage"], name: bad}}]).ask("", "") == "hi"
    expected = {"prompt_tokens": (200 + 20) / 1e6, "completion_tokens": (10 + 1000) / 1e6, "cost": WORST}
    assert budget.spent_usd == pytest.approx(expected[name])


@pytest.mark.parametrize("answer", [[], None, {"choices": []}, {"choices": ["x"]}, {**ANSWER, "choices": None}])
def test_an_answer_without_a_reply_is_charged_and_ends_the_run(answer):
    budget = Budget(1, 10)
    with pytest.raises(ModelError):
        model(budget, [answer]).ask("", "")
    assert budget.spent_usd > 0


def test_a_reply_that_breaks_the_limit_is_kept_and_stops_the_run():
    budget, entries = Budget(1, 10), []
    chat = model(budget, [{**ANSWER, "usage": {**ANSWER["usage"], "cost": 1.5}}])
    chat.record = entries.append
    with pytest.raises(BudgetExceeded, match="over the limit"):
        chat.ask("", "")
    assert (entries[-1]["event"], entries[-1]["reply"], entries[-1]["usd"]) == ("reply", "hi", 1.5)


def test_every_try_is_recorded_before_it_is_sent_and_never_with_the_key(monkeypatch):
    monkeypatch.setenv("KEY", "stand-in-key")
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    entries = []
    cut_off = {**ANSWER, "choices": [{"message": {"content": "hal"}, "finish_reason": "length"}]}
    refusals = [urllib.error.HTTPError("", code, "", None, None) for code in (429, 503)]
    answers = [*refusals, cut_off, {"error": "bad key stand-in-key"}]
    chat = model(Budget(1, 10), answers)
    chat.record = entries.append
    post = chat._post

    def checked(body):
        assert entries[-1]["event"] == "request"
        return post(body)

    chat._post = checked
    assert chat.ask("be brief", "hello") == "hal"
    with pytest.raises(ModelError) as failure:
        chat.ask("", "")
    assert [(entry["id"], entry["event"]) for entry in entries] == [
        (1, "request"), (1, "error"), (2, "request"), (2, "error"), (3, "request"), (3, "reply"),
        (4, "request"), (4, "error"),
    ]  # fmt: skip
    assert (entries[0]["system"], entries[0]["user"]) == ("be brief", "hello")
    assert [entries[1]["error"], entries[3]["error"]] == ["HTTP 429", "HTTP 503"]
    assert entries[1]["usd"] == 0 < entries[3]["usd"]
    assert entries[5]["finish_reason"] == "length"
    assert "stand-in-key" not in json.dumps(entries) + str(failure.value)


@pytest.mark.parametrize(("limit", "key"), [(5.91, "k"), (0, "k"), (float("nan"), "k"), (5, "")])
def test_a_real_run_needs_a_key_and_a_limit_under_the_ceiling(monkeypatch, limit, key):
    monkeypatch.setenv("OPENROUTER_API_KEY", key)
    with pytest.raises(ValueError):
        experiment.real_budget(experiment.settings(), limit)


def test_reaching_the_limit_keeps_the_record_and_gives_no_result(tmp_path):
    """The real run path with stand-in replies: enough calls for the hidden tests and one template."""
    task = TASKS[1]
    tests = FakeTestWriter(TASKS).ask("", task.text)
    template = json.dumps({"Resources": {"Q": {"Type": "AWS::SQS::Queue"}}})
    budget = Budget(max_usd=5.0, max_calls=2)
    writer = model(budget, [{**ANSWER, "choices": [{"message": {"content": tests}, "finish_reason": "stop"}]}])
    builder = model(
        budget, [{**ANSWER, "choices": [{"message": {"content": template}, "finish_reason": "length"}]}]
    )
    out = tmp_path / "run"
    summary = experiment.run(
        [task], writer, builder, fake=False, repeats=1, max_attempts=4, out=out, budget=budget
    )
    assert summary["verdict"].startswith("INCOMPLETE")
    assert (summary["calls"], summary["spent_usd"]) == (2, 0.0001)
    assert summary["cut_off_replies"] == 1
    calls, drafts = (
        [json.loads(line) for line in (out / name).read_text(encoding="utf-8").splitlines()]
        for name in ("calls.jsonl", "hidden_tests.jsonl")
    )
    assert [(call["id"], call["event"], call.get("reply")) for call in calls] == [
        ("test_writer-1", "request", None),
        ("test_writer-1", "reply", tests),
        ("builder-1", "request", None),
        ("builder-1", "reply", template),
    ]
    assert drafts[0]["draft"] in tests
    assert drafts[-1]["accepted"] is True
    assert json.loads((out / "summary.json").read_text(encoding="utf-8")) == summary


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
