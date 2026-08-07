from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Protocol

CAPTURE_ENVELOPE_VERSION = 1
CAPTURE_ID = re.compile(r"^discussion-[A-Za-z0-9][A-Za-z0-9._-]*$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
COVERAGE_VALUE = re.compile(r"^[a-z][a-z0-9-]{1,63}$")
CAPTURE_SCOPES = {"currently-loaded-dom", "reachable-active-branch"}
COMPLETENESS_STATUSES = {"unknown", "partial", "reachable"}
COLLECTION_METHODS = {"dom-snapshot", "dom-scroll-reconciliation"}
COVERAGE_FIELDS = (
    "capture_scope",
    "completeness_status",
    "collection_method",
    "completeness_basis",
    "message_count",
    "message_role_counts",
)


class CaptureEnvelopeError(ValueError):
    pass


def content_type_for_name(original_name: str) -> str:
    return "text/markdown" if Path(original_name).suffix.lower() == ".md" else "text/plain"


def _validate_timestamp(value: str | None, field: str) -> None:
    if value is None:
        return
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CaptureEnvelopeError(f"{field} must be an ISO 8601 timestamp") from exc


@dataclass(frozen=True)
class CaptureMetadata:
    source_system: str = "manual"
    capture_mode: str = "file-import"
    title: str | None = None
    source_provider: str | None = None
    source_product: str | None = None
    source_surface: str | None = None
    occurred_at: str | None = None
    occurred_from: str | None = None
    occurred_to: str | None = None
    external_conversation_id: str | None = None
    workspace_id: str | None = None
    project_id: str | None = None
    source_locator: str | None = None
    capture_scope: str | None = None
    completeness_status: str | None = None
    collection_method: str | None = None
    completeness_basis: str | None = None
    message_count: int | None = None
    message_role_counts: dict[str, int] | None = None

    def validate(self) -> None:
        for field, value in asdict(self).items():
            if value is None:
                continue
            if field in {"message_count", "message_role_counts"}:
                continue
            if not isinstance(value, str):
                raise CaptureEnvelopeError(f"{field} must be a string when supplied")
            if not value.strip():
                raise CaptureEnvelopeError(f"{field} must not be empty")
        for field in ("occurred_at", "occurred_from", "occurred_to"):
            _validate_timestamp(getattr(self, field), field)
        if (self.occurred_from is None) != (self.occurred_to is None):
            raise CaptureEnvelopeError(
                "occurred_from and occurred_to must be supplied together for a time range"
            )
        if self.occurred_at and self.occurred_from:
            raise CaptureEnvelopeError("occurred_at cannot be combined with an occurred time range")
        supplied_coverage = [getattr(self, field) is not None for field in COVERAGE_FIELDS]
        if any(supplied_coverage) and not all(supplied_coverage):
            raise CaptureEnvelopeError("capture coverage fields must be supplied together")
        if not any(supplied_coverage):
            return
        if self.capture_scope not in CAPTURE_SCOPES:
            raise CaptureEnvelopeError("capture_scope is not supported")
        if self.completeness_status not in COMPLETENESS_STATUSES:
            raise CaptureEnvelopeError("completeness_status is not supported")
        if self.collection_method not in COLLECTION_METHODS:
            raise CaptureEnvelopeError("collection_method is not supported")
        if not COVERAGE_VALUE.fullmatch(self.completeness_basis or ""):
            raise CaptureEnvelopeError("completeness_basis must be a categorical value")
        if isinstance(self.message_count, bool) or not isinstance(self.message_count, int):
            raise CaptureEnvelopeError("message_count must be an integer")
        if self.message_count < 0:
            raise CaptureEnvelopeError("message_count must not be negative")
        if not isinstance(self.message_role_counts, dict):
            raise CaptureEnvelopeError("message_role_counts must be an object")
        for role, count in self.message_role_counts.items():
            if not isinstance(role, str) or not COVERAGE_VALUE.fullmatch(role):
                raise CaptureEnvelopeError("message_role_counts contains an invalid role")
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise CaptureEnvelopeError(
                    "message_role_counts values must be non-negative integers"
                )
        if sum(self.message_role_counts.values()) != self.message_count:
            raise CaptureEnvelopeError("message_role_counts must sum to message_count")

    def normalized(self, default_workspace_id: str | None = None) -> CaptureMetadata:
        self.validate()
        values: dict[str, object] = {}
        for field, value in asdict(self).items():
            if value is None:
                values[field] = None
            elif field == "message_role_counts":
                values[field] = dict(sorted(value.items()))
            elif field == "message_count":
                values[field] = value
            elif field.startswith("occurred_"):
                values[field] = _normalize_timestamp(value)
            else:
                values[field] = value.strip()
        values["workspace_id"] = values["workspace_id"] or default_workspace_id
        normalized = replace(self, **values)
        normalized.validate()
        return normalized


@dataclass(frozen=True)
class CaptureRequest:
    content: bytes
    original_name: str
    metadata: CaptureMetadata
    capture_id: str | None = None

    def validate(self) -> None:
        if not isinstance(self.content, bytes):
            raise CaptureEnvelopeError("capture content must be bytes")
        if not self.original_name or Path(self.original_name).name != self.original_name:
            raise CaptureEnvelopeError(f"invalid original filename: {self.original_name!r}")
        if Path(self.original_name).suffix.lower() not in {".md", ".txt"}:
            raise CaptureEnvelopeError("capture accepts only .md and .txt content")
        if self.capture_id is not None and not CAPTURE_ID.fullmatch(self.capture_id):
            raise CaptureEnvelopeError(f"invalid capture ID: {self.capture_id!r}")
        self.metadata.validate()


class CaptureSink(Protocol):
    def submit(self, request: CaptureRequest) -> dict[str, object]: ...


@dataclass(frozen=True)
class CaptureEnvelope:
    capture_schema_version: int
    id: str
    source_system: str
    capture_mode: str
    captured_at: str
    original_filename: str
    content_type: str
    content_sha256: str
    raw_locator: str
    workspace_id: str | None = None
    project_id: str | None = None
    source_provider: str | None = None
    source_product: str | None = None
    source_surface: str | None = None
    occurred_at: str | None = None
    occurred_from: str | None = None
    occurred_to: str | None = None
    external_conversation_id: str | None = None
    source_locator: str | None = None
    capture_scope: str | None = None
    completeness_status: str | None = None
    collection_method: str | None = None
    completeness_basis: str | None = None
    message_count: int | None = None
    message_role_counts: dict[str, int] | None = None

    def validate(self) -> None:
        if self.capture_schema_version != CAPTURE_ENVELOPE_VERSION:
            raise CaptureEnvelopeError("unsupported capture envelope version")
        if not CAPTURE_ID.fullmatch(self.id):
            raise CaptureEnvelopeError(f"invalid capture ID: {self.id!r}")
        if not self.source_system.strip() or not self.capture_mode.strip():
            raise CaptureEnvelopeError("source_system and capture_mode are required")
        if (
            not self.original_filename
            or Path(self.original_filename).name != self.original_filename
        ):
            raise CaptureEnvelopeError("invalid original filename")
        if self.content_type not in {"text/markdown", "text/plain"}:
            raise CaptureEnvelopeError(f"unsupported content type: {self.content_type}")
        if not SHA256.fullmatch(self.content_sha256):
            raise CaptureEnvelopeError("content_sha256 must be a lowercase SHA-256 digest")
        if self.workspace_id is not None and not self.workspace_id.strip():
            raise CaptureEnvelopeError("workspace_id must not be empty")
        raw = PurePosixPath(self.raw_locator)
        if raw.is_absolute() or ".." in raw.parts or not str(raw).startswith("sources/raw/"):
            raise CaptureEnvelopeError("raw_locator must be a safe workspace-relative raw path")
        _validate_timestamp(self.captured_at, "captured_at")
        metadata = CaptureMetadata(
            source_system=self.source_system,
            capture_mode=self.capture_mode,
            source_provider=self.source_provider,
            source_product=self.source_product,
            source_surface=self.source_surface,
            occurred_at=self.occurred_at,
            occurred_from=self.occurred_from,
            occurred_to=self.occurred_to,
            external_conversation_id=self.external_conversation_id,
            workspace_id=self.workspace_id,
            project_id=self.project_id,
            source_locator=self.source_locator,
            capture_scope=self.capture_scope,
            completeness_status=self.completeness_status,
            collection_method=self.collection_method,
            completeness_basis=self.completeness_basis,
            message_count=self.message_count,
            message_role_counts=self.message_role_counts,
        )
        metadata.validate()

    def to_dict(self) -> dict[str, object]:
        self.validate()
        return {key: value for key, value in asdict(self).items() if value is not None}

    @classmethod
    def from_dict(cls, value: dict[str, object]) -> CaptureEnvelope:
        original_name = str(value.get("original_filename", ""))
        envelope = cls(
            capture_schema_version=int(
                value.get("capture_schema_version", CAPTURE_ENVELOPE_VERSION)
            ),
            id=str(value.get("id", "")),
            source_system=str(value.get("source_system", "manual")),
            capture_mode=str(value.get("capture_mode", "file-import")),
            captured_at=str(value.get("captured_at", value.get("imported_at", ""))),
            original_filename=original_name,
            content_type=str(value.get("content_type", content_type_for_name(original_name))),
            content_sha256=str(value.get("content_sha256", "")),
            raw_locator=str(value.get("raw_locator", "")),
            workspace_id=_optional(value, "workspace_id"),
            project_id=_optional(value, "project_id"),
            source_provider=_optional(value, "source_provider"),
            source_product=_optional(value, "source_product"),
            source_surface=_optional(value, "source_surface"),
            occurred_at=_optional(value, "occurred_at"),
            occurred_from=_optional(value, "occurred_from"),
            occurred_to=_optional(value, "occurred_to"),
            external_conversation_id=_optional(value, "external_conversation_id"),
            source_locator=_optional(value, "source_locator"),
            capture_scope=_optional(value, "capture_scope"),
            completeness_status=_optional(value, "completeness_status"),
            collection_method=_optional(value, "collection_method"),
            completeness_basis=_optional(value, "completeness_basis"),
            message_count=_optional_int(value, "message_count"),
            message_role_counts=_optional_counts(value, "message_role_counts"),
        )
        envelope.validate()
        return envelope


def _optional(value: dict[str, object], key: str) -> str | None:
    item = value.get(key)
    return str(item) if item is not None else None


def _optional_int(value: dict[str, object], key: str) -> int | None:
    item = value.get(key)
    return item if isinstance(item, int) and not isinstance(item, bool) else None


def _optional_counts(value: dict[str, object], key: str) -> dict[str, int] | None:
    item = value.get(key)
    return item if isinstance(item, dict) else None  # type: ignore[return-value]


PROVENANCE_FIELDS = (
    "source_system",
    "capture_mode",
    "original_filename",
    "content_type",
    "project_id",
    "source_provider",
    "source_product",
    "source_surface",
    "occurred_at",
    "occurred_from",
    "occurred_to",
    "external_conversation_id",
    "workspace_id",
    "source_locator",
    "capture_scope",
    "completeness_status",
    "collection_method",
    "completeness_basis",
    "message_count",
    "message_role_counts",
)


def provenance(envelope: CaptureEnvelope, title: str | None) -> dict[str, object]:
    values = envelope.to_dict()
    return {"title": title, **{field: values.get(field) for field in PROVENANCE_FIELDS}}


def capture_identity(
    content_sha256: str,
    original_name: str,
    content_type: str,
    metadata: CaptureMetadata,
) -> str:
    """Derive retry-stable capture identity without using the generated capture timestamp."""
    values = {
        "content_sha256": content_sha256,
        "original_filename": original_name,
        "content_type": content_type,
        **asdict(metadata),
    }
    encoded = json.dumps(values, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return f"discussion-capture-{hashlib.sha256(encoded.encode()).hexdigest()[:24]}"


def request_provenance(
    original_name: str,
    content_type: str,
    metadata: CaptureMetadata,
) -> dict[str, object]:
    values = asdict(metadata)
    return {
        "title": metadata.title,
        "original_filename": original_name,
        "content_type": content_type,
        **{field: values.get(field) for field in PROVENANCE_FIELDS if field in values},
    }


def _normalize_timestamp(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC)
    return parsed.isoformat()
