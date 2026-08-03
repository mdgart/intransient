from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import threading
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

from .capture import (
    CaptureEnvelopeError,
    CaptureMetadata,
    CaptureRequest,
    CaptureSink,
    content_type_for_name,
)
from .mvp import WorkspaceCaptureService, WorkspaceError

RECEIVER_API_VERSION = 1
RECEIVER_HOST = "127.0.0.1"
DEFAULT_RECEIVER_PORT = 43119
MAX_REQUEST_BYTES = 2 * 1024 * 1024
RECEIVER_STATE = Path(".cache/receiver.json")
EXTENSION_ORIGIN = re.compile(r"^chrome-extension://[a-p]{32}$")
ALLOWED_CONTENT_TYPES = {"text/markdown", "text/plain"}
ALLOWED_METADATA_FIELDS = frozenset(asdict(CaptureMetadata()))


class ReceiverError(ValueError):
    pass


@dataclass(frozen=True)
class ReceiverState:
    token: str
    created: bool


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: dict[str, object] | None
    headers: dict[str, str]


def load_or_create_receiver_state(root: Path, supplied_token: str | None = None) -> ReceiverState:
    state_path = root / RECEIVER_STATE
    if supplied_token is not None:
        created = not state_path.exists()
        token = _validate_token(supplied_token)
        _write_receiver_state(state_path, token)
        return ReceiverState(token, created)
    if state_path.is_file():
        try:
            value = json.loads(state_path.read_text(encoding="utf-8"))
            if value.get("version") != RECEIVER_API_VERSION:
                raise ReceiverError("unsupported receiver state version")
            return ReceiverState(_validate_token(value.get("pairing_token")), False)
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            raise ReceiverError("receiver state is malformed; remove it and pair again") from exc
    token = secrets.token_urlsafe(32)
    _write_receiver_state(state_path, token)
    return ReceiverState(token, True)


def _validate_token(value: object) -> str:
    if not isinstance(value, str) or len(value) < 32 or len(value) > 256:
        raise ReceiverError("pairing token must contain between 32 and 256 characters")
    if not value.isascii() or any(character.isspace() for character in value):
        raise ReceiverError("pairing token must be printable ASCII without whitespace")
    return value


def _write_receiver_state(path: Path, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(
                {"version": RECEIVER_API_VERSION, "pairing_token": token},
                stream,
                separators=(",", ":"),
            )
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


class ReceiverApplication:
    def __init__(self, root: Path, token: str, sink: CaptureSink | None = None) -> None:
        self.root = root
        self.token = _validate_token(token)
        self.sink = sink or WorkspaceCaptureService(root)
        self._capture_lock = threading.Lock()

    def dispatch(
        self,
        method: str,
        path: str,
        headers: Mapping[str, str],
        body: bytes = b"",
    ) -> HttpResponse:
        normalized_headers = {key.lower(): value for key, value in headers.items()}
        origin = normalized_headers.get("origin")
        cors = self._cors_headers(origin)
        if method == "OPTIONS":
            return self._preflight(path, normalized_headers, cors)
        if path not in {"/v1/status", "/v1/captures"}:
            return self._error(
                HTTPStatus.NOT_FOUND, "not_found", "Unknown receiver endpoint.", cors
            )
        if origin is not None and not EXTENSION_ORIGIN.fullmatch(origin):
            return self._error(
                HTTPStatus.FORBIDDEN,
                "origin_not_allowed",
                "Only authenticated Chromium extension origins are accepted.",
                {},
            )
        if "cookie" in normalized_headers:
            return self._error(
                HTTPStatus.BAD_REQUEST,
                "ambient_credentials_not_allowed",
                "Cookies are not accepted; use the pairing token.",
                cors,
            )
        if not self._authorized(normalized_headers.get("authorization")):
            return self._error(
                HTTPStatus.UNAUTHORIZED,
                "unauthorized",
                "Supply the receiver pairing token as a Bearer token.",
                cors,
            )
        if method == "GET" and path == "/v1/status":
            return HttpResponse(HTTPStatus.OK, self._status_body(), cors)
        if method == "POST" and path == "/v1/captures":
            return self._capture(normalized_headers, body, cors)
        return self._error(
            HTTPStatus.METHOD_NOT_ALLOWED,
            "method_not_allowed",
            "Method is not supported for this endpoint.",
            cors,
        )

    def _preflight(
        self,
        path: str,
        headers: Mapping[str, str],
        cors: dict[str, str],
    ) -> HttpResponse:
        origin = headers.get("origin")
        if path not in {"/v1/status", "/v1/captures"}:
            return self._error(HTTPStatus.NOT_FOUND, "not_found", "Unknown receiver endpoint.", {})
        if origin is None or not EXTENSION_ORIGIN.fullmatch(origin):
            return self._error(
                HTTPStatus.FORBIDDEN,
                "origin_not_allowed",
                "Only Chromium extension origins may preflight the receiver.",
                {},
            )
        requested_method = headers.get("access-control-request-method", "")
        expected_method = "GET" if path == "/v1/status" else "POST"
        if requested_method != expected_method:
            return self._error(
                HTTPStatus.BAD_REQUEST,
                "invalid_preflight",
                f"Preflight for this endpoint must request {expected_method}.",
                cors,
            )
        requested_headers = {
            item.strip().lower()
            for item in headers.get("access-control-request-headers", "").split(",")
            if item.strip()
        }
        if not requested_headers.issubset({"authorization", "content-type"}):
            return self._error(
                HTTPStatus.BAD_REQUEST,
                "invalid_preflight",
                "Only Authorization and Content-Type request headers are accepted.",
                cors,
            )
        return HttpResponse(HTTPStatus.NO_CONTENT, None, cors)

    def _capture(
        self,
        headers: Mapping[str, str],
        body: bytes,
        cors: dict[str, str],
    ) -> HttpResponse:
        content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            return self._error(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                "unsupported_media_type",
                "Capture submissions require Content-Type: application/json.",
                cors,
            )
        if len(body) > MAX_REQUEST_BYTES:
            return self._error(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                "payload_too_large",
                f"Capture request exceeds the {MAX_REQUEST_BYTES}-byte limit.",
                cors,
            )
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._error(
                HTTPStatus.BAD_REQUEST,
                "malformed_json",
                "Request body must be valid UTF-8 JSON.",
                cors,
            )
        try:
            request = self._request_from_payload(payload)
        except ReceiverError as exc:
            return self._error(HTTPStatus.BAD_REQUEST, "invalid_capture", str(exc), cors)
        with self._capture_lock:
            existing_ids = {path.stem for path in (self.root / "sources/discussions").glob("*.md")}
            try:
                captured = self.sink.submit(request)
            except WorkspaceError as exc:
                if str(exc).startswith("source was saved, but index refresh failed"):
                    return self._error(
                        HTTPStatus.SERVICE_UNAVAILABLE,
                        "index_refresh_failed",
                        "Source was saved, but index refresh failed; run "
                        "'intransient index rebuild --workspace PATH'.",
                        cors,
                    )
                return self._error(
                    HTTPStatus.CONFLICT,
                    "capture_rejected",
                    "Capture conflicted with an existing immutable record.",
                    cors,
                )
        capture_id = str(captured["id"])
        duplicate = capture_id in existing_ids
        return HttpResponse(
            HTTPStatus.OK if duplicate else HTTPStatus.CREATED,
            {
                "version": RECEIVER_API_VERSION,
                "ok": True,
                "status": "already-remembered" if duplicate else "captured",
                "capture": {
                    "id": capture_id,
                    "content_sha256": captured["content_sha256"],
                    "source_provider": captured.get("source_provider"),
                    "source_product": captured.get("source_product"),
                    "source_surface": captured.get("source_surface"),
                },
            },
            cors,
        )

    def _request_from_payload(self, payload: object) -> CaptureRequest:
        if not isinstance(payload, dict):
            raise ReceiverError("capture request must be a JSON object")
        allowed = {
            "capture_request_version",
            "content",
            "original_name",
            "content_type",
            "metadata",
            "capture_id",
        }
        unknown = sorted(set(payload) - allowed)
        if unknown:
            raise ReceiverError("capture request contains unknown fields")
        if payload.get("capture_request_version") != RECEIVER_API_VERSION:
            raise ReceiverError("capture_request_version must be 1")
        content = payload.get("content")
        original_name = payload.get("original_name")
        declared_type = payload.get("content_type")
        metadata_value = payload.get("metadata")
        if not isinstance(content, str):
            raise ReceiverError("content must be a UTF-8 JSON string")
        if not content:
            raise ReceiverError("content must not be empty")
        if not isinstance(original_name, str):
            raise ReceiverError("original_name must be a string")
        if declared_type not in ALLOWED_CONTENT_TYPES:
            raise ReceiverError("content_type must be text/markdown or text/plain")
        if content_type_for_name(original_name) != declared_type:
            raise ReceiverError("content_type must match the original_name extension")
        if not isinstance(metadata_value, dict):
            raise ReceiverError("metadata must be an object")
        unknown_metadata = sorted(set(metadata_value) - ALLOWED_METADATA_FIELDS)
        if unknown_metadata:
            raise ReceiverError("metadata contains unknown fields")
        try:
            metadata = CaptureMetadata(**metadata_value)
            request = CaptureRequest(
                content.encode("utf-8"),
                original_name,
                metadata,
                payload.get("capture_id"),
            )
            request.validate()
        except (CaptureEnvelopeError, TypeError, UnicodeEncodeError) as exc:
            message = str(exc)
            if message.startswith("invalid original filename"):
                message = "original_name must be a safe .md or .txt filename"
            elif message.startswith("invalid capture ID"):
                message = "capture_id must be a valid Intransient discussion ID"
            raise ReceiverError(message) from exc
        return request

    def _status_body(self) -> dict[str, object]:
        try:
            manifest = yaml.safe_load((self.root / "workspace.yaml").read_text(encoding="utf-8"))
            name = manifest["name"]
            workspace_id = manifest["workspace_id"]
        except (OSError, TypeError, KeyError, yaml.YAMLError) as exc:
            raise ReceiverError("workspace manifest is malformed") from exc
        return {
            "version": RECEIVER_API_VERSION,
            "ok": True,
            "receiver": "intransient-local",
            "workspace": {"name": name, "id": workspace_id},
            "payload_limit_bytes": MAX_REQUEST_BYTES,
        }

    def _authorized(self, authorization: str | None) -> bool:
        if authorization is None or not authorization.startswith("Bearer "):
            return False
        return hmac.compare_digest(authorization.removeprefix("Bearer "), self.token)

    @staticmethod
    def _cors_headers(origin: str | None) -> dict[str, str]:
        if origin is None or not EXTENSION_ORIGIN.fullmatch(origin):
            return {}
        return {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": "Authorization, Content-Type",
            "Vary": "Origin",
        }

    @staticmethod
    def _error(
        status: int,
        code: str,
        message: str,
        headers: dict[str, str],
    ) -> HttpResponse:
        return HttpResponse(
            status,
            {
                "version": RECEIVER_API_VERSION,
                "ok": False,
                "error": {"code": code, "message": message},
            },
            headers,
        )


class _ReceiverServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def create_receiver_server(
    application: ReceiverApplication,
    port: int = DEFAULT_RECEIVER_PORT,
) -> ThreadingHTTPServer:
    if not 1024 <= port <= 65535 and port != 0:
        raise ReceiverError("receiver port must be 0 for testing or between 1024 and 65535")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            self._dispatch()

        def do_POST(self) -> None:  # noqa: N802
            self._dispatch()

        def do_OPTIONS(self) -> None:  # noqa: N802
            self._dispatch()

        def do_PUT(self) -> None:  # noqa: N802
            self._dispatch()

        def do_PATCH(self) -> None:  # noqa: N802
            self._dispatch()

        def do_DELETE(self) -> None:  # noqa: N802
            self._dispatch()

        def _dispatch(self) -> None:
            cors = application._cors_headers(self.headers.get("Origin"))
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                response = ReceiverApplication._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_content_length",
                    "Content-Length must be a non-negative integer.",
                    cors,
                )
            else:
                response = None
            if response is None and length < 0:
                response = ReceiverApplication._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_content_length",
                    "Content-Length must be a non-negative integer.",
                    cors,
                )
            elif response is None and length > MAX_REQUEST_BYTES:
                response = ReceiverApplication._error(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    "payload_too_large",
                    f"Capture request exceeds the {MAX_REQUEST_BYTES}-byte limit.",
                    cors,
                )
            elif response is None:
                body = self.rfile.read(length) if length else b""
                response = application.dispatch(self.command, self.path, self.headers, body)
            encoded = (
                json.dumps(response.body, separators=(",", ":")).encode("utf-8")
                if response.body is not None
                else b""
            )
            self.send_response(response.status)
            for key, value in response.headers.items():
                self.send_header(key, value)
            if encoded:
                self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if encoded:
                self.wfile.write(encoded)

        def log_message(self, format: str, *args: object) -> None:
            return

    return _ReceiverServer((RECEIVER_HOST, port), Handler)


def start_receiver(root: Path, port: int, supplied_token: str | None = None) -> None:
    state = load_or_create_receiver_state(root, supplied_token)
    application = ReceiverApplication(root, state.token)
    server = create_receiver_server(application, port)
    actual_port = server.server_address[1]
    manifest = yaml.safe_load((root / "workspace.yaml").read_text(encoding="utf-8"))
    print(f"Intransient receiver: http://{RECEIVER_HOST}:{actual_port}")
    print(f"Workspace: {manifest['name']}")
    if state.created:
        print(f"New pairing token (shown once): {state.token}")
    else:
        print("Existing pairing state reused.")
    print("Keep this terminal open; press Ctrl-C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        print("Intransient receiver stopped.")
