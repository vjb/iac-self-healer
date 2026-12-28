# iac-self-healer

A small benchmark that asks: when AI writes CloudFormation and gets it wrong, does showing it the errors help?

CloudFormation is the file format that Amazon Web Services (AWS) uses to describe cloud resources such as databases and
queues.

**There is no measured result yet.** The benchmark is built and its checks work, but it has not been run with real
models. Earlier versions of this project tried to improve prompts automatically and never showed an improvement.

<img src="docs/demo.svg" alt="Recording of a practice run with fake AI models and real checks. Three tasks run. Two fail a check on the first try and pass on the second. The final verdict is: none, because the models are fake." width="780">

## Try it

You need Python 3.12 or later. No keys, no AWS account and no payment.

On macOS or Linux:

```bash
git clone https://github.com/vjb/iac-self-healer.git
cd iac-self-healer
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
python -m healer get-guard
python -m healer dry-run --tasks 3
```

In Windows PowerShell:

```powershell
git clone https://github.com/vjb/iac-self-healer.git
cd iac-self-healer
python -m venv .venv
Set-ExecutionPolicy -Scope Process RemoteSigned -Force
.venv\Scripts\Activate.ps1
pip install -e .
python -m healer get-guard
python -m healer dry-run --tasks 3
```

The `Set-ExecutionPolicy` line lets the activation script run in that window only. `get-guard` downloads cfn-guard, a
free AWS tool, into `.tools/`. On a Windows laptop, installing took about three minutes and the dry run about two.

The dry run uses **fake models** that replay prepared answers, some wrong on purpose. The checking tools are real. You
will see each answer stop at the stage that caught it, then the corrected one get through. The labels mean:

- `first`: the first answer.
- `plain_retry`: asked again, without saying what was wrong.
- `full_loop`: asked again, with the errors the builder is allowed to see.

The fake builder is scripted so that both kinds of retry do equally well. That is on purpose, so it can't look like a
finding.

You can also check a CloudFormation template you already have. Put the path to your own file in place of this one:

```bash
python -m healer check path/to/your-template.yaml
```

## How it works

One model reads a task, such as "a queue that sets failing messages aside after five tries", and writes hidden tests for
it. A different model, the builder, writes the CloudFormation template. The builder never sees the tests.

```mermaid
flowchart TD
    Task["Task in plain words"] --> Writer["Test writer<br/>(model A)"]
    Task --> Builder["Builder<br/>(model B)"]

    subgraph wall["Behind the wall: the builder never sees this"]
        Writer --> Proving["Tests must prove themselves:<br/>fail on empty, pass on a right answer,<br/>catch planted faults"]
        Proving --> Hidden["Hidden tests<br/>in a sandbox"]
    end

    Builder -->|template| Lint["cfn-lint"]
    Lint --> Guard["cfn-guard<br/>house rules"]
    Guard --> Deploy["Simulated deployment<br/>(moto)"]
    Deploy --> Hidden
    Hidden -->|all pass| Solved["Solved"]

    Lint & Guard & Deploy -->|"error text"| Feedback["Feedback<br/>up to 3 more tries"]
    Hidden -->|"only: something<br/>is missing"| Feedback
    Feedback --> Builder
```

cfn-lint finds mistakes in the CloudFormation itself. cfn-guard checks it against this project's own rules, such as no
public storage.

Errors from the public tools go back to the builder in full, because they describe only its own template. A hidden test
failure becomes one fixed sentence that says something is missing, but not what, or how many tests failed.

The hidden tests are written by a model too, so they are not trusted until they fail on an empty template, pass on a
known correct one and catch every deliberate fault. If a checking tool is missing, the run stops; nothing is skipped.

The experiment compares three ways of using the same builder: one try, asking again without explanation, and the full
loop. [The plan](docs/EXPERIMENT.md), with its pass mark, was written before any run.

## What's real and what's simulated

cfn-lint, cfn-guard and the scoring are real. AWS is simulated by moto, which runs in memory; nothing is ever deployed.
The dry run's models are fake, and its hidden tests were written by hand.

## Tests

In the same activated environment:

```bash
pip install -e ".[dev]"
python -m healer get-guard
pytest -q
```

This takes about eight minutes on a Windows laptop.

## Limits

- The connection to real models has been tested only with stand-in replies.
- Ten tasks can reveal only a large difference between the methods.
- moto skips some AWS features and accepts many mistakes that AWS refuses, so a solved template could still fail there.
- Lambda code inside a template is never run, only its settings are checked.
- Model-written tests run in a separate process with no keys, a time limit, a temporary folder and blocks on network,
  files and other programs. The blocks stop ordinary code, not code built to escape: they are inside Python, and
  low-level tricks, such as reading memory through `ctypes` (Python's way to call C code), can get around them. Don't
  run tests from someone you don't trust.
- On Linux the system itself also removes the network, if it lets ordinary programs ask for that. Some Ubuntu versions
  don't by default. Windows has only the block inside Python. macOS is untested and has no memory limit.

## More

[Proof for the claims here](docs/PROOF.md) · [The experiment](docs/EXPERIMENT.md) · [Lessons learned](LESSONS.md) · [Guide for coding agents](AGENTS.md) · [Agent skill](.claude/skills/add-benchmark-task/SKILL.md)

## Credits and licence

Built on [cfn-lint](https://github.com/aws-cloudformation/cfn-lint),
[cfn-guard](https://github.com/aws-cloudformation/cloudformation-guard),
[moto](https://github.com/getmoto/moto) and [pytest](https://pytest.org). MIT licence, see [LICENSE](LICENSE).
