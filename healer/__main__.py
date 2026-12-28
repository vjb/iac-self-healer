import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from healer import experiment, get_guard, tasks
from healer.sandbox import SandboxError
from healer.score import check_public
from healer.tools import ToolError, Tools


def main() -> int:
    parser = argparse.ArgumentParser(prog="healer")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("get-guard", help="download cfn-guard into .tools/")
    check = commands.add_parser("check", help="check your own template file with the real tools")
    check.add_argument("file", type=Path)
    dry = commands.add_parser("dry-run", help="run the whole loop with FAKE models and the real checks; free")
    dry.add_argument("--tasks", type=int, default=10, help="use only the first N tasks")
    commands.add_parser("estimate", help="calls, tokens and dollars for a real run; makes no calls")
    real = commands.add_parser("run", help="the real experiment; COSTS MONEY")
    real.add_argument(
        "--max-usd",
        type=float,
        required=True,
        help="stop before a call that could pass this, going by listed prices",
    )
    args = parser.parse_args()

    if args.command == "get-guard":
        print(f"Installed {get_guard.install()}")
        return 0
    everything = tasks.load()
    out = experiment.ROOT / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S")
    try:
        if args.command == "check":
            try:
                template = args.file.read_text(encoding="utf-8")
            except OSError as error:
                print(f"Can't read {args.file}: {error.strerror}", file=sys.stderr)
                return 2
            tools = Tools()
            tools.check_installed()
            _, failed = check_public(template, tools)
            if failed:
                print(f"Stopped at: {failed.stage}", *failed.public_findings, sep="\n")
                return 1
            print("Passed cfn-lint, the house rules and a simulated deployment.")
            return 0
        config = experiment.settings()
        if args.command == "estimate":
            print(json.dumps(experiment.estimate(everything, config), indent=1))
            return 0
        if args.command == "dry-run":
            print("FAKE MODELS: replies are prepared text. The checks are real.\n", flush=True)
            summary = experiment.dry_run(everything[: args.tasks], out)
        else:
            budget = experiment.real_budget(config, args.max_usd)
            writer, builder = experiment.real_models(config, budget)
            summary = experiment.run(
                everything, writer, builder, fake=False,
                repeats=config["repeats"], max_attempts=config["max_attempts"], out=out, budget=budget,
            )  # fmt: skip
            print(f"Spent ${budget.spent_usd:.2f} in {budget.calls} calls.")
    except (ToolError, SandboxError, ValueError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 2
    print(f"\nVerdict: {summary['verdict']}\nRaw record: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
