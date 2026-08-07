from __future__ import annotations

import hashlib
import http.client
import json
import os
import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from intransient_distill.capture import CaptureRequest
from intransient_distill.mvp import (
    WorkspaceCaptureService,
    initialize,
    list_sources,
    rebuild_index,
    show_source,
)
from intransient_distill.product_cli import main
from intransient_distill.receiver import (
    DEFAULT_RECEIVER_PORT,
    MAX_REQUEST_BYTES,
    RECEIVER_HOST,
    ReceiverApplication,
    create_receiver_server,
    load_or_create_receiver_state,
)

TOKEN = "receiver-test-token-that-is-at-least-thirty-two-characters"
ORIGIN = f"chrome-extension://{'a' * 32}"


def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    initialize(root, "Browser Capture Test")
    return root


def headers(token: str = TOKEN, origin: str | None = ORIGIN) -> dict[str, str]:
    result = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }
    if origin is not None:
        result["Origin"] = origin
    return result


def payload(content: str = "# Synthetic conversation\n\n## User\n\nHello.\n") -> dict[str, object]:
    return {
        "capture_request_version": 1,
        "content": content,
        "original_name": "synthetic-conversation.md",
        "content_type": "text/markdown",
        "metadata": {
            "source_system": "chatgpt-browser-extension",
            "capture_mode": "browser-extension",
            "title": "Synthetic conversation",
            "source_provider": "openai",
            "source_product": "chatgpt",
            "source_surface": "browser-chat",
            "external_conversation_id": "00000000-0000-4000-8000-000000000001",
            "source_locator": "https://chatgpt.com/c/00000000-0000-4000-8000-000000000001",
            "capture_scope": "currently-loaded-dom",
            "completeness_status": "unknown",
            "collection_method": "dom-snapshot",
            "completeness_basis": "loaded-dom-only",
            "message_count": 1,
            "message_role_counts": {"user": 1, "assistant": 0, "other": 0},
        },
    }


def submit(
    application: ReceiverApplication,
    value: object,
    request_headers: dict[str, str] | None = None,
):
    return application.dispatch(
        "POST",
        "/v1/captures",
        request_headers or headers(),
        json.dumps(value).encode("utf-8"),
    )


def test_default_server_binds_only_to_loopback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = workspace(tmp_path)

    class FakeServer:
        def __init__(self, address: tuple[str, int], handler: object) -> None:
            self.server_address = address
            self.handler = handler

    monkeypatch.setattr("intransient_distill.receiver._ReceiverServer", FakeServer)
    server = create_receiver_server(ReceiverApplication(root, TOKEN), 0)

    assert RECEIVER_HOST == "127.0.0.1"
    assert server.server_address[0] == "127.0.0.1"
    assert DEFAULT_RECEIVER_PORT > 1024


def test_pairing_token_generation_reuse_validation_and_permissions(tmp_path: Path) -> None:
    root = workspace(tmp_path)

    generated = load_or_create_receiver_state(root)
    reused = load_or_create_receiver_state(root)

    assert generated.created is True
    assert reused.created is False
    assert generated.token == reused.token
    assert len(generated.token) >= 32
    state_path = root / ".cache/receiver.json"
    assert generated.token in state_path.read_text(encoding="utf-8")
    if os.name == "posix":
        assert state_path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="between 32 and 256"):
        load_or_create_receiver_state(root, "too-short")


def test_status_requires_token_and_never_exposes_path_or_secret(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    application = ReceiverApplication(root, TOKEN)

    unauthorized = application.dispatch("GET", "/v1/status", {"Origin": ORIGIN})
    wrong_token = application.dispatch(
        "GET",
        "/v1/status",
        headers(token="different-token-that-is-also-at-least-thirty-two-characters"),
    )
    authorized = application.dispatch("GET", "/v1/status", headers())
    serialized = json.dumps(authorized.body)

    assert unauthorized.status == 401
    assert wrong_token.status == 401
    assert unauthorized.body["error"]["code"] == "unauthorized"  # type: ignore[index]
    assert authorized.status == 200
    assert authorized.body["workspace"]["name"] == "Browser Capture Test"  # type: ignore[index]
    assert str(root) not in serialized
    assert TOKEN not in serialized


def test_origin_cookie_and_cors_preflight_policy(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    application = ReceiverApplication(root, TOKEN)

    web_origin = application.dispatch("GET", "/v1/status", headers(origin="https://chatgpt.com"))
    cookie_headers = {**headers(), "Cookie": "ambient=session"}
    cookies = application.dispatch("GET", "/v1/status", cookie_headers)
    preflight = application.dispatch(
        "OPTIONS",
        "/v1/captures",
        {
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, content-type",
        },
    )
    rejected_preflight = application.dispatch(
        "OPTIONS",
        "/v1/captures",
        {
            "Origin": "https://chatgpt.com",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert web_origin.status == 403
    assert cookies.status == 400
    assert preflight.status == 204
    assert preflight.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert "Access-Control-Allow-Credentials" not in preflight.headers
    assert rejected_preflight.status == 403


@pytest.mark.parametrize(
    ("body", "request_headers", "code"),
    [
        (b"{", headers(), "malformed_json"),
        (
            json.dumps({**payload(), "unexpected": True}).encode(),
            headers(),
            "invalid_capture",
        ),
        (
            json.dumps({**payload(), "content_type": "text/html"}).encode(),
            headers(),
            "invalid_capture",
        ),
        (json.dumps(payload("\ud800")).encode(), headers(), "invalid_capture"),
        (
            json.dumps(payload()).encode(),
            {**headers(), "Content-Type": "text/plain"},
            "unsupported_media_type",
        ),
    ],
)
def test_capture_rejects_malformed_or_unsupported_requests(
    tmp_path: Path,
    body: bytes,
    request_headers: dict[str, str],
    code: str,
) -> None:
    application = ReceiverApplication(workspace(tmp_path), TOKEN)

    response = application.dispatch("POST", "/v1/captures", request_headers, body)

    assert response.status >= 400
    assert response.body["error"]["code"] == code  # type: ignore[index]


def test_capture_enforces_payload_size_limit(tmp_path: Path) -> None:
    application = ReceiverApplication(workspace(tmp_path), TOKEN)

    response = application.dispatch(
        "POST", "/v1/captures", headers(), b"x" * (MAX_REQUEST_BYTES + 1)
    )

    assert response.status == 413
    assert response.body["error"]["code"] == "payload_too_large"  # type: ignore[index]


def test_capture_rejects_incomplete_or_inconsistent_coverage_metadata(tmp_path: Path) -> None:
    application = ReceiverApplication(workspace(tmp_path), TOKEN)
    incomplete = payload()
    del incomplete["metadata"]["completeness_basis"]  # type: ignore[index]
    inconsistent = payload()
    inconsistent["metadata"]["message_count"] = 2  # type: ignore[index]

    incomplete_response = submit(application, incomplete)
    inconsistent_response = submit(application, inconsistent)

    assert incomplete_response.status == 400
    assert inconsistent_response.status == 400
    assert incomplete_response.body["error"]["code"] == "invalid_capture"  # type: ignore[index]


@dataclass
class RecordingSink:
    requests: list[CaptureRequest] = field(default_factory=list)

    def submit(self, request: CaptureRequest) -> dict[str, object]:
        self.requests.append(request)
        return {
            "id": "discussion-recording-sink",
            "content_sha256": hashlib.sha256(request.content).hexdigest(),
            "source_provider": request.metadata.source_provider,
            "source_product": request.metadata.source_product,
            "source_surface": request.metadata.source_surface,
        }


def test_capture_delegates_exact_utf8_bytes_to_capture_sink(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    sink = RecordingSink()
    application = ReceiverApplication(root, TOKEN, sink)
    text = "# Café ☕\n\nExact UTF-8 bytes.\n"

    response = submit(application, payload(text))

    assert response.status == 201
    assert sink.requests[0].content == text.encode("utf-8")
    assert sink.requests[0].metadata.source_provider == "openai"
    assert sink.requests[0].metadata.capture_scope == "currently-loaded-dom"
    assert sink.requests[0].metadata.message_role_counts == {
        "user": 1,
        "assistant": 0,
        "other": 0,
    }
    assert str(root) not in json.dumps(response.body)
    assert TOKEN not in json.dumps(response.body)


def test_browser_capture_idempotency_snapshots_index_and_rebuild(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    application = ReceiverApplication(root, TOKEN)
    first_payload = payload()

    first = submit(application, first_payload)
    duplicate = submit(application, first_payload)
    expanded_payload = payload(
        "# Synthetic conversation\n\n## User\n\nHello.\n\n## Assistant\n\nHi.\n"
    )
    expanded_payload["metadata"]["message_count"] = 2  # type: ignore[index]
    expanded_payload["metadata"]["message_role_counts"] = {  # type: ignore[index]
        "user": 1,
        "assistant": 1,
        "other": 0,
    }
    expanded = submit(application, expanded_payload)

    assert first.status == 201
    assert first.body["status"] == "captured"  # type: ignore[index]
    assert duplicate.status == 200
    assert duplicate.body["status"] == "already-remembered"  # type: ignore[index]
    assert expanded.status == 201
    first_id = first.body["capture"]["id"]  # type: ignore[index]
    expanded_id = expanded.body["capture"]["id"]  # type: ignore[index]
    assert first_id != expanded_id
    assert len(list((root / "sources/raw").iterdir())) == 2
    assert len(list((root / "sources/discussions").glob("*.md"))) == 2
    canonical_bytes = b"".join(
        path.read_bytes()
        for directory in ("sources", "proposals", "reviews", "knowledge")
        for path in (root / directory).rglob("*")
        if path.is_file()
    )
    assert TOKEN.encode() not in canonical_bytes
    rows_before = list_sources(root, source_provider="openai", source_product="chatgpt")
    assert {row["id"] for row in rows_before} == {first_id, expanded_id}
    assert show_source(root, first_id)["source_surface"] == "browser-chat"
    assert show_source(root, first_id)["capture_scope"] == "currently-loaded-dom"

    rebuild_index(root)
    rows_after = list_sources(root, source_provider="openai", source_product="chatgpt")
    assert rows_after == rows_before
    with sqlite3.connect(root / ".cache/index.sqlite") as connection:
        assert connection.execute("SELECT COUNT(*) FROM content_blobs").fetchone()[0] == 2


def test_offline_loopback_http_capture_smoke(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    server = create_receiver_server(ReceiverApplication(root, TOKEN), 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    connection = http.client.HTTPConnection(RECEIVER_HOST, server.server_address[1], timeout=5)
    try:
        encoded = json.dumps(payload()).encode("utf-8")
        connection.request(
            "POST",
            "/v1/captures",
            encoded,
            {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
        )
        response = connection.getresponse()
        result = json.loads(response.read())

        assert response.status == 201
        assert result["status"] == "captured"
        assert len(list_sources(root, source_provider="openai", source_product="chatgpt")) == 1
    finally:
        connection.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert thread.is_alive() is False


def test_index_failure_keeps_canonical_capture_and_returns_safe_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = workspace(tmp_path)
    application = ReceiverApplication(root, TOKEN, WorkspaceCaptureService(root))

    def fail_rebuild(_: Path) -> Path:
        raise RuntimeError("synthetic index failure at /private/secret/workspace")

    monkeypatch.setattr("intransient_distill.mvp.rebuild_index", fail_rebuild)
    response = submit(application, payload())
    serialized = json.dumps(response.body)

    assert response.status == 503
    assert response.body["error"]["code"] == "index_refresh_failed"  # type: ignore[index]
    assert len(list((root / "sources/raw").iterdir())) == 1
    assert len(list((root / "sources/discussions").glob("*.md"))) == 1
    assert str(root) not in serialized
    assert "private/secret" not in serialized


def test_receiver_cli_reuses_workspace_resolution_and_custom_port(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = workspace(tmp_path)
    calls: list[tuple[Path, int, str | None]] = []
    monkeypatch.setattr(
        "intransient_distill.product_cli.start_receiver",
        lambda resolved, port, token: calls.append((resolved, port, token)),
    )

    result = main(
        [
            "receiver",
            "start",
            "--workspace",
            str(root),
            "--port",
            "43120",
            "--pairing-token",
            TOKEN,
        ]
    )

    assert result == 0
    assert calls == [(root, 43120, TOKEN)]
