"""The wall. The only text that travels from the checks back to the builder is made here."""

from healer.score import Score

MAX_FINDINGS = 10
HIDDEN_FAILED = (
    "The template passes cfn-lint, the house rules and a simulated deployment, but it does not do "
    "everything the task asks for. Compare it with the task again, one requirement at a time."
)


def for_builder(score: Score) -> str:
    """Hidden results become one fixed sentence: no names, counts, messages or test text."""
    if score.stage == "hidden":
        return HIDDEN_FAILED
    shown = [finding[:600] for finding in score.public_findings[:MAX_FINDINGS]]
    more = len(score.public_findings) - len(shown)
    return "\n".join(f"- {finding}" for finding in shown) + (f"\n- and {more} more" if more else "")
