# Working on this project

It scores AI-written CloudFormation templates and tests whether sending errors back helps. Python 3.12 or later.

## Where things are

| Path | What it holds |
|---|---|
| `healer/template.py` | Reads a model's reply into a plain template |
| `healer/tools.py` | cfn-lint and cfn-guard |
| `healer/sandbox.py`, `healer/worker.py` | The limited process that runs hidden tests; `worker.py` runs inside it |
| `healer/suite.py` | Asks for hidden tests and refuses weak ones |
| `healer/score.py`, `healer/feedback.py` | The stages, and the only text the builder gets back |
| `healer/loop.py`, `healer/experiment.py`, `healer/verdict.py` | The three arms, the run and the pass mark |
| `healer/fake.py`, `samples/` | FAKE models and hand-written tests for the dry run |
| `tasks/`, `rules/` | Ten tasks with answers and faults; the house rules |
| `.claude/skills/add-benchmark-task/SKILL.md` | Procedure for adding a self-proving benchmark task and hidden test suite |

## Commands

    pip install -e ".[dev]"
    python -m healer get-guard
    ruff check . && ruff format --check . && mypy
    pytest -q
    python -m healer dry-run

`python -m healer run` costs money. Never start it without the owner's yes to a stated limit.

## Rules that must hold

1. The builder never gets anything from the hidden tests: no names, counts, messages or text. All feedback goes through
   `feedback.py`.
2. A missing or broken tool stops the run. It never becomes a score or a skipped check, and tests never skip for it.
3. No tests collected, a crash or a timeout scores zero.
4. Hidden tests count only after they fail on an empty template, pass on the correct one and catch every fault.
5. Model-written tests run only in the sandbox. Templates are data and are never executed.
6. House rules appear in `prompts.py` for every arm. A rule seen only in feedback would favour the full loop.
7. Fake runs say FAKE in the output and the saved record, and never give a verdict.
8. `docs/EXPERIMENT.md` and `healer/verdict.py` agree, and don't change after a real run starts.

## Adding a task

Copy a file in `tasks/` following [`.claude/skills/add-benchmark-task/SKILL.md`](.claude/skills/add-benchmark-task/SKILL.md). Give the task in words, a correct template, and at least three faults, each breaking one stated requirement. Add hand-written tests with the same name in `samples/hidden_tests/`. `pytest tests/test_suite.py` checks that the answer passes the public checks and the tests catch every fault.
