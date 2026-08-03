from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pytest

from intransient_distill.capture import (
    CAPTURE_ENVELOPE_VERSION,
    CaptureEnvelope,
    CaptureEnvelopeError,
    CaptureMetadata,
    CaptureRequest,
    CaptureSink,
)
from intransient_distill.mvp import (
    WorkspaceCaptureService,
    WorkspaceError,
    initialize,
    list_sources,
    rebuild_index,
    show_source,
)
from intransient_distill.product_cli import main

NOW = datetime(2026, 8, 2, 1, 2, 3, tzinfo=UTC)
LATER = datetime(2026, 8, 2, 2, 3, 4, tzinfo=UTC)


def fixed_clock() -> datetime:
    return NOW


def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    initialize(root, "Capture Test", fixed_clock)
    return root


def metadata(**overrides: object) -> CaptureMetadata:
    values = {
        "source_system": "connector",
        "capture_mode": "connector-submit",
        "title": "Captured conversation",
        "source_provider": "OpenAI",
        "source_product": "ChatGPT",
        "source_surface": "browser-chat",
        "occurred_at": "2026-08-01T23:45:00+00:00",
        "external_conversation_id": "conversation-external-1",
        "project_id": "project-alpha",
        "source_locator": "https://example.com/conversations/1",
    }
    values.update(overrides)
    return CaptureMetadata(**values)


def test_capture_envelope_validation_and_serialization() -> None:
    envelope = CaptureEnvelope(
        capture_schema_version=CAPTURE_ENVELOPE_VERSION,
        id="discussion-capture-1",
        source_system="connector",
        capture_mode="connector-submit",
        captured_at="2026-08-02T01:02:03+00:00",
        original_filename="conversation.md",
        content_type="text/markdown",
        content_sha256="a" * 64,
        raw_locator="sources/raw/discussion-capture-1.md",
        workspace_id="workspace-test",
        source_provider="OpenAI",
        source_product="Future Product Name",
        source_surface="browser-chat",
    )

    serialized = envelope.to_dict()

    assert serialized["capture_schema_version"] == 1
    assert CaptureEnvelope.from_dict(serialized) == envelope
    with pytest.raises(CaptureEnvelopeError, match="ISO 8601"):
        CaptureEnvelope.from_dict({**serialized, "captured_at": "not-a-time"})
    with pytest.raises(CaptureEnvelopeError, match="raw_locator"):
        CaptureEnvelope.from_dict({**serialized, "raw_locator": "../escape.md"})


def test_optional_capture_coverage_validation_and_serialization() -> None:
    coverage = {
        "capture_scope": "reachable-active-branch",
        "completeness_status": "reachable",
        "collection_method": "dom-scroll-reconciliation",
        "completeness_basis": "stable-id-connected-boundaries",
        "message_count": 3,
        "message_role_counts": {"assistant": 1, "other": 0, "user": 2},
    }
    value = metadata(**coverage).normalized()

    assert value.message_role_counts == {"assistant": 1, "other": 0, "user": 2}
    with pytest.raises(CaptureEnvelopeError, match="supplied together"):
        metadata(capture_scope="currently-loaded-dom").validate()
    with pytest.raises(CaptureEnvelopeError, match="sum to message_count"):
        metadata(**{**coverage, "message_count": 4}).validate()
    with pytest.raises(CaptureEnvelopeError, match="completeness_status"):
        metadata(**{**coverage, "completeness_status": "complete"}).validate()


def test_existing_cli_ingestion_needs_no_optional_metadata(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = workspace(tmp_path)
    source_path = tmp_path / "simple.md"
    source_path.write_text("A manual source.\n", encoding="utf-8")

    assert main(["ingest", str(source_path), "--workspace", str(root), "--json"]) == 0
    source = json.loads(capsys.readouterr().out)

    assert source["capture_schema_version"] == 1
    assert source["source_system"] == "manual"
    assert source["capture_mode"] == "file-import"
    assert "source_provider" not in source


def test_sources_show_renders_readable_transcript_and_preserves_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = workspace(tmp_path)
    original = b"# Captured transcript\n\nUser message.\n\nAssistant response.\n"
    source = WorkspaceCaptureService(root, fixed_clock).submit(
        CaptureRequest(
            original,
            "conversation.md",
            CaptureMetadata(source_system="manual", capture_mode="file-import"),
        )
    )

    assert main(["sources", "show", str(source["id"]), "--workspace", str(root)]) == 0
    readable = capsys.readouterr().out
    assert "--- transcript ---\n\n# Document 1\n\n# Captured transcript\n" in readable
    assert "\nUser message.\n\nAssistant response.\n" in readable
    assert "transcript:" not in readable
    assert "\\nUser message" not in readable

    assert (
        main(
            [
                "sources",
                "show",
                str(source["id"]),
                "--workspace",
                str(root),
                "--json",
            ]
        )
        == 0
    )
    structured = json.loads(capsys.readouterr().out)
    assert structured["transcript"].startswith("---\nformat_version: 1\n")
    assert structured["transcript"].endswith(
        "# Document 1\n\n# Captured transcript\n\nUser message.\n\nAssistant response.\n"
    )


def test_file_and_stdin_cli_ingestion_persist_capture_metadata(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = workspace(tmp_path)
    source_path = tmp_path / "claude.txt"
    source_path.write_bytes(b"File capture bytes.\n")
    flags = [
        "--workspace",
        str(root),
        "--source-system",
        "manual-cli",
        "--capture-mode",
        "file-import",
        "--source-provider",
        "Anthropic",
        "--source-product",
        "Claude Code",
        "--source-surface",
        "CLI-agent",
        "--external-conversation-id",
        "session-123",
        "--source-locator",
        "claude://session/123",
        "--occurred-at",
        "2026-08-02T00:00:00+00:00",
        "--title",
        "Claude session",
        "--json",
    ]
    assert main(["ingest", str(source_path), *flags]) == 0
    file_source = json.loads(capsys.readouterr().out)

    stdin_flags = [item for item in flags]
    stdin_flags[stdin_flags.index("file-import")] = "stdin"
    stdin_flags[stdin_flags.index("session-123")] = "session-456"
    stdin_flags[stdin_flags.index("claude://session/123")] = "claude://session/456"
    stdin_flags.extend(["--original-name", "stdin-session.md"])
    assert main(["ingest", "-", *stdin_flags], stdin=BytesIO(b"Stdin capture bytes.\n")) == 0
    stdin_source = json.loads(capsys.readouterr().out)

    assert file_source["source_provider"] == "Anthropic"
    assert file_source["source_product"] == "Claude Code"
    assert file_source["external_conversation_id"] == "session-123"
    assert stdin_source["capture_mode"] == "stdin"
    assert stdin_source["original_filename"] == "stdin-session.md"


def test_connector_contract_uses_shared_ingestion_service(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    sink: CaptureSink = WorkspaceCaptureService(root, fixed_clock)
    original = b"Connector bytes remain immutable.\n"
    request = CaptureRequest(original, "connector.md", metadata())

    source = sink.submit(request)

    assert source["source_provider"] == "OpenAI"
    assert source["workspace_id"]
    assert (root / str(source["raw_locator"])).read_bytes() == original
    normalized = show_source(root, str(source["id"]))
    assert normalized["content_sha256"] == hashlib.sha256(original).hexdigest()


def test_metadata_is_indexed_and_filterable_for_unknown_products(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    service = WorkspaceCaptureService(root, fixed_clock)
    source = service.submit(
        CaptureRequest(
            b"Unknown product payload.\n",
            "future.txt",
            metadata(source_provider="Future Labs", source_product="Unreleased Agent"),
        )
    )

    rows = list_sources(root, source_provider="Future Labs", source_product="Unreleased Agent")

    assert [row["id"] for row in rows] == [source["id"]]
    assert rows[0]["source_surface"] == "browser-chat"
    assert rows[0]["occurred_at"] == "2026-08-01T23:45:00+00:00"
    assert rows[0]["content_hash"] == source["content_sha256"]
    assert list_sources(root, source_product="ChatGPT") == []


def test_coverage_is_canonical_visible_indexed_and_rebuildable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = workspace(tmp_path)
    coverage = {
        "capture_scope": "reachable-active-branch",
        "completeness_status": "partial",
        "collection_method": "dom-scroll-reconciliation",
        "completeness_basis": "maximum-iterations",
        "message_count": 3,
        "message_role_counts": {"user": 2, "assistant": 1, "other": 0},
    }
    source = WorkspaceCaptureService(root, fixed_clock).submit(
        CaptureRequest(b"Coverage snapshot.\n", "coverage.md", metadata(**coverage))
    )
    canonical = root / "sources/discussions" / f"{source['id']}.md"
    canonical_before = canonical.read_bytes()

    shown = show_source(root, str(source["id"]))
    rows_before = list_sources(root)
    assert shown["capture_scope"] == "reachable-active-branch"
    assert shown["message_role_counts"] == coverage["message_role_counts"]
    assert rows_before[0]["completeness_status"] == "partial"
    assert rows_before[0]["message_role_counts"] == coverage["message_role_counts"]

    (root / ".cache/index.sqlite").unlink()
    rebuild_index(root)
    assert list_sources(root) == rows_before
    assert canonical.read_bytes() == canonical_before

    assert main(["sources", "show", str(source["id"]), "--workspace", str(root)]) == 0
    human = capsys.readouterr().out
    assert "capture_scope: reachable-active-branch" in human
    assert "completeness_status: partial" in human
    assert "message_role_counts:" in human
    assert main(["sources", "show", str(source["id"]), "--workspace", str(root), "--json"]) == 0
    structured = json.loads(capsys.readouterr().out)
    assert structured["message_role_counts"] == coverage["message_role_counts"]


def test_identical_capture_is_idempotent_and_reuses_one_blob(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    service = WorkspaceCaptureService(root, fixed_clock)
    original = b"Duplicate payload.\n"
    first_request = CaptureRequest(original, "duplicate.md", metadata())
    first = service.submit(first_request)

    identical = WorkspaceCaptureService(root, lambda: LATER).submit(first_request)

    assert identical == first
    assert identical["captured_at"] == NOW.isoformat()
    assert len(list((root / "sources/discussions").glob("*.md"))) == 1
    assert len(list((root / "sources/raw").iterdir())) == 1


def test_identical_content_with_different_coverage_preserves_both_captures(
    tmp_path: Path,
) -> None:
    root = workspace(tmp_path)
    service = WorkspaceCaptureService(root, fixed_clock)
    original = b"Same snapshot bytes.\n"
    loaded = {
        "capture_scope": "currently-loaded-dom",
        "completeness_status": "unknown",
        "collection_method": "dom-snapshot",
        "completeness_basis": "loaded-dom-only",
        "message_count": 1,
        "message_role_counts": {"user": 1},
    }
    reachable = {
        **loaded,
        "capture_scope": "reachable-active-branch",
        "completeness_status": "reachable",
        "collection_method": "dom-scroll-reconciliation",
        "completeness_basis": "stable-id-connected-boundaries",
    }

    first = service.submit(CaptureRequest(original, "same.md", metadata(**loaded)))
    duplicate = service.submit(CaptureRequest(original, "same.md", metadata(**loaded)))
    second = service.submit(CaptureRequest(original, "same.md", metadata(**reachable)))

    assert duplicate == first
    assert second["id"] != first["id"]
    assert second["raw_locator"] == first["raw_locator"]
    assert len(list((root / "sources/discussions").glob("*.md"))) == 2
    assert len(list((root / "sources/raw").iterdir())) == 1


def test_same_blob_preserves_manual_and_chatgpt_captures(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    service = WorkspaceCaptureService(root, fixed_clock)
    original = b"Shared payload.\n"

    manual = service.submit(
        CaptureRequest(
            original,
            "shared.md",
            CaptureMetadata(source_system="manual", capture_mode="file-import"),
        )
    )
    chatgpt = service.submit(CaptureRequest(original, "shared.md", metadata()))

    assert manual["id"] != chatgpt["id"]
    assert manual["raw_locator"] == chatgpt["raw_locator"]
    assert len(list((root / "sources/discussions").glob("*.md"))) == 2
    assert len(list((root / "sources/raw").iterdir())) == 1
    assert (root / str(manual["raw_locator"])).read_bytes() == original


def test_same_blob_preserves_workspace_and_ai_product_provenance(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    service = WorkspaceCaptureService(root, fixed_clock)
    original = b"Cross-tool shared payload.\n"

    captures = [
        service.submit(
            CaptureRequest(
                original,
                "shared.txt",
                metadata(
                    workspace_id="workspace-one",
                    source_provider="Anthropic",
                    source_product="Claude Code",
                ),
            )
        ),
        service.submit(
            CaptureRequest(
                original,
                "shared.txt",
                metadata(
                    workspace_id="workspace-two",
                    source_provider="OpenAI",
                    source_product="Codex",
                ),
            )
        ),
    ]

    assert len({capture["id"] for capture in captures}) == 2
    assert len({capture["raw_locator"] for capture in captures}) == 1
    assert [row["id"] for row in list_sources(root, workspace_id="workspace-one")] == [
        captures[0]["id"]
    ]
    assert [row["id"] for row in list_sources(root, source_product="Codex")] == [captures[1]["id"]]
    assert len(list_sources(root)) == 2


def test_explicit_capture_identity_conflict_is_rejected_without_mutation(
    tmp_path: Path,
) -> None:
    root = workspace(tmp_path)
    service = WorkspaceCaptureService(root, fixed_clock)
    capture_id = "discussion-explicit-capture"
    first = service.submit(
        CaptureRequest(b"Original bytes.\n", "capture.md", metadata(), capture_id)
    )
    canonical = root / "sources/discussions" / f"{capture_id}.md"
    raw = root / str(first["raw_locator"])
    canonical_before = canonical.read_bytes()
    raw_before = raw.read_bytes()

    with pytest.raises(WorkspaceError, match="capture identity conflict.*content_sha256"):
        service.submit(CaptureRequest(b"Changed bytes.\n", "capture.md", metadata(), capture_id))
    with pytest.raises(WorkspaceError, match="capture identity conflict.*source_provider"):
        service.submit(
            CaptureRequest(
                b"Original bytes.\n",
                "capture.md",
                metadata(source_provider="Anthropic"),
                capture_id,
            )
        )

    assert canonical.read_bytes() == canonical_before
    assert raw.read_bytes() == raw_before
    assert len(list((root / "sources/discussions").glob("*.md"))) == 1
    assert len(list((root / "sources/raw").iterdir())) == 1


def test_evolving_external_conversation_creates_immutable_snapshots(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    service = WorkspaceCaptureService(root, fixed_clock)

    first = service.submit(CaptureRequest(b"Turn one.\n", "conversation.md", metadata()))
    second = service.submit(
        CaptureRequest(b"Turn one.\nTurn two.\n", "conversation.md", metadata())
    )

    assert first["external_conversation_id"] == second["external_conversation_id"]
    assert first["id"] != second["id"]
    assert first["content_sha256"] != second["content_sha256"]
    assert (root / str(first["raw_locator"])).read_bytes() == b"Turn one.\n"
    assert (root / str(second["raw_locator"])).read_bytes() == b"Turn one.\nTurn two.\n"
    assert len(list_sources(root, source_provider="OpenAI")) == 2


def test_legacy_workspace_source_and_index_migrate_on_rebuild(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    original = b"Legacy source.\n"
    digest = hashlib.sha256(original).hexdigest()
    source_id = f"discussion-{digest[:16]}"
    raw_locator = f"sources/raw/{source_id}.md"
    (root / raw_locator).write_bytes(original)
    (root / f"sources/discussions/{source_id}.md").write_text(
        "---\n"
        "format_version: 1\n"
        f"id: {source_id}\n"
        "type: discussion\n"
        f"content_sha256: {digest}\n"
        "original_filename: legacy.md\n"
        "source_system: manual\n"
        "capture_mode: file-import\n"
        "imported_at: '2026-08-01T00:00:00+00:00'\n"
        "title: Legacy\n"
        f"raw_locator: {raw_locator}\n"
        f"locator: intransient://{source_id}\n"
        "---\n\n# Document 1\n\nLegacy source.\n",
        encoding="utf-8",
    )
    index = root / ".cache/index.sqlite"
    index.unlink()
    with sqlite3.connect(index) as connection:
        connection.execute(
            "CREATE TABLE sources(id TEXT PRIMARY KEY, title TEXT, path TEXT, content_hash TEXT)"
        )

    rows = list_sources(root)

    assert rows[0]["id"] == source_id
    assert rows[0]["content_type"] == "text/markdown"
    assert rows[0]["source_provider"] is None
    with sqlite3.connect(index) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(sources)")}
        blob_count = connection.execute("SELECT COUNT(*) FROM content_blobs").fetchone()[0]
    assert {
        "source_provider",
        "source_product",
        "capture_mode",
        "capture_scope",
        "completeness_status",
        "message_role_counts",
    }.issubset(columns)
    assert blob_count == 1
    assert (root / raw_locator).read_bytes() == original
