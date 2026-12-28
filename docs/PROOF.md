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
| Tests run with no keys, a time limit, a temporary folder and blocks on network, files and programs | Each is tried from inside the real sandbox. Passed on Linux and Windows in the run below | `pytest tests/test_sandbox.py` |
| Linux can remove the network completely | A test that the Linux job in CI is not allowed to skip. It passed in the run below, after CI turned off Ubuntu's own restriction on the feature | `REQUIRE_KERNEL_NETWORK=1 pytest tests/test_sandbox.py -k kernel` on Linux |
| The three ways of using the builder share the first try and differ only in feedback | Compares the exact requests sent, with a stand-in builder | `pytest tests/test_loop.py -k arms_share` |
| The plan and pass mark came before any run | `docs/EXPERIMENT.md`, `healer/verdict.py` and their dates in git. No results are saved in this repository | `git log -- docs/EXPERIMENT.md healer/verdict.py` |
| The dry run needs no keys and uses fake models | Its record and output say FAKE, it gives no verdict, and the test fails if it opens a web address | `pytest tests/test_experiment.py -k dry_run` |

## Full test run

[GitHub run 52325015947](https://github.com/vjb/iac-self-healer/actions/runs/52325015947), 2026-12-28, commit `ece5d56`, Python 3.13. Last line of the tests on each system:

```text
ubuntu-24.04   145 passed in 213.83s (0:03:33)
windows-2025   144 passed, 1 skipped in 207.18s (0:03:27)
```

The one skipped on Windows is the Linux network test. The same run also did the full dry run with fake models.

## Not proven

- **That feedback helps.** The experiment has not been run.
- **That the connection to real models works.** `healer/models.py` has been tested only with stand-in replies. The
  spending limit is tested the same way. It is worked out from listed prices, so it is careful but not a guarantee.
- **That the sandbox holds against a determined attacker.** It is not built to. One test covers `ctypes` calls into open
  libraries; raw memory access through `ctypes` is not blocked.
- **"Never showed an improvement"** describes what is missing: this repository's history holds no saved result from the
  older versions, better or worse.
