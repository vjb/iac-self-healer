"""Hidden tests must earn trust before they count. Everything here uses the real sandbox and moto."""

import pytest
from conftest import TASKS, fake_sandbox

from healer.fake import FakeTestWriter
from healer.models import ModelError
from healer.suite import problems, write_suite
from healer.template import extract, to_json


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_every_reference_passes_the_public_checks(task, tools):
    from healer.score import check_public

    _, failed = check_public(to_json(task.reference), tools)
    assert failed is None, failed


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_every_sample_suite_tells_right_from_wrong(task):
    code = extract(FakeTestWriter(TASKS).ask("", task.text))
    found, names = problems(code, task)
    assert found == []
    assert names


@pytest.mark.parametrize(
    ("code", "problem"),
    [
        ("def test_nothing():\n    assert True\n", "proves nothing"),
        ("def test_impossible():\n    assert False\n", "rejects a correct template"),
        ("x = 1\n", "No tests were collected"),
        ("def test_broken(:\n", "No tests were collected"),
        ("def test_a(stack):\n    assert stack.of_type('AWS::S3::Bucket')\n", "No test notices this fault"),
        ("def test_a(no_such_fixture):\n    assert False\n", "error in its setup"),
        ("import pytest\n@pytest.mark.xfail\ndef test_a():\n    assert False\n", "rejects a correct template"),
    ],
)
def test_weak_or_broken_suites_are_refused(task, code, problem):
    found, _ = problems(code, task)
    assert any(problem in item for item in found), found


def test_a_task_without_valid_tests_is_dropped_after_three_tries(task):
    class Writer:
        name = "stub"
        asked = 0

        def ask(self, system, user):
            self.asked += 1
            return "```python\nx = 1\n```"

    writer = Writer()
    notes = []
    assert write_suite(task, writer, notes.append, fake_sandbox({})) is None
    assert writer.asked == 3
    assert [note["try"] for note in notes if "draft" in note] == [1, 2, 3]


def test_drafts_are_kept_when_the_writer_fails_part_way(task):
    replies = ["```python\nx = 1\n```"]

    class Writer:
        name = "stub"

        def ask(self, system, user):
            if not replies:
                raise ModelError("lost")
            return replies.pop()

    notes = []
    with pytest.raises(ModelError):
        write_suite(task, Writer(), notes.append, fake_sandbox({}))
    assert notes[0]["draft"].strip() == "x = 1"
    assert notes[1]["problems"]
