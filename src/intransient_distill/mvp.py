from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import tempfile
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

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
    source_system: str,
    capture_mode: str,
    title: str,
    clock: Clock = utc_now,
    original_name: str | None = None,
) -> dict[str, Any]:
    return ingest_bytes(
        root,
        input_path.read_bytes(),
        original_name or input_path.name,
        source_system,
        capture_mode,
        title,
        clock,
    )


def ingest_bytes(
    root: Path,
    data: bytes,
    original_name: str,
    source_system: str,
    capture_mode: str,
    title: str,
    clock: Clock = utc_now,
) -> dict[str, Any]:
    if not source_system.strip() or not capture_mode.strip() or not title.strip():
        raise WorkspaceError("source system, capture mode, and title are required")
    if not original_name or Path(original_name).name != original_name:
        raise WorkspaceError(f"invalid original filename: {original_name!r}")
    suffix = Path(original_name).suffix.lower()
    if suffix not in {".md", ".txt"}:
        raise WorkspaceError("ingest accepts only .md and .txt files")
    content_hash = _sha(data)
    existing_id: str | None = None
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
                existing_id = candidate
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
    for discussion_path in _discussion_files(root):
        metadata, _ = _parse_markdown(discussion_path)
        if metadata.get("content_sha256") == content_hash:
            return metadata
    source_id = _slug(existing_id or f"discussion-{content_hash[:16]}", "source ID")
    destination = root / "sources/discussions" / f"{source_id}.md"
    if destination.exists():
        metadata, _ = _parse_markdown(destination)
        if metadata.get("content_sha256") != content_hash:
            raise WorkspaceError(f"source ID collision: {source_id} already has different content")
        return metadata
    raw_name = f"{source_id}{suffix}"
    raw_path = root / "sources/raw" / raw_name
    if raw_path.exists() and raw_path.read_bytes() != data:
        raise WorkspaceError(f"raw source collision: {raw_name}")
    metadata = {
        "format_version": FORMAT_VERSION,
        "id": source_id,
        "type": "discussion",
        "content_sha256": content_hash,
        "original_filename": original_name,
        "source_system": source_system,
        "capture_mode": capture_mode,
        "imported_at": _timestamp(clock),
        "title": title,
        "locator": f"intransient://{source_id}",
        "raw_locator": f"sources/raw/{raw_name}",
    }
    _atomic_write(raw_path, data)
    _atomic_text(destination, _markdown(metadata, body))
    try:
        rebuild_index(root)
    except Exception as exc:
        raise WorkspaceError(
            f"source was saved, but index refresh failed; run 'intransient index rebuild': {exc}"
        ) from exc
    return metadata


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
    artifact_locator: str | None = None,
    artifact_description: str | None = None,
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
            CREATE TABLE sources(id TEXT PRIMARY KEY, title TEXT, path TEXT, content_hash TEXT);
            CREATE TABLE nodes(
              id TEXT PRIMARY KEY, type TEXT, statement TEXT, path TEXT, content_hash TEXT
            );
            CREATE TABLE relationships(source TEXT, type TEXT, target TEXT,
              PRIMARY KEY(source, type, target));
            CREATE TABLE artifacts(node_id TEXT PRIMARY KEY, locator TEXT, description TEXT);
            """
        )
        for path in _discussion_files(root):
            metadata, _ = _parse_markdown(path)
            source_id = metadata.get("id")
            if not isinstance(source_id, str) or not SAFE_ID.fullmatch(source_id):
                raise WorkspaceError(f"malformed canonical file {path}: invalid source ID")
            connection.execute(
                "INSERT INTO sources VALUES (?, ?, ?, ?)",
                (
                    source_id,
                    metadata.get("title", ""),
                    str(path.relative_to(root)),
                    _sha(path.read_bytes()),
                ),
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
            if relationship_type not in {"derived_from", "supersedes"}:
                raise WorkspaceError(
                    f"malformed canonical relationship: unknown type {relationship_type}"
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
    if not index.exists():
        rebuild_index(root)
    connection = sqlite3.connect(index)
    connection.row_factory = sqlite3.Row
    return connection


def list_sources(root: Path) -> list[dict[str, Any]]:
    with _connect(root) as connection:
        return [dict(row) for row in connection.execute("SELECT * FROM sources ORDER BY id")]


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
