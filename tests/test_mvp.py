from __future__ import annotations

import json
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pytest

from intransient_distill.model import ModelResult
from intransient_distill.mvp import (
    WorkspaceError,
    ingest,
    initialize,
    list_proposals,
    list_reviews,
    propose,
    rebuild_index,
    related,
    resolve_workspace,
    review_accept,
    review_reject,
    search,
    show_node,
    show_source,
)
from intransient_distill.product_cli import main

NOW = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)


def fixed_clock() -> datetime:
    return NOW


class FakeProvider:
    name = "fake"

    def __init__(self, nodes: list[dict] | None = None) -> None:
        self.nodes = nodes or []
        self.requests: list[list[dict[str, str]]] = []

    def distill(self, *, model, provider_input, schema):
        self.requests.append(provider_input)
        source_id = provider_input[1]["content"].split("SOURCE ID\n", 1)[1].splitlines()[0]
        return ModelResult(
            raw_response='{"debug": true}',
            structured_text=json.dumps({"source_id": source_id, "nodes": self.nodes}),
            response_id="response-fake",
        )


def proposed_node(
    provisional_id: str,
    node_type: str = "decision",
    *,
    supersedes: str | None = None,
) -> dict:
    relationships = [{"type": "derived_from", "target": "SOURCE"}]
    if supersedes:
        relationships.append({"type": "supersedes", "target": supersedes})
    return {
        "provisional_id": provisional_id,
        "type": node_type,
        "state": "proposed",
        "derivation": "explicit-in-source",
        "statement": "Use SQLite for the prototype.",
        "evidence": [{"document": 1, "text": "Use SQLite for the prototype."}],
        "relationships": relationships,
        "artifact_details": (
            {
                "durable_locator": "https://example.com/design",
                "description": "Prototype design document.",
            }
            if node_type == "artifact"
            else None
        ),
    }


def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    initialize(root, "Test Project", fixed_clock)
    return root


def imported(root: Path, tmp_path: Path, text: str = "Use SQLite for the prototype.") -> dict:
    source = tmp_path / "conversation.txt"
    source.write_text(text, encoding="utf-8")
    return ingest(root, source, "chatgpt", "file-import", "Database choice", fixed_clock)


def create_run(root: Path, tmp_path: Path, nodes: list[dict]) -> tuple[dict, FakeProvider]:
    source = imported(root, tmp_path)
    for node in nodes:
        for relationship in node["relationships"]:
            if relationship["type"] == "derived_from":
                relationship["target"] = source["id"]
    provider = FakeProvider(nodes)
    run = propose(
        root,
        source["id"],
        "gpt-5.6",
        "distillation-v2",
        provider,
        fixed_clock,
    )
    return run, provider


def test_workspace_initialization_is_idempotent(tmp_path: Path) -> None:
    root = tmp_path / "project"
    first = initialize(root, "Project", fixed_clock)
    second = initialize(root, "Different name", fixed_clock)

    assert first == second
    assert first["format_version"] == 1
    assert all(
        (root / path).is_dir()
        for path in (
            "sources/raw",
            "sources/discussions",
            "proposals",
            "reviews",
            "knowledge/artifact",
            "lenses",
            ".cache",
        )
    )
    assert (root / ".gitignore").read_text() == ".cache/\n**/raw-response*.json\n"


def test_workspace_resolution_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = workspace(tmp_path)
    monkeypatch.setenv("INTRANSIENT_WORKSPACE", str(root))
    assert resolve_workspace() == root.resolve()
    monkeypatch.delenv("INTRANSIENT_WORKSPACE")
    monkeypatch.chdir(root)
    assert resolve_workspace() == root.resolve()


def test_ingest_preserves_raw_bytes_and_generates_normalized_discussion(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    source_path = tmp_path / "source.txt"
    original = b"Use SQLite for the prototype.\n"
    source_path.write_bytes(original)

    source = ingest(root, source_path, "chatgpt", "file-import", "Choice", fixed_clock)

    assert (root / source["raw_locator"]).read_bytes() == original
    normalized = root / "sources/discussions" / f"{source['id']}.md"
    assert "# Document 1" in normalized.read_text()
    assert source["content_sha256"]
    assert str(source_path.parent) not in normalized.read_text()
    assert show_source(root, source["id"])["source_system"] == "chatgpt"


def test_existing_envelope_keeps_id_and_duplicate_import_is_idempotent(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    source_path = tmp_path / "existing.md"
    source_path.write_text(
        "---\nid: discussion-existing\ntype: discussion\n---\n\n"
        "# Document 1\n\nUse SQLite for the prototype.\n",
        encoding="utf-8",
    )
    first = ingest(root, source_path, "codex", "file-import", "Existing", fixed_clock)
    second = ingest(root, source_path, "codex", "file-import", "Existing", fixed_clock)

    assert first["id"] == second["id"] == "discussion-existing"
    assert len(list((root / "sources/discussions").glob("*.md"))) == 1


def test_stdin_ingest_preserves_exact_bytes_and_provenance(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = workspace(tmp_path)
    original = b"Clipboard bytes stay exact.\n"

    result = main(
        [
            "ingest",
            "-",
            "--workspace",
            str(root),
            "--source-system",
            "macos-clipboard",
            "--capture-mode",
            "clipboard",
            "--title",
            "Clipboard note",
            "--json",
        ],
        stdin=BytesIO(original),
    )

    assert result == 0
    source = json.loads(capsys.readouterr().out)
    assert source["original_filename"] == "stdin.md"
    assert source["source_system"] == "macos-clipboard"
    assert source["capture_mode"] == "clipboard"
    assert (root / source["raw_locator"]).read_bytes() == original


def test_stdin_original_name_deduplication_and_filename_safety(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = workspace(tmp_path)
    original = b"Use SQLite for the prototype.\n"
    arguments = [
        "ingest",
        "-",
        "--workspace",
        str(root),
        "--source-system",
        "shell",
        "--capture-mode",
        "stdin",
        "--title",
        "Piped note",
        "--original-name",
        "pasted.txt",
        "--json",
    ]

    assert main(arguments, stdin=BytesIO(original)) == 0
    first = json.loads(capsys.readouterr().out)
    assert main(arguments, stdin=BytesIO(original)) == 0
    second = json.loads(capsys.readouterr().out)

    assert first["id"] == second["id"]
    assert first["original_filename"] == "pasted.txt"
    assert len(list((root / "sources/discussions").glob("*.md"))) == 1
    unsafe = [*arguments]
    unsafe[unsafe.index("pasted.txt")] = "../escape.md"
    assert main(unsafe, stdin=BytesIO(b"different")) == 1
    assert "invalid original filename" in capsys.readouterr().err


def test_source_id_collision_and_path_traversal_fail(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    first = tmp_path / "first.md"
    second = tmp_path / "second.md"
    first.write_text("---\nid: discussion-same\n---\n# Document 1\nFirst", encoding="utf-8")
    second.write_text("---\nid: discussion-same\n---\n# Document 1\nSecond", encoding="utf-8")
    ingest(root, first, "test", "file-import", "First", fixed_clock)

    with pytest.raises(WorkspaceError, match="capture identity conflict"):
        ingest(root, second, "test", "file-import", "Second", fixed_clock)
    with pytest.raises(WorkspaceError, match="invalid source ID"):
        show_source(root, "../escape")


def test_fake_proposal_is_isolated_validated_and_immutable(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    (root / "reviews/unrelated.yaml").write_text("private_note: TOP SECRET\n", encoding="utf-8")
    node = proposed_node("decision-sqlite")
    run, provider = create_run(root, tmp_path, [node])
    proposal_path = root / "proposals" / f"{run['run_id']}.yaml"
    before = proposal_path.read_bytes()

    second = propose(
        root,
        run["source_id"],
        "gpt-5.6",
        "distillation-v2",
        FakeProvider([]),
        fixed_clock,
    )

    request = json.dumps(provider.requests)
    assert len(provider.requests) == 1
    assert "Use SQLite for the prototype." in request
    assert "TOP SECRET" not in request
    assert "ground_truth" not in request
    assert str(root) not in request
    assert proposal_path.read_bytes() == before
    assert second["run_id"] != run["run_id"]
    assert len(list_proposals(root)) == 2
    assert (root / ".cache/provider-responses" / f"{run['run_id']}.json").exists()


def test_accept_decision_writes_markdown_review_and_refreshes_index(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    run, _ = create_run(root, tmp_path, [proposed_node("decision-sqlite")])

    confirmed = review_accept(root, run["run_id"], "decision-sqlite", clock=fixed_clock)

    path = root / "knowledge/decision/decision-sqlite.md"
    metadata = show_node(root, "decision-sqlite")
    assert path.exists()
    assert metadata == confirmed
    assert metadata["state"] == "confirmed"
    assert metadata["confirmed_by"] == "human"
    assert metadata["evidence"][0]["source_id"] == run["source_id"]
    assert list_reviews(root)[0]["outcome"] == "accepted"
    assert search(root, "SQLite")[0]["id"] == "decision-sqlite"


def test_accept_artifact_and_accept_with_edits(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    run, _ = create_run(root, tmp_path, [proposed_node("artifact-design", "artifact")])
    artifact = review_accept(root, run["run_id"], "artifact-design", clock=fixed_clock)
    assert artifact["artifact"]["durable_locator"] == "https://example.com/design"
    assert search(root, "design document")[0]["id"] == "artifact-design"

    other_path = tmp_path / "other.txt"
    other_path.write_text("Use SQLite for the prototype.", encoding="utf-8")
    # A fresh workspace avoids duplicate source/proposal review identity.
    edited_root = tmp_path / "edited"
    initialize(edited_root, "Edited", fixed_clock)
    edited_run, _ = create_run(edited_root, tmp_path, [proposed_node("decision-original")])
    edited = review_accept(
        edited_root,
        edited_run["run_id"],
        "decision-original",
        node_id="decision-edited",
        statement="Use SQLite for the local prototype.",
        clock=fixed_clock,
    )
    assert edited["id"] == "decision-edited"
    assert list_reviews(edited_root)[0]["outcome"] == "accepted-with-edits"
    assert list_reviews(edited_root)[0]["overrides"]["statement"]


def test_reject_requires_reason_and_prevents_double_review(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    run, _ = create_run(root, tmp_path, [proposed_node("decision-sqlite")])
    with pytest.raises(WorkspaceError, match="reason is required"):
        review_reject(root, run["run_id"], "decision-sqlite", "")
    review_reject(root, run["run_id"], "decision-sqlite", "Not adopted", fixed_clock)
    assert not list((root / "knowledge").glob("*/*.md"))
    with pytest.raises(WorkspaceError, match="already been reviewed"):
        review_accept(root, run["run_id"], "decision-sqlite")


def test_invalid_supersession_fails_safely(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    run, _ = create_run(
        root,
        tmp_path,
        [proposed_node("decision-new", supersedes="decision-missing")],
    )
    with pytest.raises(WorkspaceError, match="unresolved supersedes target"):
        review_accept(root, run["run_id"], "decision-new")
    assert not list((root / "knowledge").glob("*/*.md"))
    assert not list((root / "reviews").glob("*.yaml"))


def test_rebuild_is_deterministic_and_related_is_bidirectional(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    first_run, _ = create_run(root, tmp_path, [proposed_node("decision-old")])
    review_accept(root, first_run["run_id"], "decision-old", clock=fixed_clock)

    source = show_source(root, first_run["source_id"])
    node = proposed_node("decision-new", supersedes="decision-old")
    node["relationships"][0]["target"] = source["id"]
    provider = FakeProvider([node])
    second_run = propose(root, source["id"], "gpt-5.6", "distillation-v2", provider, fixed_clock)
    review_accept(root, second_run["run_id"], "decision-new", clock=fixed_clock)
    before = (search(root, "SQLite"), related(root, "decision-old"))

    (root / ".cache/index.sqlite").unlink()
    rebuild_index(root)
    after = (search(root, "SQLite"), related(root, "decision-old"))

    assert before == after
    assert any(item["direction"] == "incoming" for item in after[1])
    assert any(item["direction"] == "outgoing" for item in related(root, "decision-new"))


def test_type_filter_json_output_and_malformed_canonical_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = workspace(tmp_path)
    run, _ = create_run(root, tmp_path, [proposed_node("decision-sqlite")])
    review_accept(root, run["run_id"], "decision-sqlite", clock=fixed_clock)
    assert search(root, "SQLite", "decision")
    assert search(root, "SQLite", "artifact") == []

    assert main(["search", "SQLite", "--workspace", str(root), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == "decision-sqlite"

    (root / "knowledge/spec/broken.md").write_text("not frontmatter", encoding="utf-8")
    with pytest.raises(WorkspaceError, match="malformed canonical file.*broken.md"):
        rebuild_index(root)


def test_offline_end_to_end_smoke(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    source = imported(root, tmp_path)
    accepted = proposed_node("decision-smoke")
    rejected = proposed_node("artifact-smoke", "artifact")
    for node in (accepted, rejected):
        node["relationships"][0]["target"] = source["id"]
    run = propose(
        root,
        source["id"],
        "fake-model",
        "distillation-v2",
        FakeProvider([accepted, rejected]),
        fixed_clock,
    )

    review_accept(root, run["run_id"], "decision-smoke", clock=fixed_clock)
    review_reject(root, run["run_id"], "artifact-smoke", "Not adopted", fixed_clock)
    rebuild_index(root)

    assert search(root, "SQLite")[0]["id"] == "decision-smoke"
    assert show_node(root, "decision-smoke")["state"] == "confirmed"
    assert related(root, "decision-smoke") == [
        {
            "source": "decision-smoke",
            "type": "derived_from",
            "target": source["id"],
            "direction": "outgoing",
        }
    ]
    assert related(root, source["id"])[0]["direction"] == "incoming"
    assert {review["provisional_id"]: review["outcome"] for review in list_reviews(root)} == {
        "decision-smoke": "accepted",
        "artifact-smoke": "rejected",
    }
