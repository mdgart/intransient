from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from typing import Any

from .mvp import WorkspaceError
from .navigation import PlannerResponse


class LiveBudgetExceeded(WorkspaceError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(f"live evaluation budget exhausted: {reason}")


@dataclass(frozen=True)
class LiveEvaluationBudget:
    max_calls: int
    max_input_tokens: int
    max_output_tokens: int
    max_duration_seconds: int
    max_estimated_usd: float
    max_output_tokens_per_call: int = 256

    def __post_init__(self) -> None:
        values = (
            self.max_calls,
            self.max_input_tokens,
            self.max_output_tokens,
            self.max_duration_seconds,
            self.max_output_tokens_per_call,
        )
        if any(value <= 0 for value in values) or self.max_estimated_usd <= 0:
            raise WorkspaceError("all live evaluation budget limits must be positive")


@dataclass(frozen=True)
class ModelPricing:
    model: str
    input_usd_per_million: float
    output_usd_per_million: float
    version: str
    source: str

    def estimate(self, input_tokens: int, output_tokens: int) -> float:
        return (
            input_tokens * self.input_usd_per_million + output_tokens * self.output_usd_per_million
        ) / 1_000_000


class BudgetedNavigationV2Provider:
    """Fail-closed live-provider wrapper with shared run-level accounting."""

    name = "budgeted-openai-responses-navigation-v2"

    def __init__(
        self,
        provider: Any,
        *,
        budget: LiveEvaluationBudget,
        pricing: ModelPricing,
        approved: bool,
    ) -> None:
        if not approved:
            raise WorkspaceError("live evaluation budget requires explicit operator approval")
        if provider.model != pricing.model:
            raise WorkspaceError("live evaluation pricing model does not match provider model")
        self.provider = provider
        self.model = provider.model
        self.budget = budget
        self.pricing = pricing
        self.started = time.monotonic()
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.stop_reason: str | None = None

    @property
    def estimated_cost_usd(self) -> float:
        return self.pricing.estimate(self.input_tokens, self.output_tokens)

    def dry_run(self, case_count: int) -> dict[str, Any]:
        return {
            "approved": True,
            "case_count": case_count,
            "model": self.model,
            "pricing": {
                "version": self.pricing.version,
                "source": self.pricing.source,
                "input_usd_per_million": self.pricing.input_usd_per_million,
                "output_usd_per_million": self.pricing.output_usd_per_million,
            },
            "hard_limits": {
                "provider_calls": self.budget.max_calls,
                "input_tokens": self.budget.max_input_tokens,
                "output_tokens": self.budget.max_output_tokens,
                "duration_seconds": self.budget.max_duration_seconds,
                "estimated_spend_usd": self.budget.max_estimated_usd,
                "output_tokens_per_call": self.budget.max_output_tokens_per_call,
            },
            "token_ceiling_cost_usd": round(
                self.pricing.estimate(self.budget.max_input_tokens, self.budget.max_output_tokens),
                6,
            ),
        }

    def snapshot(self) -> dict[str, Any]:
        return {
            "provider_calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "elapsed_seconds": round(time.monotonic() - self.started, 3),
            "estimated_spend_usd": round(self.estimated_cost_usd, 8),
            "stop_reason": self.stop_reason,
        }

    def _stop(self, reason: str) -> None:
        self.stop_reason = reason
        raise LiveBudgetExceeded(reason)

    def choose_navigation_action(
        self, request: dict[str, Any], *, schema: dict[str, Any]
    ) -> PlannerResponse:
        if self.stop_reason:
            raise LiveBudgetExceeded(self.stop_reason)
        if time.monotonic() - self.started >= self.budget.max_duration_seconds:
            self._stop("duration-limit")
        if self.calls + 1 > self.budget.max_calls:
            self._stop("provider-call-limit")

        # Deliberately conservative local estimate: three UTF-8 bytes per token.
        payload = (
            self.provider.prompt + json.dumps(request, ensure_ascii=False) + json.dumps(schema)
        )
        estimated_input = math.ceil(len(payload.encode("utf-8")) / 3)
        projected_input = self.input_tokens + estimated_input
        projected_output = self.output_tokens + self.budget.max_output_tokens_per_call
        if projected_input > self.budget.max_input_tokens:
            self._stop("input-token-limit")
        if projected_output > self.budget.max_output_tokens:
            self._stop("output-token-limit")
        if self.pricing.estimate(projected_input, projected_output) > self.budget.max_estimated_usd:
            self._stop("estimated-spend-limit")

        response = self.provider.choose_navigation_action(
            request,
            schema=schema,
            max_output_tokens=self.budget.max_output_tokens_per_call,
        )
        self.calls += 1
        self.input_tokens += response.input_tokens
        self.output_tokens += response.output_tokens
        if self.input_tokens > self.budget.max_input_tokens:
            self._stop("input-token-limit")
        if self.output_tokens > self.budget.max_output_tokens:
            self._stop("output-token-limit")
        if self.estimated_cost_usd > self.budget.max_estimated_usd:
            self._stop("estimated-spend-limit")
        return response
