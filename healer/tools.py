"""Run cfn-lint and cfn-guard. A tool that is missing or crashes stops everything.

Findings describe only the builder's own template and the published rules, so they are safe to send back.
"""

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from healer.get_guard import binary

RULES = Path(__file__).resolve().parent.parent / "rules" / "house.guard"
CFN_LINT = (sys.executable, "-I", "-c", "from cfnlint.runner import main; main()")


class ToolError(Exception):
    """A checking tool is missing or broken. Never turned into a score."""


def clean_env(home: str) -> dict[str, str]:
    """A small environment built from nothing: no keys, tokens or proxies from the parent."""
    env = {
        "HOME": home,
        "USERPROFILE": home,
        "TMP": home,
        "TEMP": home,
        "TMPDIR": home,
        "PYTHONUTF8": "1",
        "AWS_EC2_METADATA_DISABLED": "true",
    }
    if os.name == "nt":  # Windows programs can't start without this one.
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    return env


def _run(command: list[str], cwd: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            cwd=cwd,
            env=clean_env(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
        )
    except FileNotFoundError:
        raise ToolError(f"{command[0]} is not installed") from None
    except subprocess.TimeoutExpired:
        raise ToolError(f"{command[0]} took longer than {timeout} seconds") from None


@dataclass
class Tools:
    lint_command: tuple[str, ...] = CFN_LINT
    guard_command: str = field(default_factory=lambda: str(binary()) if binary().exists() else "cfn-guard")
    rules: Path = RULES
    versions: dict[str, str] = field(default_factory=dict)

    def check_installed(self) -> dict[str, str]:
        """Call before any scoring. Raises ToolError if either tool can't run."""
        guard = shutil.which(self.guard_command)
        if guard is None:
            raise ToolError("cfn-guard is not installed. Run: python -m healer get-guard")
        self.guard_command = guard
        with tempfile.TemporaryDirectory() as cwd:
            for name, command in (("cfn-lint", list(self.lint_command)), ("cfn-guard", [guard])):
                done = _run([*command, "--version"], cwd)
                if done.returncode != 0:
                    raise ToolError(f"{name} does not run: {(done.stderr or done.stdout).strip()[-300:]}")
                self.versions[name] = done.stdout.strip()
        return self.versions

    def lint(self, template: dict[str, Any]) -> list[str]:
        """cfn-lint errors. Warnings don't fail a template."""
        with tempfile.TemporaryDirectory() as cwd:
            Path(cwd, "template.json").write_text(json.dumps(template), encoding="utf-8")
            done = _run(
                [*self.lint_command, "--regions", "us-east-1", "--format", "json", "--", "template.json"], cwd
            )
        # The exit code is a sum: 2 for errors, 4 for warnings, 8 for notes.
        if done.returncode & ~14 or (done.returncode and not done.stdout.strip()):
            raise ToolError(f"cfn-lint failed (exit {done.returncode}): {done.stderr.strip()[-300:]}")
        try:
            matches = json.loads(done.stdout or "[]")
        except json.JSONDecodeError:
            raise ToolError(f"cfn-lint printed something that is not JSON: {done.stdout[:300]}") from None
        errors = [match for match in matches if match["Level"] == "Error"]
        if bool(errors) != bool(done.returncode & 2):
            raise ToolError("cfn-lint's exit code and its report disagree")
        return [
            f"cfn-lint {match['Rule']['Id']} at "
            f"{'/'.join(str(part) for part in match['Location'].get('Path') or []) or 'template'}: "
            f"{match['Message']}"
            for match in errors
        ]

    def guard(self, template: dict[str, Any]) -> list[str]:
        """House rules that the template breaks."""
        with tempfile.TemporaryDirectory() as cwd:
            Path(cwd, "template.json").write_text(json.dumps(_statement_lists(template)), encoding="utf-8")
            shutil.copy(self.rules, Path(cwd, "house.guard"))
            done = _run(
                [self.guard_command, "validate", "--data", "template.json", "--rules", "house.guard"]
                + ["--output-format", "json", "--show-summary", "none", "--structured"],
                cwd,
            )
        if done.returncode not in (0, 19):  # 19 means a rule was broken; anything else is a fault.
            raise ToolError(f"cfn-guard failed (exit {done.returncode}): {done.stderr.strip()[-300:]}")
        try:
            report = json.loads(done.stdout)[0]
        except (json.JSONDecodeError, IndexError):
            raise ToolError(f"cfn-guard printed something unexpected: {done.stdout[:300]}") from None
        broken = [f"cfn-guard house rule {item['Rule']['name']} is broken" for item in report["not_compliant"]]
        if bool(broken) != (done.returncode == 19):
            raise ToolError("cfn-guard's exit code and its report disagree")
        return broken


def _statement_lists(template: dict[str, Any]) -> dict[str, Any]:
    """IAM allows one statement without a list. The guard rules only match lists, so wrap it."""

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("Statement"), dict):
                node["Statement"] = [node["Statement"]]
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    result = copy.deepcopy(template)
    walk(result)
    return result
