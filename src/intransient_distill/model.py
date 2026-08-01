from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class ModelResult:
    raw_response: str
    structured_text: str
    response_id: str | None = None


class Provider(Protocol):
    name: str

    def distill(
        self, *, model: str, provider_input: list[dict[str, str]], schema: dict[str, Any]
    ) -> ModelResult: ...


class OpenAIProvider:
    name = "openai"

    def __init__(self, client: Any | None = None) -> None:
        if client is None:
            from openai import OpenAI

            client = OpenAI()
        self.client = client

    def distill(
        self, *, model: str, provider_input: list[dict[str, str]], schema: dict[str, Any]
    ) -> ModelResult:
        response = self.client.responses.create(
            model=model,
            input=provider_input,
            text={
                "format": {
                    "type": "json_schema",
                    "name": "proposed_knowledge",
                    "strict": True,
                    "schema": schema,
                }
            },
        )
        raw = response.model_dump_json(indent=2)
        return ModelResult(
            raw_response=raw,
            structured_text=response.output_text,
            response_id=getattr(response, "id", None),
        )
