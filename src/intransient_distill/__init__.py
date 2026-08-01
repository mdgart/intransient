"""Disposable distillation spike harness for Intransient."""

DEFAULT_PROMPT_VERSION = "distillation-v1"
PROMPT_VERSIONS = frozenset({"distillation-v1", "distillation-v2"})

# Backward-compatible name for callers that imported the original constant.
PROMPT_VERSION = DEFAULT_PROMPT_VERSION
