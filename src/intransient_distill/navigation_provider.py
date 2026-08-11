from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from openai import OpenAI

from .mvp import WorkspaceError
from .navigation import PlannerResponse

DEFAULT_NAVIGATION_MODEL = "gpt-5.6-sol"
NAVIGATION_PROMPT_VERSION = "navigation-planner-v1"
NAVIGATION_V2_PROMPT_VERSION = "navigation-controller-v2"
ARTIFACT_ROOT = Path(__file__).parents[2] / "eval" / "navigation"


def load_navigation_prompt() -> str:
    path = ARTIFACT_ROOT / "prompts" / f"{NAVIGATION_PROMPT_VERSION}.md"
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise WorkspaceError(f"cannot read navigation planner prompt: {path}") from exc


def load_navigation_schema() -> dict[str, Any]:
    path = ARTIFACT_ROOT / "schemas" / f"{NAVIGATION_PROMPT_VERSION}.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkspaceError(f"cannot read navigation planner schema: {path}") from exc
    if not isinstance(value, dict):
        raise WorkspaceError("navigation planner schema must be an object")
    return value


class OpenAINavigationPlannerProvider:
    """Responses API adapter returning only schema-validated navigation actions."""

    name = "openai-responses"

    def __init__(
        self,
        *,
        model: str = DEFAULT_NAVIGATION_MODEL,
        client: Any | None = None,
    ) -> None:
        self.model = model
        self.client = client or OpenAI()
        self.prompt = load_navigation_prompt()
        self.schema = load_navigation_schema()

    def choose_action(self, request: dict[str, Any]) -> PlannerResponse:
        started = time.perf_counter()
        response = self.client.responses.create(
            model=self.model,
            store=False,
            input=[
                {"role": "developer", "content": self.prompt},
                {"role": "user", "content": json.dumps(request, ensure_ascii=False)},
            ],
            text={
                "format": {
                    "type": "json_schema",
                    "name": "intransient_navigation_action",
                    "schema": self.schema,
                    "strict": True,
                }
            },
        )
        elapsed_ms = (time.perf_counter() - started) * 1000
        output_text = getattr(response, "output_text", None)
        if not isinstance(output_text, str) or not output_text.strip():
            raise WorkspaceError("navigation planner returned no structured output")
        try:
            action = json.loads(output_text)
        except json.JSONDecodeError as exc:
            raise WorkspaceError("navigation planner returned invalid JSON") from exc
        if not isinstance(action, dict):
            raise WorkspaceError("navigation planner returned a non-object action")
        action = {key: value for key, value in action.items() if value is not None}
        if isinstance(action.get("arguments"), dict):
            action["arguments"] = {
                key: value for key, value in action["arguments"].items() if value is not None
            }
        usage = getattr(response, "usage", None)
        return PlannerResponse(
            action=action,
            model=self.model,
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
            latency_ms=elapsed_ms,
        )


class OpenAINavigationV2Provider:
    """Strict structured-output adapter for the V2 navigation-only state machine."""

    name = "openai-responses-navigation-v2"

    def __init__(
        self,
        *,
        model: str = DEFAULT_NAVIGATION_MODEL,
        client: Any | None = None,
    ) -> None:
        self.model = model
        self.client = client or OpenAI()
        path = ARTIFACT_ROOT / "prompts" / f"{NAVIGATION_V2_PROMPT_VERSION}.md"
        try:
            self.prompt = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise WorkspaceError(f"cannot read navigation V2 prompt: {path}") from exc

    def choose_navigation_action(
        self,
        request: dict[str, Any],
        *,
        schema: dict[str, Any],
        max_output_tokens: int | None = None,
    ) -> PlannerResponse:
        started = time.perf_counter()
        response_arguments: dict[str, Any] = {
            "model": self.model,
            "store": False,
            "input": [
                {"role": "developer", "content": self.prompt},
                {"role": "user", "content": json.dumps(request, ensure_ascii=False)},
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "intransient_navigation_v2_action",
                    "schema": schema,
                    "strict": True,
                }
            },
        }
        if max_output_tokens is not None:
            response_arguments["max_output_tokens"] = max_output_tokens
        response = self.client.responses.create(**response_arguments)
        elapsed_ms = (time.perf_counter() - started) * 1000
        output_text = getattr(response, "output_text", None)
        if not isinstance(output_text, str) or not output_text.strip():
            raise WorkspaceError("navigation V2 provider returned no structured output")
        try:
            action = json.loads(output_text)
        except json.JSONDecodeError as exc:
            raise WorkspaceError("navigation V2 provider returned invalid JSON") from exc
        usage = getattr(response, "usage", None)
        return PlannerResponse(
            action=action,
            model=self.model,
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
            latency_ms=elapsed_ms,
        )
