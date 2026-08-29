from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from .capture import (
    CAPTURE_ENVELOPE_VERSION,
    CaptureEnvelope,
    CaptureEnvelopeError,
    CaptureMetadata,
    CaptureRequest,
    capture_identity,
    content_type_for_name,
    provenance,
    request_provenance,
)
from .model import OpenAIProvider, Provider
from .prompt import build_provider_input, canonical_document_locators, validate_prompt_version
from .schema import load_output_schema
from .validation import ALLOWED_TYPES, parse_and_validate

FORMAT_VERSION = 1
SCHEMA_VERSION = "0.1"
MANIFEST = "workspace.yaml"
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
DISCUSSION_ID = re.compile(r"^discussion-[A-Za-z0-9][A-Za-z0-9._-]*$")
FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
DOCUMENT = re.compile(r"^# Document \d+\s*$", re.MULTILINE)
SAFE_SCOPE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*$")
GOVERNANCE_FIELDS = ("topic", "scope", "authority", "valid_from", "valid_until")
AUTHORITY_POLICY = "governance/authorities.yaml"
ROOT_SCOPE = "/"
KNOWLEDGE_RELATIONSHIPS = ("derived_from", "supersedes", "supports")
Clock = Callable[[], datetime]


class WorkspaceError(ValueError):
    pass


def utc_now() -> datetime:
    return datetime.now(UTC)


def _timestamp(clock: Clock) -> str:
    return clock().astimezone(UTC).isoformat()


def _slug(value: str, label: str = "identifier") -> str:
    if not SAFE_ID.fullmatch(value) or value in {".", ".."}:
        raise WorkspaceError(f"invalid {label}: {value!r}")
    return value


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _atomic_text(path: Path, text: str) -> None:
    _atomic_write(path, text.encode("utf-8"))


class _ReadableDumper(yaml.SafeDumper):
    pass


def _represent_string(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_ReadableDumper.add_representer(str, _represent_string)


def _yaml_text(value: dict[str, Any]) -> str:
    return yaml.dump(value, Dumper=_ReadableDumper, sort_keys=False, allow_unicode=True)


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise WorkspaceError(f"malformed canonical file {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise WorkspaceError(f"malformed canonical file {path}: expected a mapping")
    return value


def _parse_markdown(path: Path) -> tuple[dict[str, Any], str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise WorkspaceError(f"malformed canonical file {path}: {exc}") from exc
    match = FRONTMATTER.match(text)
    if not match:
        raise WorkspaceError(f"malformed canonical file {path}: missing YAML frontmatter")
    try:
        metadata = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise WorkspaceError(f"malformed canonical file {path}: {exc}") from exc
    if not isinstance(metadata, dict):
        raise WorkspaceError(f"malformed canonical file {path}: invalid frontmatter")
    return metadata, text[match.end() :]


def _markdown(metadata: dict[str, Any], body: str) -> str:
    return f"---\n{_yaml_text(metadata)}---\n\n{body.rstrip()}\n"


def resolve_workspace(explicit: Path | None = None) -> Path:
    candidate = explicit
    if candidate is None and os.environ.get("INTRANSIENT_WORKSPACE"):
        candidate = Path(os.environ["INTRANSIENT_WORKSPACE"])
    if candidate is None:
        current = Path.cwd()
        if (current / MANIFEST).is_file():
            candidate = current
        else:
            raise WorkspaceError(
                "workspace required: pass --workspace, set INTRANSIENT_WORKSPACE, "
                "or run inside a directory containing workspace.yaml"
            )
    root = candidate.expanduser().resolve()
    if not (root / MANIFEST).is_file():
        raise WorkspaceError(f"not an Intransient workspace: {root}")
    _load_yaml(root / MANIFEST)
    return root


def initialize(path: Path, name: str, clock: Clock = utc_now) -> dict[str, Any]:
    if not name.strip():
        raise WorkspaceError("workspace name is required")
    root = path.expanduser().resolve()
    manifest_path = root / MANIFEST
    if manifest_path.exists():
        return _load_yaml(manifest_path)
    root.mkdir(parents=True, exist_ok=True)
    for relative in (
        "sources/raw",
        "sources/discussions",
        "proposals",
        "reviews",
        "knowledge/discussion",
        "knowledge/decision",
        "knowledge/spec",
        "knowledge/artifact",
        "lenses",
        "governance",
        ".cache/provider-responses",
    ):
        (root / relative).mkdir(parents=True, exist_ok=True)
    manifest = {
        "format_version": FORMAT_VERSION,
        "name": name,
        "created_at": _timestamp(clock),
        "workspace_id": f"workspace-{uuid.uuid4()}",
    }
    _atomic_text(manifest_path, _yaml_text(manifest))
    _atomic_text(root / ".gitignore", ".cache/\n**/raw-response*.json\n")
    rebuild_index(root)
    return manifest


def _discussion_files(root: Path) -> list[Path]:
    return sorted((root / "sources/discussions").glob("*.md"))


def _knowledge_files(root: Path) -> list[Path]:
    return sorted((root / "knowledge").glob("*/*.md"))


def _lens_files(root: Path) -> list[Path]:
    return sorted((root / "lenses").glob("*.yaml"))


def _authority_policy_path(root: Path) -> Path:
    return root / AUTHORITY_POLICY


def parse_instant(value: Any, label: str) -> datetime:
    """Parse one canonical ISO-8601 instant; naive values are rejected, not guessed."""
    if not isinstance(value, str) or not value.strip():
        raise WorkspaceError(f"{label} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise WorkspaceError(f"{label} is not a valid ISO-8601 timestamp: {value!r}") from exc
    if parsed.tzinfo is None:
        raise WorkspaceError(f"{label} must include a UTC offset: {value!r}")
    return parsed.astimezone(UTC)


def normalize_scope(value: Any, label: str = "scope") -> str:
    """Return a canonical '/'-separated scope path; ROOT_SCOPE means the whole project."""
    if not isinstance(value, str) or not value.strip():
        raise WorkspaceError(f"{label} is required")
    candidate = value.strip().strip("/")
    if not candidate:
        return ROOT_SCOPE
    if not SAFE_SCOPE.fullmatch(candidate):
        raise WorkspaceError(f"invalid {label}: {value!r}")
    return candidate


def scope_covers(governing_scope: str, requested_scope: str) -> bool:
    """True when a claim at governing_scope applies to requested_scope.

    Inheritance is deliberately one-directional: a rule at an ancestor scope
    applies to its descendants. A claim at a descendant scope never governs the
    broader area it sits inside.
    """
    if governing_scope == ROOT_SCOPE:
        return True
    if requested_scope == ROOT_SCOPE:
        return False
    if governing_scope == requested_scope:
        return True
    return requested_scope.startswith(f"{governing_scope}/")


def scope_depth(scope: str) -> int:
    return 0 if scope == ROOT_SCOPE else len(scope.split("/"))


def validate_governance(value: Any, label: str) -> dict[str, Any]:
    """Validate the optional review-time governance block on a confirmed node."""
    if not isinstance(value, dict):
        raise WorkspaceError(f"{label}: governance must be a mapping")
    unknown = sorted(set(value) - set(GOVERNANCE_FIELDS))
    if unknown:
        raise WorkspaceError(f"{label}: unknown governance fields: {', '.join(unknown)}")
    missing = [key for key in ("topic", "scope", "authority") if not value.get(key)]
    if missing:
        raise WorkspaceError(f"{label}: governance requires {', '.join(missing)}")
    record = {
        "topic": _slug(str(value["topic"]), "governance topic"),
        "scope": normalize_scope(value["scope"], "governance scope"),
        "authority": _slug(str(value["authority"]), "governance authority"),
        "valid_from": None,
        "valid_until": None,
    }
    for key in ("valid_from", "valid_until"):
        raw = value.get(key)
        if raw is None:
            continue
        record[key] = parse_instant(raw, f"{label}: governance {key}")
    if record["valid_from"] is None:
        raise WorkspaceError(f"{label}: governance requires valid_from")
    if record["valid_until"] is not None and record["valid_until"] <= record["valid_from"]:
        raise WorkspaceError(f"{label}: governance valid_until must follow valid_from")
    return {
        **{key: record[key] for key in ("topic", "scope", "authority")},
        "valid_from": record["valid_from"].isoformat(),
        "valid_until": None if record["valid_until"] is None else record["valid_until"].isoformat(),
    }


def write_authority_policy(
    root: Path, authorities: list[dict[str, Any]], clock: Clock = utc_now
) -> dict[str, Any]:
    """Persist the canonical, human-governed authority policy for one workspace."""
    record = {
        "format_version": FORMAT_VERSION,
        "updated_at": _timestamp(clock),
        "authorities": [dict(item) for item in authorities],
    }
    validate_authority_policy(record, AUTHORITY_POLICY)
    _atomic_text(_authority_policy_path(root), _yaml_text(record))
    return record


def validate_authority_policy(value: Any, label: str) -> dict[str, dict[str, Any]]:
    if not isinstance(value, dict) or not isinstance(value.get("authorities"), list):
        raise WorkspaceError(f"malformed authority policy {label}: authorities list is required")
    policy: dict[str, dict[str, Any]] = {}
    for item in value["authorities"]:
        if not isinstance(item, dict) or not {"id", "rank", "governs"}.issubset(item):
            raise WorkspaceError(
                f"malformed authority policy {label}: each authority needs id, rank, and governs"
            )
        unknown = sorted(set(item) - {"id", "rank", "governs", "description"})
        if unknown:
            raise WorkspaceError(
                f"malformed authority policy {label}: unknown fields: {', '.join(unknown)}"
            )
        authority_id = _slug(str(item["id"]), "authority ID")
        if authority_id in policy:
            raise WorkspaceError(f"malformed authority policy {label}: duplicate {authority_id}")
        if not isinstance(item["rank"], int) or isinstance(item["rank"], bool):
            raise WorkspaceError(
                f"malformed authority policy {label}: {authority_id} rank must be an integer"
            )
        if not isinstance(item["governs"], list) or not item["governs"]:
            raise WorkspaceError(
                f"malformed authority policy {label}: {authority_id} must govern at least one scope"
            )
        policy[authority_id] = {
            "id": authority_id,
            "rank": item["rank"],
            "governs": [normalize_scope(scope, "governs scope") for scope in item["governs"]],
            "description": item.get("description"),
        }
    return policy


def load_authority_policy(root: Path) -> dict[str, dict[str, Any]]:
    """Return the workspace authority policy; an absent policy authorizes nobody."""
    path = _authority_policy_path(root)
    if not path.is_file():
        return {}
    return validate_authority_policy(_load_yaml(path), str(path.name))


def authority_may_govern(authority: dict[str, Any], scope: str) -> bool:
    return any(scope_covers(governed, scope) for governed in authority["governs"])


def list_governed_claims(root: Path) -> list[dict[str, Any]]:
    """Read governing claims from canonical Markdown, which is the source of truth."""
    claims: list[dict[str, Any]] = []
    for path in _knowledge_files(root):
        metadata, _ = _parse_markdown(path)
        governance = metadata.get("governance")
        if governance is None:
            continue
        claims.append(
            {
                "id": metadata["id"],
                "type": metadata["type"],
                "statement": metadata["statement"],
                "confirmed_at": metadata.get("confirmed_at"),
                "confirmed_by": metadata.get("confirmed_by"),
                "source_ids": list(metadata.get("source_ids", [])),
                "relationships": [dict(item) for item in metadata.get("relationships", [])],
                "governance": validate_governance(governance, str(path.name)),
            }
        )
    claims.sort(key=lambda item: item["id"])
    return claims


def _source_by_id(root: Path, source_id: str) -> tuple[Path, dict[str, Any], str]:
    source_id = _slug(source_id, "source ID")
    path = root / "sources/discussions" / f"{source_id}.md"
    if not path.is_file():
        raise WorkspaceError(f"unknown source: {source_id}")
    metadata, _ = _parse_markdown(path)
    return path, metadata, path.read_text(encoding="utf-8")


def ingest(
    root: Path,
    input_path: Path,
    source_system: str = "manual",
    capture_mode: str = "file-import",
    title: str | None = None,
    clock: Clock = utc_now,
    original_name: str | None = None,
    metadata: CaptureMetadata | None = None,
    capture_id: str | None = None,
) -> dict[str, Any]:
    return ingest_bytes(
        root,
        input_path.read_bytes(),
        original_name or input_path.name,
        source_system,
        capture_mode,
        title,
        clock,
        metadata,
        capture_id,
    )


def ingest_bytes(
    root: Path,
    data: bytes,
    original_name: str,
    source_system: str = "manual",
    capture_mode: str = "file-import",
    title: str | None = None,
    clock: Clock = utc_now,
    metadata: CaptureMetadata | None = None,
    capture_id: str | None = None,
) -> dict[str, Any]:
    capture_metadata = metadata or CaptureMetadata(
        source_system=source_system,
        capture_mode=capture_mode,
        title=title,
    )
    request = CaptureRequest(data, original_name, capture_metadata, capture_id)
    try:
        request.validate()
    except CaptureEnvelopeError as exc:
        raise WorkspaceError(str(exc)) from exc
    workspace = _load_yaml(root / MANIFEST)
    capture_metadata = capture_metadata.normalized(str(workspace["workspace_id"]))
    title = capture_metadata.title or original_name
    capture_metadata = replace(capture_metadata, title=title)
    source_system = capture_metadata.source_system
    capture_mode = capture_metadata.capture_mode
    suffix = Path(original_name).suffix.lower()
    content_type = content_type_for_name(original_name)
    content_hash = _sha(data)
    supplied_id: str | None = request.capture_id
    body: str
    if suffix == ".md":
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise WorkspaceError("Markdown source must be UTF-8") from exc
        match = FRONTMATTER.match(text)
        if match:
            try:
                envelope = yaml.safe_load(match.group(1))
            except yaml.YAMLError:
                envelope = None
            candidate = envelope.get("id") if isinstance(envelope, dict) else None
            if (
                isinstance(candidate, str)
                and DISCUSSION_ID.fullmatch(candidate)
                and DOCUMENT.search(text)
            ):
                canonical_document_locators(text, candidate)
                supplied_id = supplied_id or candidate
                body = text[match.end() :].strip()
            else:
                body = f"# Document 1\n\n{text.rstrip()}"
        else:
            body = f"# Document 1\n\n{text.rstrip()}"
    else:
        try:
            body = f"# Document 1\n\n{data.decode('utf-8').rstrip()}"
        except UnicodeDecodeError as exc:
            raise WorkspaceError("Text source must be UTF-8") from exc
    capture_id = supplied_id or capture_identity(
        content_hash,
        original_name,
        content_type,
        capture_metadata,
    )
    incoming = request_provenance(original_name, content_type, capture_metadata)
    blob_locator: str | None = None
    for discussion_path in _discussion_files(root):
        existing, _ = _parse_markdown(discussion_path)
        try:
            existing_envelope = CaptureEnvelope.from_dict(existing)
        except CaptureEnvelopeError as exc:
            raise WorkspaceError(f"malformed canonical file {discussion_path}: {exc}") from exc
        established = provenance(existing_envelope, existing.get("title"))
        if "capture_schema_version" not in existing and established["workspace_id"] is None:
            established["workspace_id"] = incoming["workspace_id"]
        differences = {
            key: (established.get(key), incoming.get(key))
            for key in incoming
            if established.get(key) != incoming.get(key)
        }
        same_content = existing_envelope.content_sha256 == content_hash
        if same_content and blob_locator is None:
            blob_locator = existing_envelope.raw_locator
        if existing_envelope.id == capture_id:
            if same_content and not differences:
                return existing
            fields = "content_sha256" if not same_content else ", ".join(sorted(differences))
            raise WorkspaceError(
                f"capture identity conflict for {capture_id}: {fields}; "
                "the existing capture and content blob were not changed"
            )
        if same_content and not differences:
            return existing
    source_id = _slug(capture_id, "source ID")
    destination = root / "sources/discussions" / f"{source_id}.md"
    if destination.exists():
        raise WorkspaceError(f"capture identity collision: {source_id}")
    raw_locator = blob_locator or f"sources/raw/sha256-{content_hash}"
    raw_path = root / raw_locator
    if raw_path.exists():
        if _sha(raw_path.read_bytes()) != content_hash:
            raise WorkspaceError(f"content blob hash mismatch: {raw_locator}")
    else:
        _atomic_write(raw_path, data)
    captured_at = _timestamp(clock)
    envelope = CaptureEnvelope(
        capture_schema_version=CAPTURE_ENVELOPE_VERSION,
        id=source_id,
        source_system=source_system,
        capture_mode=capture_mode,
        captured_at=captured_at,
        original_filename=original_name,
        content_type=content_type,
        content_sha256=content_hash,
        raw_locator=raw_locator,
        workspace_id=capture_metadata.workspace_id,
        project_id=capture_metadata.project_id,
        source_provider=capture_metadata.source_provider,
        source_product=capture_metadata.source_product,
        source_surface=capture_metadata.source_surface,
        occurred_at=capture_metadata.occurred_at,
        occurred_from=capture_metadata.occurred_from,
        occurred_to=capture_metadata.occurred_to,
        external_conversation_id=capture_metadata.external_conversation_id,
        source_locator=capture_metadata.source_locator,
        capture_scope=capture_metadata.capture_scope,
        completeness_status=capture_metadata.completeness_status,
        collection_method=capture_metadata.collection_method,
        completeness_basis=capture_metadata.completeness_basis,
        message_count=capture_metadata.message_count,
        message_role_counts=capture_metadata.message_role_counts,
    )
    record = {
        "format_version": FORMAT_VERSION,
        "type": "discussion",
        **envelope.to_dict(),
        "imported_at": captured_at,
        "title": title,
        "locator": f"intransient://{source_id}",
    }
    _atomic_text(destination, _markdown(record, body))
    try:
        rebuild_index(root)
    except Exception as exc:
        raise WorkspaceError(
            f"source was saved, but index refresh failed; run 'intransient index rebuild': {exc}"
        ) from exc
    return record


class WorkspaceCaptureService:
    """Provider-neutral capture sink shared by CLI and future connector adapters."""

    def __init__(self, root: Path, clock: Clock = utc_now) -> None:
        self.root = root
        self.clock = clock

    def submit(self, request: CaptureRequest) -> dict[str, object]:
        return ingest_bytes(
            self.root,
            request.content,
            request.original_name,
            clock=self.clock,
            metadata=request.metadata,
            capture_id=request.capture_id,
        )


def propose(
    root: Path,
    source_id: str,
    model: str,
    prompt_version: str,
    provider: Provider | None = None,
    clock: Clock = utc_now,
) -> dict[str, Any]:
    selected_version = validate_prompt_version(prompt_version)
    _, source, transcript = _source_by_id(root, source_id)
    if provider is None and not os.environ.get("OPENAI_API_KEY"):
        raise WorkspaceError("OPENAI_API_KEY is required for propose")
    schema = load_output_schema()
    provider_input = build_provider_input(transcript, schema, selected_version)
    selected = provider or OpenAIProvider()
    result = selected.distill(model=model, provider_input=provider_input, schema=schema)
    validated = parse_and_validate(result.structured_text, transcript, source_id)
    for node in validated["nodes"]:
        _slug(node["provisional_id"], "provisional ID")
    created_at = _timestamp(clock)
    run_id = f"run-{clock().astimezone(UTC).strftime('%Y%m%dT%H%M%S%fZ')}-{uuid.uuid4().hex[:8]}"
    _slug(run_id, "run ID")
    record = {
        "format_version": FORMAT_VERSION,
        "run_id": run_id,
        "source_id": source_id,
        "source_sha256": source["content_sha256"],
        "provider": selected.name,
        "model": model,
        "prompt_version": selected_version,
        "schema_version": SCHEMA_VERSION,
        "created_at": created_at,
        "response_id": result.response_id,
        "nodes": validated["nodes"],
    }
    path = root / "proposals" / f"{run_id}.yaml"
    if path.exists():
        raise WorkspaceError(f"proposal run already exists: {run_id}")
    _atomic_text(path, _yaml_text(record))
    if result.raw_response:
        _atomic_text(root / ".cache/provider-responses" / f"{run_id}.json", result.raw_response)
    return record


def list_proposals(root: Path) -> list[dict[str, Any]]:
    return [_load_yaml(path) for path in sorted((root / "proposals").glob("*.yaml"))]


def proposal_node(root: Path, run_id: str, provisional_id: str) -> tuple[dict, dict]:
    run_id = _slug(run_id, "run ID")
    provisional_id = _slug(provisional_id, "provisional ID")
    path = root / "proposals" / f"{run_id}.yaml"
    if not path.is_file():
        raise WorkspaceError(f"unknown proposal run: {run_id}")
    run = _load_yaml(path)
    for node in run.get("nodes", []):
        if node.get("provisional_id") == provisional_id:
            return run, node
    raise WorkspaceError(f"unknown proposal: {run_id}/{provisional_id}")


def _review_path(root: Path, run_id: str, provisional_id: str) -> Path:
    filename = f"{_slug(run_id, 'run ID')}--{_slug(provisional_id, 'provisional ID')}.yaml"
    return root / "reviews" / filename


def _knowledge_by_id(root: Path, node_id: str) -> Path | None:
    _slug(node_id, "node ID")
    matches = list((root / "knowledge").glob(f"*/{node_id}.md"))
    if len(matches) > 1:
        raise WorkspaceError(f"duplicate confirmed node ID: {node_id}")
    return matches[0] if matches else None


def _lens_by_id(root: Path, lens_id: str) -> Path | None:
    lens_id = _slug(lens_id, "lens ID")
    path = root / "lenses" / f"{lens_id}.yaml"
    return path if path.is_file() else None


def _validate_lens_record(path: Path, value: dict[str, Any]) -> dict[str, Any]:
    required = {
        "format_version",
        "id",
        "type",
        "title",
        "description",
        "created_at",
        "created_by",
        "pinned_knowledge_ids",
        "source_ids",
    }
    if set(value) != required:
        raise WorkspaceError(
            f"malformed canonical file {path}: lens fields must be exactly {sorted(required)}"
        )
    if value["format_version"] != FORMAT_VERSION or value["type"] != "knowledge-lens":
        raise WorkspaceError(f"malformed canonical file {path}: unsupported lens format")
    lens_id = _slug(str(value["id"]), "lens ID")
    if path.stem != lens_id:
        raise WorkspaceError(f"malformed canonical file {path}: lens ID does not match filename")
    for field in ("title", "description"):
        if not isinstance(value[field], str) or not value[field].strip():
            raise WorkspaceError(f"malformed canonical file {path}: {field} is required")
    if value["created_by"] != "human":
        raise WorkspaceError(f"malformed canonical file {path}: created_by must be human")
    try:
        datetime.fromisoformat(str(value["created_at"]).replace("Z", "+00:00"))
    except ValueError as exc:
        raise WorkspaceError(
            f"malformed canonical file {path}: created_at must be an ISO 8601 timestamp"
        ) from exc
    for field, label in (
        ("pinned_knowledge_ids", "knowledge ID"),
        ("source_ids", "source ID"),
    ):
        items = value[field]
        if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
            raise WorkspaceError(f"malformed canonical file {path}: {field} must be a list")
        if len(items) != len(set(items)):
            raise WorkspaceError(f"malformed canonical file {path}: {field} contains duplicates")
        for item in items:
            _slug(item, label)
    return value


def create_lens(
    root: Path,
    lens_id: str,
    title: str,
    description: str,
    pinned_knowledge_ids: list[str],
    source_ids: list[str] | None = None,
    clock: Clock = utc_now,
) -> dict[str, Any]:
    """Create one explicit, human-governed lens without overwriting an existing lens."""
    lens_id = _slug(lens_id, "lens ID")
    if not title.strip() or not description.strip():
        raise WorkspaceError("lens title and description are required")
    if not pinned_knowledge_ids:
        raise WorkspaceError("a lens must pin at least one confirmed knowledge ID")
    sources = source_ids or []
    for node_id in pinned_knowledge_ids:
        if _knowledge_by_id(root, node_id) is None:
            raise WorkspaceError(f"lens can pin confirmed knowledge only: {node_id}")
    for source_id in sources:
        _source_by_id(root, source_id)
    path = root / "lenses" / f"{lens_id}.yaml"
    if path.exists():
        raise WorkspaceError(f"lens already exists: {lens_id}")
    record = {
        "format_version": FORMAT_VERSION,
        "id": lens_id,
        "type": "knowledge-lens",
        "title": title.strip(),
        "description": description.strip(),
        "created_at": _timestamp(clock),
        "created_by": "human",
        "pinned_knowledge_ids": list(pinned_knowledge_ids),
        "source_ids": list(sources),
    }
    _validate_lens_record(path, record)
    _atomic_text(path, _yaml_text(record))
    try:
        rebuild_index(root)
    except Exception as exc:
        raise WorkspaceError(
            f"lens was saved, but index refresh failed; run 'intransient index rebuild': {exc}"
        ) from exc
    return record


def list_lens_records(root: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in _lens_files(root):
        records.append(_validate_lens_record(path, _load_yaml(path)))
    return records


def show_lens(root: Path, lens_id: str) -> dict[str, Any]:
    path = _lens_by_id(root, lens_id)
    if path is None:
        raise WorkspaceError(f"unknown lens: {lens_id}")
    return _validate_lens_record(path, _load_yaml(path))


def review_reject(
    root: Path, run_id: str, provisional_id: str, reason: str, clock: Clock = utc_now
) -> dict[str, Any]:
    if not reason.strip():
        raise WorkspaceError("rejection reason is required")
    run, _ = proposal_node(root, run_id, provisional_id)
    path = _review_path(root, run_id, provisional_id)
    if path.exists():
        raise WorkspaceError("proposal has already been reviewed")
    record = {
        "format_version": FORMAT_VERSION,
        "run_id": run_id,
        "provisional_id": provisional_id,
        "outcome": "rejected",
        "reviewed_at": _timestamp(clock),
        "reviewed_by": "human",
        "source_id": run["source_id"],
        "reason": reason,
        "overrides": {},
    }
    _atomic_text(path, _yaml_text(record))
    return record


def review_accept(
    root: Path,
    run_id: str,
    provisional_id: str,
    *,
    node_id: str | None = None,
    node_type: str | None = None,
    statement: str | None = None,
    supersedes: list[str] | None = None,
    drop_supersedes: bool = False,
    supports: list[str] | None = None,
    artifact_locator: str | None = None,
    artifact_description: str | None = None,
    governance: dict[str, Any] | None = None,
    clock: Clock = utc_now,
) -> dict[str, Any]:
    run, proposed = proposal_node(root, run_id, provisional_id)
    review_path = _review_path(root, run_id, provisional_id)
    if review_path.exists():
        raise WorkspaceError("proposal has already been reviewed")
    final_id = _slug(node_id or provisional_id, "node ID")
    final_type = node_type or proposed["type"]
    final_statement = statement if statement is not None else proposed["statement"]
    if not final_statement.strip():
        raise WorkspaceError("confirmed statement is required")
    if final_type not in ALLOWED_TYPES:
        raise WorkspaceError(f"invalid node type: {final_type}")
    if _knowledge_by_id(root, final_id):
        raise WorkspaceError(f"confirmed node already exists: {final_id}")
    relationships = [dict(item) for item in proposed["relationships"]]
    if drop_supersedes and supersedes is not None:
        raise WorkspaceError("--supersedes and --drop-supersedes cannot be used together")
    if drop_supersedes:
        relationships = [item for item in relationships if item["type"] != "supersedes"]
    if supersedes is not None:
        relationships = [item for item in relationships if item["type"] != "supersedes"]
        relationships.extend({"type": "supersedes", "target": item} for item in supersedes)
    if supports is not None:
        relationships = [item for item in relationships if item["type"] != "supports"]
        relationships.extend({"type": "supports", "target": item} for item in supports)
    derived = [item["target"] for item in relationships if item["type"] == "derived_from"]
    if derived != [run["source_id"]]:
        raise WorkspaceError("accepted node must derive from its source discussion exactly once")
    _, source_metadata, _ = _source_by_id(root, run["source_id"])
    if source_metadata.get("content_sha256") != run["source_sha256"]:
        raise WorkspaceError("source hash no longer matches the immutable proposal provenance")
    for relationship in relationships:
        if relationship["type"] == "supersedes" and not _knowledge_by_id(
            root, relationship["target"]
        ):
            raise WorkspaceError(
                f"unresolved supersedes target: {relationship['target']}; "
                "confirm the target first or use --drop-supersedes"
            )
        if relationship["type"] == "supports" and not _knowledge_by_id(
            root, relationship["target"]
        ):
            raise WorkspaceError(
                f"unresolved supports target: {relationship['target']}; confirm the target first"
            )
    governance_record = (
        None if governance is None else validate_governance(governance, f"node {final_id}")
    )
    artifact = proposed.get("artifact_details")
    if artifact_locator is not None or artifact_description is not None:
        artifact = {
            "durable_locator": artifact_locator,
            "description": artifact_description,
        }
    if final_type == "artifact":
        if (
            not isinstance(artifact, dict)
            or not artifact.get("durable_locator")
            or not artifact.get("description")
        ):
            raise WorkspaceError("artifact nodes require both locator and description")
    else:
        artifact = None
        if artifact_locator is not None or artifact_description is not None:
            raise WorkspaceError("non-artifact nodes cannot retain artifact details")
    overrides = {
        key: value
        for key, value in {
            "node_id": node_id,
            "type": node_type,
            "statement": statement,
            "supersedes": supersedes,
            "drop_supersedes": True if drop_supersedes else None,
            "supports": supports,
            "governance": governance_record,
            "artifact_locator": artifact_locator,
            "artifact_description": artifact_description,
        }.items()
        if value is not None
    }
    confirmed_at = _timestamp(clock)
    metadata = {
        "format_version": FORMAT_VERSION,
        "id": final_id,
        "type": final_type,
        "state": "confirmed",
        "statement": final_statement,
        "derivation": proposed["derivation"],
        "confirmed_at": confirmed_at,
        "confirmed_by": "human",
        "source_ids": [run["source_id"]],
        "source_sha256": run["source_sha256"],
        "proposal": {
            "run_id": run_id,
            "provisional_id": provisional_id,
            "provider": run["provider"],
            "model": run["model"],
            "prompt_version": run["prompt_version"],
            "schema_version": run["schema_version"],
        },
        "relationships": relationships,
        "evidence": [{"source_id": run["source_id"], **item} for item in proposed["evidence"]],
        "artifact": artifact,
        "governance": governance_record,
    }
    knowledge_path = root / "knowledge" / final_type / f"{final_id}.md"
    _atomic_text(
        knowledge_path,
        _markdown(
            metadata,
            f"# {metadata['statement']}\n\nConfirmed project {final_type}.",
        ),
    )
    outcome = "accepted-with-edits" if overrides else "accepted"
    review = {
        "format_version": FORMAT_VERSION,
        "run_id": run_id,
        "provisional_id": provisional_id,
        "outcome": outcome,
        "reviewed_at": confirmed_at,
        "reviewed_by": "human",
        "source_id": run["source_id"],
        "confirmed_node_id": final_id,
        "overrides": overrides,
    }
    _atomic_text(review_path, _yaml_text(review))
    try:
        rebuild_index(root)
    except Exception as exc:
        raise WorkspaceError(
            f"review and knowledge were saved, but index refresh failed; "
            f"run 'intransient index rebuild': {exc}"
        ) from exc
    return metadata


def list_reviews(root: Path) -> list[dict[str, Any]]:
    return [_load_yaml(path) for path in sorted((root / "reviews").glob("*.yaml"))]


def show_review(root: Path, run_id: str, provisional_id: str) -> dict[str, Any]:
    path = _review_path(root, run_id, provisional_id)
    if not path.is_file():
        raise WorkspaceError(f"unknown review: {run_id}/{provisional_id}")
    return _load_yaml(path)


def rebuild_index(root: Path) -> Path:
    cache = root / ".cache"
    cache.mkdir(parents=True, exist_ok=True)
    final = cache / "index.sqlite"
    descriptor, temporary = tempfile.mkstemp(prefix="index.", suffix=".sqlite", dir=cache)
    os.close(descriptor)
    temporary_path = Path(temporary)
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(temporary_path)
        connection.executescript(
            """
            PRAGMA user_version = 4;
            CREATE TABLE content_blobs(
              content_hash TEXT PRIMARY KEY,
              raw_locator TEXT NOT NULL
            );
            CREATE TABLE sources(
              id TEXT PRIMARY KEY,
              title TEXT,
              path TEXT,
              content_hash TEXT,
              canonical_hash TEXT,
              source_system TEXT,
              capture_mode TEXT,
              captured_at TEXT,
              occurred_at TEXT,
              occurred_from TEXT,
              occurred_to TEXT,
              source_provider TEXT,
              source_product TEXT,
              source_surface TEXT,
              external_conversation_id TEXT,
              workspace_id TEXT,
              project_id TEXT,
              source_locator TEXT,
              original_filename TEXT,
              content_type TEXT,
              capture_scope TEXT,
              completeness_status TEXT,
              collection_method TEXT,
              completeness_basis TEXT,
              message_count INTEGER,
              message_role_counts TEXT
            );
            CREATE TABLE source_search(
              source_id TEXT PRIMARY KEY,
              content TEXT NOT NULL
            );
            CREATE TABLE nodes(
              id TEXT PRIMARY KEY, type TEXT, statement TEXT, path TEXT, content_hash TEXT
            );
            CREATE TABLE relationships(source TEXT, type TEXT, target TEXT,
              PRIMARY KEY(source, type, target));
            CREATE TABLE artifacts(node_id TEXT PRIMARY KEY, locator TEXT, description TEXT);
            CREATE TABLE lenses(
              id TEXT PRIMARY KEY,
              title TEXT NOT NULL,
              description TEXT NOT NULL,
              path TEXT NOT NULL,
              content_hash TEXT NOT NULL
            );
            CREATE TABLE lens_knowledge(
              lens_id TEXT NOT NULL,
              node_id TEXT NOT NULL,
              ordinal INTEGER NOT NULL,
              PRIMARY KEY(lens_id, node_id)
            );
            CREATE TABLE lens_sources(
              lens_id TEXT NOT NULL,
              source_id TEXT NOT NULL,
              ordinal INTEGER NOT NULL,
              PRIMARY KEY(lens_id, source_id)
            );
            """
        )
        for path in _discussion_files(root):
            metadata, body = _parse_markdown(path)
            try:
                envelope = CaptureEnvelope.from_dict(metadata)
            except CaptureEnvelopeError as exc:
                raise WorkspaceError(f"malformed canonical file {path}: {exc}") from exc
            raw_path = root / envelope.raw_locator
            if not raw_path.is_file():
                raise WorkspaceError(
                    f"malformed canonical file {path}: missing content blob {envelope.raw_locator}"
                )
            if _sha(raw_path.read_bytes()) != envelope.content_sha256:
                raise WorkspaceError(f"malformed canonical file {path}: content blob hash mismatch")
            connection.execute(
                "INSERT OR IGNORE INTO content_blobs VALUES (?, ?)",
                (envelope.content_sha256, envelope.raw_locator),
            )
            connection.execute(
                "INSERT INTO sources VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    envelope.id,
                    metadata.get("title", ""),
                    str(path.relative_to(root)),
                    envelope.content_sha256,
                    _sha(path.read_bytes()),
                    envelope.source_system,
                    envelope.capture_mode,
                    envelope.captured_at,
                    envelope.occurred_at,
                    envelope.occurred_from,
                    envelope.occurred_to,
                    envelope.source_provider,
                    envelope.source_product,
                    envelope.source_surface,
                    envelope.external_conversation_id,
                    envelope.workspace_id,
                    envelope.project_id,
                    envelope.source_locator,
                    envelope.original_filename,
                    envelope.content_type,
                    envelope.capture_scope,
                    envelope.completeness_status,
                    envelope.collection_method,
                    envelope.completeness_basis,
                    envelope.message_count,
                    json.dumps(
                        envelope.message_role_counts,
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                    if envelope.message_role_counts is not None
                    else None,
                ),
            )
            connection.execute(
                "INSERT INTO source_search VALUES (?, ?)",
                (envelope.id, body),
            )
        for path in _knowledge_files(root):
            metadata, _ = _parse_markdown(path)
            required = {"id", "type", "state", "statement", "relationships", "evidence"}
            if not required.issubset(metadata) or metadata["state"] != "confirmed":
                raise WorkspaceError(f"malformed canonical file {path}: incomplete confirmed node")
            node_id = _slug(str(metadata["id"]), "node ID")
            if metadata["type"] not in ALLOWED_TYPES:
                raise WorkspaceError(f"malformed canonical file {path}: invalid node type")
            artifact = metadata.get("artifact")
            if metadata["type"] == "artifact":
                if not isinstance(artifact, dict) or not {
                    "durable_locator",
                    "description",
                }.issubset(artifact):
                    raise WorkspaceError(
                        f"malformed canonical file {path}: artifact details are required"
                    )
            elif artifact is not None:
                raise WorkspaceError(
                    f"malformed canonical file {path}: non-artifact has artifact details"
                )
            if metadata.get("governance") is not None:
                try:
                    validate_governance(metadata["governance"], str(path))
                except WorkspaceError as exc:
                    raise WorkspaceError(f"malformed canonical file {exc}") from exc
            connection.execute(
                "INSERT INTO nodes VALUES (?, ?, ?, ?, ?)",
                (
                    node_id,
                    metadata["type"],
                    metadata["statement"],
                    str(path.relative_to(root)),
                    _sha(path.read_bytes()),
                ),
            )
            relationships = metadata["relationships"]
            if not isinstance(relationships, list):
                raise WorkspaceError(
                    f"malformed canonical file {path}: relationships must be a list"
                )
            for relationship in relationships:
                connection.execute(
                    "INSERT INTO relationships VALUES (?, ?, ?)",
                    (node_id, relationship["type"], relationship["target"]),
                )
            if artifact:
                connection.execute(
                    "INSERT INTO artifacts VALUES (?, ?, ?)",
                    (node_id, artifact["durable_locator"], artifact["description"]),
                )
        known_sources = {row[0] for row in connection.execute("SELECT id FROM sources ORDER BY id")}
        known_nodes = {row[0] for row in connection.execute("SELECT id FROM nodes ORDER BY id")}
        for source, relationship_type, target in connection.execute(
            "SELECT source, type, target FROM relationships ORDER BY source, type, target"
        ):
            if relationship_type == "derived_from" and target not in known_sources:
                raise WorkspaceError(
                    f"malformed canonical relationship: {source} derives from "
                    f"missing source {target}"
                )
            if relationship_type == "supersedes" and target not in known_nodes:
                raise WorkspaceError(
                    f"malformed canonical relationship: {source} supersedes missing node {target}"
                )
            if relationship_type == "supports" and target not in known_nodes:
                raise WorkspaceError(
                    f"malformed canonical relationship: {source} supports missing node {target}"
                )
            if relationship_type not in set(KNOWLEDGE_RELATIONSHIPS):
                raise WorkspaceError(
                    f"malformed canonical relationship: unknown type {relationship_type}"
                )
        for path in _lens_files(root):
            lens = _validate_lens_record(path, _load_yaml(path))
            connection.execute(
                "INSERT INTO lenses VALUES (?, ?, ?, ?, ?)",
                (
                    lens["id"],
                    lens["title"],
                    lens["description"],
                    str(path.relative_to(root)),
                    _sha(path.read_bytes()),
                ),
            )
            for ordinal, node_id in enumerate(lens["pinned_knowledge_ids"]):
                if node_id not in known_nodes:
                    raise WorkspaceError(
                        f"malformed canonical lens: {lens['id']} pins missing confirmed "
                        f"knowledge {node_id}"
                    )
                connection.execute(
                    "INSERT INTO lens_knowledge VALUES (?, ?, ?)",
                    (lens["id"], node_id, ordinal),
                )
            for ordinal, source_id in enumerate(lens["source_ids"]):
                if source_id not in known_sources:
                    raise WorkspaceError(
                        f"malformed canonical lens: {lens['id']} references missing source "
                        f"{source_id}"
                    )
                connection.execute(
                    "INSERT INTO lens_sources VALUES (?, ?, ?)",
                    (lens["id"], source_id, ordinal),
                )
        connection.commit()
        connection.close()
        connection = None
        os.replace(temporary_path, final)
    except BaseException:
        if connection is not None:
            connection.close()
        temporary_path.unlink(missing_ok=True)
        raise
    return final


def _connect(root: Path) -> sqlite3.Connection:
    index = root / ".cache/index.sqlite"
    required_source_columns = {
        "id",
        "source_provider",
        "source_product",
        "source_surface",
        "capture_mode",
        "content_type",
        "occurred_at",
        "capture_scope",
        "completeness_status",
        "message_count",
    }
    if index.exists():
        try:
            with sqlite3.connect(index) as existing:
                columns = {
                    row[1] for row in existing.execute("PRAGMA table_info(sources)").fetchall()
                }
                tables = {
                    row[0]
                    for row in existing.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    ).fetchall()
                }
        except sqlite3.DatabaseError:
            columns = set()
            tables = set()
    else:
        columns = set()
        tables = set()
    required_tables = {
        "content_blobs",
        "source_search",
        "lenses",
        "lens_knowledge",
        "lens_sources",
    }
    if not required_source_columns.issubset(columns) or not required_tables.issubset(tables):
        rebuild_index(root)
    connection = sqlite3.connect(index)
    connection.row_factory = sqlite3.Row
    return connection


def list_sources(
    root: Path,
    source_provider: str | None = None,
    source_product: str | None = None,
    workspace_id: str | None = None,
    project_id: str | None = None,
) -> list[dict[str, Any]]:
    query = (
        "SELECT s.*, b.raw_locator FROM sources s "
        "JOIN content_blobs b ON b.content_hash = s.content_hash WHERE 1 = 1"
    )
    parameters: list[str] = []
    if source_provider:
        query += " AND s.source_provider = ?"
        parameters.append(source_provider)
    if source_product:
        query += " AND s.source_product = ?"
        parameters.append(source_product)
    if workspace_id:
        query += " AND s.workspace_id = ?"
        parameters.append(workspace_id)
    if project_id:
        query += " AND s.project_id = ?"
        parameters.append(project_id)
    query += " ORDER BY s.id"
    with _connect(root) as connection:
        rows = [dict(row) for row in connection.execute(query, parameters)]
    for row in rows:
        if row.get("message_role_counts"):
            row["message_role_counts"] = json.loads(row["message_role_counts"])
    return rows


def show_source(root: Path, source_id: str) -> dict[str, Any]:
    _, metadata, transcript = _source_by_id(root, source_id)
    return {**metadata, "transcript": transcript}


def search(root: Path, query: str, node_type: str | None = None) -> list[dict[str, Any]]:
    sql = """
        SELECT n.id, n.type, n.statement, n.path, a.locator, a.description
        FROM nodes n LEFT JOIN artifacts a ON a.node_id = n.id
        WHERE (lower(n.statement) LIKE ? OR lower(COALESCE(a.description, '')) LIKE ?)
    """
    params: list[Any] = [f"%{query.casefold()}%", f"%{query.casefold()}%"]
    if node_type:
        if node_type not in ALLOWED_TYPES:
            raise WorkspaceError(f"invalid node type: {node_type}")
        sql += " AND n.type = ?"
        params.append(node_type)
    sql += " ORDER BY n.id"
    with _connect(root) as connection:
        return [dict(row) for row in connection.execute(sql, params)]


def show_node(root: Path, node_id: str) -> dict[str, Any]:
    path = _knowledge_by_id(root, node_id)
    if path is None:
        raise WorkspaceError(f"unknown confirmed node: {node_id}")
    metadata, _ = _parse_markdown(path)
    return metadata


def related(root: Path, node_id: str) -> list[dict[str, Any]]:
    _slug(node_id, "node ID")
    with _connect(root) as connection:
        known = connection.execute(
            "SELECT id FROM nodes WHERE id = ? UNION SELECT id FROM sources WHERE id = ?",
            (node_id, node_id),
        ).fetchone()
        if known is None:
            raise WorkspaceError(f"unknown node or source: {node_id}")
        rows = connection.execute(
            """
            SELECT source, type, target, 'outgoing' AS direction FROM relationships
            WHERE source = ?
            UNION ALL
            SELECT source, type, target, 'incoming' AS direction FROM relationships
            WHERE target = ?
            ORDER BY direction, type, source, target
            """,
            (node_id, node_id),
        )
        return [dict(row) for row in rows]
