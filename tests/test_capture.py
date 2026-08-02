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
    show_source,
)
from intransient_distill.product_cli import main

NOW = datetime(2026, 8, 2, 1, 2, 3, tzinfo=UTC)


def fixed_clock() -> datetime:
    return NOW


def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    initialize(root, "Capture Test", fixed_clock)
    return root


def metadata(**overrides: str | None) -> CaptureMetadata:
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


def test_duplicate_metadata_semantics_are_explicit_and_non_mutating(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    service = WorkspaceCaptureService(root, fixed_clock)
    original = b"Duplicate payload.\n"
    first_request = CaptureRequest(original, "duplicate.md", metadata())
    first = service.submit(first_request)
    canonical = root / "sources/discussions" / f"{first['id']}.md"
    raw = root / str(first["raw_locator"])
    canonical_before = canonical.read_bytes()
    raw_before = raw.read_bytes()

    identical = service.submit(first_request)
    assert identical == first

    minimal_metadata = metadata(source_locator=None)
    minimal_root = tmp_path / "minimal"
    initialize(minimal_root, "Minimal", fixed_clock)
    minimal_service = WorkspaceCaptureService(minimal_root, fixed_clock)
    minimal_service.submit(CaptureRequest(original, "duplicate.md", minimal_metadata))
    with pytest.raises(WorkspaceError, match="additional metadata.*source_locator"):
        minimal_service.submit(first_request)

    with pytest.raises(WorkspaceError, match="conflicting provenance.*source_provider"):
        service.submit(
            CaptureRequest(original, "duplicate.md", metadata(source_provider="Anthropic"))
        )
    assert canonical.read_bytes() == canonical_before
    assert raw.read_bytes() == raw_before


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
    assert {"source_provider", "source_product", "capture_mode"}.issubset(columns)
    assert (root / raw_locator).read_bytes() == original
