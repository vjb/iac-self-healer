"""The models. Each has one job, and neither is handed anything belonging to the other."""

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol


class Model(Protocol):
    name: str

    def ask(self, system: str, user: str) -> str: ...


class ModelError(Exception):
    """The service failed or sent something unusable. The run ends and keeps what it has."""


class BudgetExceeded(Exception):
    """The next call could pass the spending limit, so it was not made."""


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
    usage: list[dict[str, Any]] = field(default_factory=list)

    def price(self, tokens_in: int, tokens_out: int) -> float:
        return (tokens_in * self.usd_per_million_input + tokens_out * self.usd_per_million_output) / 1e6

    def ask(self, system: str, user: str) -> str:
        # Two characters a token is a deliberately high guess for this text.
        worst_in = (len(system) + len(user)) // 2
        worst = self.price(worst_in, self.max_output_tokens)
        body = {
            "model": self.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": self.max_output_tokens,
        }
        for wait in (5, 20, None):
            self.budget.reserve(worst)
            try:
                answer = self._post(body)
                break
            except urllib.error.HTTPError as error:
                if error.code == 408 or error.code >= 500:
                    self._charge(worst, None, None)  # It may have been billed, so count it as if it was.
                if wait is None or error.code not in (408, 429, 500, 502, 503, 529):
                    raise ModelError(f"{self.name} answered with HTTP {error.code}") from None
                time.sleep(wait)
            except (OSError, ValueError) as error:  # no connection, too slow, or not JSON
                self._charge(worst, None, None)
                raise ModelError(f"{self.name}: {type(error).__name__}") from None
        used = answer.get("usage") or {}
        tokens_in = used.get("prompt_tokens", worst_in)
        tokens_out = used.get("completion_tokens", self.max_output_tokens)
        # OpenRouter also states what it charged. Believe whichever is higher.
        self._charge(max(self.price(tokens_in, tokens_out), used.get("cost") or 0.0), tokens_in, tokens_out)
        try:
            return answer["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError):
            raise ModelError(f"{self.name} sent no reply: {str(answer.get('error'))[:200]}") from None

    def _charge(self, usd: float, tokens_in: int | None, tokens_out: int | None) -> None:
        self.budget.spent_usd += usd
        self.usage.append({"input_tokens": tokens_in, "output_tokens": tokens_out, "usd": usd})

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(  # noqa: S310 - the address comes from our own settings file
            self.url,
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {os.environ[self.key_variable]}",
            },
        )
        with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310
            result: dict[str, Any] = json.load(response)
            return result
