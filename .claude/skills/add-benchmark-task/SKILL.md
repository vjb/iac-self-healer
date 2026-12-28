---
name: add-benchmark-task
description: Add a CloudFormation benchmark task, reference template, planted fault mutants, and self-proving hidden pytest suite to iac-self-healer without leaking hidden test details to the builder.
---

# Add a Benchmark Task Whose Hidden Tests Prove Themselves

Work from the repository root. Never run `python -m healer run` (paid API calls) without explicit approval; all validation below runs offline.

## 1. Create `tasks/<NN>_<slug>.yaml`

Follow `tasks/01_versioned_bucket.yaml`:
- `task`: plain-English specification stating every required AWS resource property and constraint.
- `reference`: minimal valid CloudFormation YAML that satisfies `task`, passes `cfn-lint`, passes every house rule in `rules/` (`cfn-guard`), and deploys cleanly in `moto`.
- `mutants`: **at least three** planted faults (`fault`, `path` starting **under** `Resources` — e.g. `[LogicalId, Properties, ...]`, never `[Resources, ...]` — and `set` to replace a value or omit `set` to delete the key), each breaking one stated requirement from `task`. `healer/tasks.py` raises `ValueError` if a mutant's `set` leaves the reference unchanged.

## 2. Write `samples/hidden_tests/<NN>_<slug>.py`

Each `test_*` function receives the `stack` fixture inside the locked worker (`healer/worker.py`) and is checked by `problems()` in `healer/suite.py` against `[EMPTY, task.reference, *task.mutants.values()]`:
1. **Must fail (not error!) on `EMPTY`:** `EMPTY` contains only a `Placeholder` `WaitConditionHandle`. If a test raises `IndexError` or `KeyError` during setup instead of failing an `assert`, `suite.py` rejects the suite (`"A test hit an error in its setup"`). Always start resource lookups with `found = stack.of_type("AWS::..."); assert found, "no ..."`.
2. **Must pass on `reference`:** every `test_*` function must pass on `task.reference`.
3. **Must catch every mutant:** for every entry in `mutants`, at least one `test_*` must fail (`"No test notices this fault"` otherwise).

## 3. Pitfalls from `LESSONS.md` and `AGENTS.md`

- **Missing tools must fail, never skip (`LESSONS.md` #1):** ensure `cfn-guard` is present (`python -m healer get-guard`) before running tests.
- **Normalize IAM policy shapes (`LESSONS.md` #4):** AWS permits single-statement `Statement` dicts as well as lists; check both shapes if inspecting raw template properties.
- **Zero hidden-test leakage (`AGENTS.md` Rule 1):** `healer/feedback.py` sends only one fixed sentence when hidden tests fail — never expose test names, counts, or assertion messages to the builder.

## 4. Verify offline

```sh
ruff check . && ruff format --check . && mypy
pytest tests/test_suite.py -q
python -m healer dry-run
```
