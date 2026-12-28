"""The pass mark from docs/EXPERIMENT.md, as code. Written before any real run."""

from itertools import product
from typing import Any

from healer.loop import ARMS

MIN_TASKS = 8
MIN_GAIN = 0.15
MAX_P = 0.05
MAX_SIMULATOR_GAPS = 0.05
FIRST_TRY_RANGE = (0.10, 0.90)


def sign_flip_p(differences: list[float]) -> float:
    """Chance of a mean this high if the loop and plain retry were equally good (exact, one-sided)."""
    observed = sum(differences)
    totals = [
        sum(sign * value for sign, value in zip(signs, differences, strict=True))
        for signs in product((1, -1), repeat=len(differences))
    ]
    return sum(total >= observed - 1e-9 for total in totals) / len(totals)


def judge(solved: dict[str, list[dict[str, bool]]], attempts: int, simulator_gaps: int) -> dict[str, Any]:
    """`solved` maps each valid task to one {arm: solved} per repeat."""
    if not solved:
        return {"verdict": "INCONCLUSIVE", "reasons": ["no task had valid hidden tests"]}
    by_task = {
        arm: [sum(repeat[arm] for repeat in repeats) / len(repeats) for repeats in solved.values()] for arm in ARMS
    }
    rates = {arm: sum(values) / len(values) for arm, values in by_task.items()}
    differences = [loop - plain for loop, plain in zip(by_task["full_loop"], by_task["plain_retry"], strict=True)]
    gain = sum(differences) / len(differences)
    p = sign_flip_p(differences)

    reasons = []
    if len(solved) < MIN_TASKS:
        reasons.append(f"only {len(solved)} tasks had valid hidden tests; {MIN_TASKS} are needed")
    if not FIRST_TRY_RANGE[0] <= rates["one_shot"] <= FIRST_TRY_RANGE[1]:
        reasons.append("the first try solved nearly all or nearly none, so the tasks can't separate the arms")
    if attempts and simulator_gaps / attempts > MAX_SIMULATOR_GAPS:
        reasons.append("moto could not simulate too many of the templates")
    if reasons:
        verdict = "INCONCLUSIVE"
    elif gain >= MIN_GAIN - 1e-9 and p <= MAX_P:
        verdict = "PASS"
    else:
        verdict = "NOT SHOWN"
    return {"verdict": verdict, "reasons": reasons, "solve_rates": rates, "gain_over_plain_retry": gain, "p": p}
