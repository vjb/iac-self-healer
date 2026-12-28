# Evidence

Each row says what the README claims, what backs it, and how to see it for yourself. Tests that use a stand-in prove the
logic, not the service behind it.

| Claim | Evidence | Check it |
|---|---|---|
| The builder never sees anything from the hidden tests | A test in which hidden tests print, warn, fail and crash with a marker word, using the real tools and sandbox. The marker reaches the private record and none of the builder's requests | `pytest tests/test_loop.py -k nothing_from` |
| A hidden failure becomes one fixed sentence | `healer/feedback.py`, and a test that one failure and total failure read the same | `pytest tests/test_loop.py -k fixed_sentence` |
| Hidden tests must fail on empty, pass on a right answer and catch planted faults | Seven weak or broken suites are refused. The ten hand-written suites are accepted | `pytest tests/test_suite.py` |
| The ten known answers pass the public tools | Real cfn-lint, cfn-guard and moto | `pytest tests/test_suite.py -k reference` |
| A missing or broken tool stops the run | Missing linter, missing guard, crashed linter, unreadable output, broken rules file | `pytest tests/test_tools.py` |
| A failed build, a crash, a timeout or no collected tests scores zero | Stand-in tools and sandbox | `pytest tests/test_loop.py -k "score or collected"` |
| Tests run with no keys, a time limit, a temporary folder and blocks on network, files and programs | Each is tried from inside the real sandbox. Passed on Windows on 2026-12-28 | `pytest tests/test_sandbox.py` |
| Linux can remove the network completely | A test that the Linux job in CI is not allowed to skip. CI has not run yet, so this is not shown so far | `REQUIRE_KERNEL_NETWORK=1 pytest tests/test_sandbox.py -k kernel` on Linux |
| The three ways of using the builder share the first try and differ only in feedback | Compares the exact requests sent, with a stand-in builder | `pytest tests/test_loop.py -k arms_share` |
| The plan and pass mark came before any run | `docs/EXPERIMENT.md`, `healer/verdict.py` and their dates in git. No results are saved in this repository | `git log -- docs/EXPERIMENT.md healer/verdict.py` |
| The dry run needs no keys and uses fake models | Its record and output say FAKE, it gives no verdict, and the test fails if it opens a web address | `pytest tests/test_experiment.py -k dry_run` |

## Full test run

Windows 10, Python 3.13, 2026-12-28, commit `4a6c87b`. Run in two parts to keep each one short. The skipped test is the
Linux network one.

```text
$ python -m pytest -q tests/test_experiment.py tests/test_loop.py
..............................                                           [100%]
30 passed in 116.26s (0:01:56)

$ python -m pytest -q tests/test_suite.py tests/test_sandbox.py tests/test_tools.py tests/test_template.py
..........................................s............................  [100%]
70 passed, 1 skipped in 274.70s (0:04:34)
```

## Not proven

- **That feedback helps.** The experiment has not been run.
- **That the connection to real models works.** `healer/models.py` has been tested only with stand-in replies. The
  spending limit is tested the same way.
- **That the sandbox holds against a determined attacker.** It is not built to. One test covers `ctypes` calls into open
  libraries; raw memory access through `ctypes` is not blocked.
- **"Never showed an improvement"** describes what is missing: this repository's history holds no saved result from the
  older versions, better or worse.
