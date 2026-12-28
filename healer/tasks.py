"""Load the tasks: what to build, one correct answer, and ways of getting it wrong."""

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from healer import template

TASKS = Path(__file__).resolve().parent.parent / "tasks"


@dataclass(frozen=True)
class Task:
    id: str
    text: str
    reference: dict[str, Any]
    mutants: dict[str, dict[str, Any]]  # what is wrong -> a template with exactly that fault


def load(folder: Path = TASKS) -> list[Task]:
    return [_read(path) for path in sorted(folder.glob("*.yaml"))]


def _read(path: Path) -> Task:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    reference = template.parse(data["reference"])
    mutants = {}
    for mutant in data["mutants"]:
        broken = copy.deepcopy(reference)
        *parents, last = mutant["path"]
        node = broken["Resources"]
        for key in parents:
            node = node[key]
        if "set" in mutant:
            if isinstance(node, dict) and node.get(last) == mutant["set"]:
                raise ValueError(f"{path.name}: mutant '{mutant['fault']}' changes nothing")
            node[last] = mutant["set"]
        else:
            del node[last]
        mutants[mutant["fault"]] = broken
    return Task(path.stem, data["task"].strip(), reference, mutants)
