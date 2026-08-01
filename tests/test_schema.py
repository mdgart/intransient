from __future__ import annotations

from typing import Any

from intransient_distill.schema import load_output_schema


def _assert_enums_and_consts_have_types(value: Any) -> None:
    if isinstance(value, dict):
        if "enum" in value or "const" in value:
            assert "type" in value
        for child in value.values():
            _assert_enums_and_consts_have_types(child)
    elif isinstance(value, list):
        for child in value:
            _assert_enums_and_consts_have_types(child)


def test_openai_strict_schema_declares_enum_and_const_types() -> None:
    _assert_enums_and_consts_have_types(load_output_schema())
