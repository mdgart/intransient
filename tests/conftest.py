from __future__ import annotations

import copy
import json

import pytest


@pytest.fixture
def transcript() -> str:
    return """---
id: discussion-test
type: discussion
---

# Document 1

We decided to use the small schema.

# Document 2

This supersedes the earlier large-schema proposal.
"""


@pytest.fixture
def valid_data() -> dict:
    return {
        "source_id": "discussion-test",
        "nodes": [
            {
                "provisional_id": "decision-proposed-1",
                "type": "decision",
                "state": "proposed",
                "derivation": "explicit-in-source",
                "statement": "Use the small schema.",
                "evidence": [{"document": 1, "text": "decided to use the small schema"}],
                "relationships": [
                    {"type": "derived_from", "target": "discussion-test"},
                    {"type": "supersedes", "target": "candidate-large-schema"},
                ],
                "artifact_details": None,
            }
        ],
    }


@pytest.fixture
def valid_json(valid_data: dict) -> str:
    return json.dumps(valid_data)


@pytest.fixture
def mutate(valid_data: dict):
    def apply(function):
        value = copy.deepcopy(valid_data)
        function(value)
        return value

    return apply
