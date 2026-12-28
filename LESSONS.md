# Lessons

Links marked "old" point to the last version before the rewrite, commit `58e1049`.

**1. A skipped check looks like a passed one.** The [old scorer](https://github.com/vjb/iac-self-healer/blob/58e1049/src/evaluators.py#L103-L104)
logged a warning and carried on when AWS's `sam` tool was missing. The top score then fell short of the mark that
started the final check, so that check never ran either. Found by reading the code. Now a missing or broken tool
[stops the run](healer/tools.py).

**2. A memory nobody reads.** The old loop saved each failure to a database so later prompts could learn from it. It
[saved them without a cluster label](https://github.com/vjb/iac-self-healer/blob/58e1049/src/data_loader.py#L197-L201),
while the lookup asked [only for labelled ones](https://github.com/vjb/iac-self-healer/blob/58e1049/src/data_loader.py#L144).
New failures stayed invisible until a separate script was run by hand. The rewrite passes errors straight into the next
request and has no database.

**3. Measure against the cheap alternative first.** The old version had an optimiser, clustering and a vector database,
but its history holds no saved result comparing it with simply asking again. They were removed, and
[that comparison](docs/EXPERIMENT.md) is now what the project is for.

**4. A rule that matches nothing passes.** While writing the house rule against wildcard permissions, a policy holding
`Action: "s3:Get*"` got through cfn-guard. AWS lets a policy have a single statement without a list, and the rule only looked
inside lists. Trying each rule on bad templates found it. Templates are now
[put into one shape first](healer/tools.py), with [a test for that case](tests/test_tools.py).

**5. Blocked for the wrong reason.** A sandbox test passed on Windows and failed in the
[first Linux run](https://github.com/vjb/iac-self-healer/actions/runs/52240416042). On Linux, Python's `ctypes` opens a
library as it loads. The sandbox refused, `ctypes` hid the refusal, and the test met a missing object instead of the
block it was checking. It showed up only because the test asks for the sandbox's own message, not just any failure. The
sandbox now [loads `ctypes` before it locks](healer/worker.py), so both systems are refused in the same way.
