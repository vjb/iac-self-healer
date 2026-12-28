"""The models. Each has one job, and neither is handed anything belonging to the other."""

import http.client
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeGuard

# Room for whatever a service adds around the two messages.
WRAPPING_TOKENS = 200


class Model(Protocol):
    name: str

    def ask(self, system: str, user: str) -> str: ...


class ModelError(Exception):
    """The service failed or sent something unusable. The run ends and keeps what it has."""


class BudgetExceeded(Exception):
    """The next call could pass a limit, so it was not made, or the last one cost more than it should have."""


@dataclass
class Budget:
    max_usd: float
    max_calls: int
    spent_usd: float = 0.0
    calls: int = 0

    def reserve(self, worst_case_usd: float) -> None:
        if self.calls + 1 > self.max_calls:
            raise BudgetExceeded(f"stopped at the limit of {self.max_calls} calls")
        if self.spent_usd + worst_case_usd > self.max_usd:
            raise BudgetExceeded(f"stopped at ${self.spent_usd:.2f}: the next call could pass ${self.max_usd:.2f}")
        self.calls += 1

    def check(self) -> None:
        if self.spent_usd > self.max_usd:
            raise BudgetExceeded(
                f"stopped at ${self.spent_usd:.2f}, which is over the limit of ${self.max_usd:.2f}"
            )


def most_tokens(*texts: str) -> int:
    """A token is at least one byte, so a text can't have more tokens than bytes."""
    return sum(len(text.encode("utf-8", "surrogatepass")) for text in texts) + WRAPPING_TOKENS


def _is_amount(value: Any) -> TypeGuard[float]:
    return isinstance(value, int | float) and not isinstance(value, bool) and 0 <= value < 1e12


def _first_choice(answer: Any) -> tuple[str, Any] | None:
    """The reply and why it ended ("length" means it was cut off), or None if there isn't one."""
    try:
        choice = answer["choices"][0]
        reply, reason = choice["message"].get("content") or "", choice.get("finish_reason")
    except (AttributeError, IndexError, KeyError, TypeError):
        return None
    return (reply, reason) if isinstance(reply, str) else None


@dataclass
class ChatModel:
    """Any service with an OpenAI-style chat completions address. Every request costs money."""

    name: str
    url: str
    key_variable: str
    usd_per_million_input: float
    usd_per_million_output: float
    max_output_tokens: int
    budget: Budget
    record: Callable[[dict[str, Any]], None] = field(default=lambda entry: None)
    sent: int = 0

    def price(self, tokens_in: float, tokens_out: float) -> float:
        return (tokens_in * self.usd_per_million_input + tokens_out * self.usd_per_million_output) / 1e6

    def ask(self, system: str, user: str) -> str:
        """Every request is recorded before it is sent, then its reply or error under the same id."""
        worst_in = most_tokens(system, user)
        worst = self.price(worst_in, self.max_output_tokens)
        body = {
            "model": self.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": self.max_output_tokens,
        }
        for wait in (5, 20, None):
            self.budget.reserve(worst)
            self.sent += 1
            entry = {"id": self.sent, "model": self.name}
            request = {"system": system, "user": user, "max_tokens": self.max_output_tokens}
            self.record({"event": "request", **entry, **request, "worst_case_usd": worst})
            try:
                answer = self._post(body)
                break
            except urllib.error.HTTPError as error:
                # It may have been billed, so count it as if it was.
                usd = worst if error.code == 408 or error.code >= 500 else 0.0
                self._failed(entry, f"HTTP {error.code}", usd)
                if wait is None or error.code not in (408, 429, 500, 502, 503, 529):
                    raise ModelError(f"{self.name} answered with HTTP {error.code}") from None
                time.sleep(wait)
            except (OSError, ValueError, http.client.HTTPException) as error:
                # No connection, too slow, cut off part way, or not JSON.
                self._failed(entry, type(error).__name__, worst)
                raise ModelError(f"{self.name}: {type(error).__name__}") from None

        used = answer.get("usage") if isinstance(answer, dict) else None
        usd = self._cost(used, worst_in, worst)
        found = _first_choice(answer)
        if found is None:
            problem = self._without_key(str(answer.get("error") if isinstance(answer, dict) else answer))[:200]
            self._failed(entry, f"no reply: {problem}", usd)
        else:
            self.budget.spent_usd += usd
            reply, reason = found
            self.record(
                {"event": "reply", **entry, "reply": reply, "finish_reason": reason, "usage": used, "usd": usd}
            )
        self.budget.check()
        if found is None:
            raise ModelError(f"{self.name} sent no reply: {problem}")
        return reply

    def _cost(self, used: Any, worst_in: int, worst: float) -> float:
        """What a reply cost. Any figure that is missing or makes no sense counts at its highest."""
        if not isinstance(used, dict):
            return worst
        tokens_in, tokens_out = used.get("prompt_tokens"), used.get("completion_tokens")
        by_tokens = self.price(
            tokens_in if _is_amount(tokens_in) else worst_in,
            tokens_out if _is_amount(tokens_out) else self.max_output_tokens,
        )
        # OpenRouter also states what it charged. Believe whichever is higher.
        stated = used.get("cost", 0.0)
        return max(by_tokens, stated if _is_amount(stated) else worst)

    def _failed(self, entry: dict[str, Any], problem: str, usd: float) -> None:
        self.budget.spent_usd += usd
        self.record({"event": "error", **entry, "error": problem, "usd": usd})

    def _without_key(self, text: str) -> str:
        key = os.environ.get(self.key_variable)
        return text.replace(key, "[key removed]") if key else text

    def _post(self, body: dict[str, Any]) -> Any:
        request = urllib.request.Request(  # noqa: S310 - the address comes from our own settings file
            self.url,
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {os.environ[self.key_variable]}",
            },
        )
        with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310
            return json.load(response)
