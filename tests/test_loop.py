"""Scoring, the wall between tests and builder, and the three arms."""

import pytest
from conftest import TASKS, NoFindings, fake_sandbox

from healer.feedback import HIDDEN_FAILED, for_builder
from healer.loop import compare_arms
from healer.score import Score, score_reply
from healer.suite import Suite
from healer.template import to_json
from healer.tools import ToolError

GOOD = '{"Resources": {"Q": {"Type": "AWS::SQS::Queue"}}}'
SUITE = Suite("t", "unused", ("test_a", "test_b"))


class ScriptedBuilder:
    name = "stub"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.seen = []

    def ask(self, system, user):
        self.seen.append(system + "\n" + user)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


@pytest.mark.parametrize(
    ("outcomes", "status", "value", "solved"),
    [
        ({"test_a": "passed", "test_b": "passed"}, "ok", 1.0, True),
        ({"test_a": "passed", "test_b": "failed"}, "ok", 0.5, False),
        ({"test_a": "passed", "test_b": "skipped"}, "ok", 0.5, False),
        ({"test_a": "passed"}, "ok", 0.5, False),  # a test that vanished is not a pass
        ({}, "ok", 0.0, False),
        ({}, "timeout", 0.0, False),
        ({}, "crashed", 0.0, False),
    ],
)
def test_hidden_score(outcomes, status, value, solved):
    score = score_reply(GOOD, SUITE, NoFindings(), fake_sandbox(outcomes, status))
    assert (score.value, score.solved) == (value, solved)


def test_no_collected_tests_can_never_be_a_pass():
    score = score_reply(GOOD, Suite("t", "", ()), NoFindings(), fake_sandbox({}))
    assert (score.value, score.solved) == (0.0, False)


def test_a_reply_that_does_not_build_scores_zero_and_runs_no_hidden_test():
    def explode(job):
        raise AssertionError("must not run")

    assert score_reply("no template here", SUITE, NoFindings(), explode).value == 0.0


def test_a_missing_tool_stops_the_run():
    class Missing(NoFindings):
        def lint(self, template):
            raise ToolError("gone")

    with pytest.raises(ToolError):
        score_reply(GOOD, SUITE, Missing(), fake_sandbox({}))


def test_hidden_failures_become_one_fixed_sentence():
    one = score_reply(GOOD, SUITE, NoFindings(), fake_sandbox({"test_a": "passed", "test_b": "failed"}))
    none = score_reply(GOOD, SUITE, NoFindings(), fake_sandbox({}))
    assert for_builder(one) == for_builder(none) == HIDDEN_FAILED


def test_long_feedback_is_cut():
    text = for_builder(Score("lint", tuple(f"finding {n} " + "x" * 5000 for n in range(40))))
    assert len(text) < 7000 and "and 30 more" in text


def test_nothing_from_the_hidden_tests_reaches_the_builder(tools):
    """Real tools and sandbox. Hidden tests shout a marker in every way they can; the builder never sees it."""
    marker = "ZEBRA"
    task = TASKS[1]
    code = f"""
import sys, warnings
print("{marker}-import")
def test_{marker}_name(stack):
    print("{marker}-stdout"); print("{marker}-stderr", file=sys.stderr)
    warnings.warn("{marker}-warning")
    assert False, "{marker}-message"
def test_{marker}_crash(stack):
    raise RuntimeError("{marker}-error")
"""
    suite = Suite(task.id, code, (f"test_{marker}_name", f"test_{marker}_crash"))
    builder = ScriptedBuilder(to_json(task.reference))
    solved, attempts = compare_arms(task.text, suite, builder, tools, max_attempts=2)
    assert not any(solved.values())
    assert [item.score.stage for item in attempts] == ["hidden"] * 3
    assert marker in str([item.record() for item in attempts])  # the private record does keep it
    assert HIDDEN_FAILED in builder.seen[-1]
    assert not any(marker.lower() in seen.lower() for seen in builder.seen)


def test_the_arms_share_the_first_try_and_differ_only_in_feedback():
    builder = ScriptedBuilder("nothing useful")
    solved, attempts = compare_arms("Build a queue.", SUITE, builder, NoFindings(), 4, fake_sandbox({}))
    assert [(item.arm, item.number) for item in attempts] == [
        ("first", 1),
        ("plain_retry", 2), ("plain_retry", 3), ("plain_retry", 4),
        ("full_loop", 2), ("full_loop", 3), ("full_loop", 4),
    ]  # fmt: skip
    assert not any(solved.values())
    first, *plain = builder.seen[:4]
    assert plain == [first] * 3
    assert all("no CloudFormation template" in seen for seen in builder.seen[4:])


def test_a_right_first_try_ends_it():
    builder = ScriptedBuilder(GOOD)
    good = fake_sandbox({"test_a": "passed", "test_b": "passed"})
    solved, attempts = compare_arms("t", SUITE, builder, NoFindings(), 4, good)
    assert all(solved.values()) and len(attempts) == 1
