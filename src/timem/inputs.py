"""Turn authorized items and segmented observations into ordinary journal changes."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import timedelta
from typing import Any, Iterable, Iterator, Mapping

from .model import Change, Event, Segment, Time, instant, label

Row = Mapping[str, Any]

# The external type is the stream name. Keep application and device identity separate.
TYPES = {
    "conversation/transcript.ambient": "transcript",
    "conversation/agent.session": "ai",
    "document/note": "document",
    "document/doc": "document",
    "media/image": "image",
    "media/audio": "audio",
    "media/video": "video",
    "media/file": "file",
}
REFERENCES = {"document/doc", "media/file"}


def _array(v: Any, name: str) -> list[dict]:
    if not isinstance(v, list) or not all(isinstance(row, dict) for row in v):
        raise ValueError(f"expected {name} as an array of objects")
    return v


def _span(pair: Any) -> tuple[int, int]:
    if not (
        isinstance(pair, list)
        and len(pair) == 2
        and all(type(t) is int for t in pair)
        and 0 <= pair[0] <= pair[1]
    ):
        raise ValueError("time_ms must be an ordered pair of nonnegative milliseconds")
    return pair[0], pair[1]


def _speaker(row: Row, people: dict) -> dict:
    sender = row.get("sender") or {}
    person = people.get(sender.get("id"), {})
    role = row.get("role") or person.get("role")
    speaker = row.get("speaker") or sender.get("name") or person.get("name")
    info = {}
    if role:
        info["role"] = label(role)
    if speaker:
        info["speaker"] = label(speaker)
    pid = sender.get("person_id", person.get("person_id"))
    if pid:
        info["person_id"] = label(pid)
    return info


def _media(payload: Row, kind: str, people: dict) -> Iterator[dict]:
    if payload.get("media_type") != kind:
        raise ValueError("media_type must match subtype")
    if (payload.get("files") is not None) == (payload.get("ref") is not None):
        raise ValueError("provide exactly one of ref or files")
    files: list[dict] = (
        _array(payload["files"], "files")
        if payload.get("files") is not None
        else [dict(payload)]
    )
    if not files:
        raise ValueError("files cannot be empty")
    for index, obj in enumerate(files):
        ref = obj.get("ref")
        if not isinstance(ref, dict) or not (ref.get("blob_id") or ref.get("url")):
            raise ValueError("media requires a blob_id or URL reference")
        block: dict[str, Any] = {"type": kind, "ref": ref}
        if payload.get("files") is not None:
            block["file_index"] = index
        for key in ("name", "mime_type", "duration_ms", "width", "height"):
            if obj.get(key) is not None:
                block[key] = obj[key]
        timed = obj.get("transcript" if kind == "audio" else "script") or {}
        parts = _array(timed.get("segments") or [], "segments")
        if parts:
            for part in parts:
                clip = {**block, **_speaker(part, people), "description": part.get("text", "")}
                if part.get("time_ms") is not None:
                    clip["time_ms"] = part["time_ms"]
                yield clip
        else:
            yield {**block, "description": timed.get("text") or obj.get("description", "")}


def _records(row: Row, kind: str) -> Iterator[dict]:
    if "payload" not in row:
        if not row.get("segment_id") or not row.get("entries"):
            raise ValueError("provide a full item or a segment with entries")
        yield from _array(row["entries"], "entries")
        return
    payload = row["payload"]
    if not isinstance(payload, dict):
        raise ValueError("expected a payload object")
    item_id = label(row.get("item_id") or row.get("external_id", ""))
    people = {p["id"]: p for p in payload.get("participants") or []}
    if row["kind"] == "conversation":
        seen = set()
        for msg in _array(payload.get("messages"), "messages"):
            ident = label(msg.get("id", ""))
            if ident in seen:
                raise ValueError("duplicate message id")
            seen.add(ident)
            yield {
                **msg,
                **_speaker(msg, people),
                "source": {"item_id": item_id, "locator": {"message_id": ident}},
            }
        return
    if kind == "document":
        content = _array(payload.get("content"), "content")
        if not content:
            raise ValueError("document content is empty")
        content = [
            *content,
            *(
                dict(b, attachment=True)
                for b in _array(payload.get("attachments", []), "attachments")
            ),
        ]
    else:
        content = list(_media(payload, kind, people))
    yield {"source": {"item_id": item_id}, "at": row.get("occurred_at"), "content": content}


def _document_purpose(row: Row) -> str | None:
    """Use explicit routing information only. An ordinary designation takes priority."""
    markers = [
        obj["purpose"]
        for obj in (row.get("source"), row.get("metadata"))
        if isinstance(obj, dict) and "purpose" in obj
    ]
    if not markers:
        return None
    return "knowledge_base" if all(m == "knowledge_base" for m in markers) else "document"


def _change(
    row: Row,
    entry: Row,
    stream: str,
    index: int,
    revision: int | None,
    observed_at: Time | None,
    originals: dict[tuple, Row],
    blobs: Mapping[str, bytes] | None,
) -> Change:
    src = entry.get("source") or {}
    item = label(src.get("item_id", ""))
    loc = src.get("locator") or {}
    if not isinstance(loc, dict):
        raise ValueError("expected a structured source locator")
    # One message can move between segments. A locator-less document can span
    # several chunks, so disambiguate by its ordinal within the observation.
    identity = loc or {"seq": row.get("seq", 0), "entry": index}
    key = json.dumps([row.get("owner_app_id"), item, identity], sort_keys=True)
    source = hashlib.sha256(key.encode()).hexdigest()
    version = next(
        (s.get("item_version") for s in row.get("sources", []) if s.get("item_id") == item),
        None,
    )
    rev = (
        revision
        if revision is not None
        else row.get("revision", row.get("version", version or 1))
    )
    seen = (
        observed_at or row.get("observed_at") or row.get("updated_at") or row.get("created_at")
    )
    at = instant(entry.get("at", ""))
    end = instant(entry["end_at"]) if entry.get("end_at") else at
    if end < at:
        raise ValueError("entry end precedes start")
    blocks = _array(entry.get("content"), "content")
    # In a prepared entry the media offsets count from the original file,
    # while at already points at the beginning of this excerpt.
    offset = _span(loc["time_ms"])[0] if "time_ms" in loc else 0
    original = originals.get((row.get("owner_app_id"), item))
    if original and (original.get("kind"), original.get("subtype")) != (
        row["kind"],
        row["subtype"],
    ):
        raise ValueError("segment and original types disagree")
    if original and version is not None and original.get("version") != version:
        raise ValueError("segment and original versions disagree")
    if original and "time_ms" in loc and row["kind"] == "media":
        a, z = _span(loc["time_ms"])
        clock = instant(original["occurred_at"])
        at = clock + timedelta(milliseconds=a)
        end = clock + timedelta(milliseconds=z)
    album = (
        stream == "media/image"
        and len(blocks) > 1
        and all(b.get("type") == "image" for b in blocks)
    )
    normalized: list[dict] = []
    for b in blocks:
        if b.get("withheld"):
            raise PermissionError("withheld content cannot be imported")
        if b.get("type") not in ("text", "image", "audio", "video", "file", "json"):
            raise ValueError("unknown content block type")
        block = {
            k: b[k]
            for k in (
                "type",
                "text",
                "format",
                "description",
                "ref",
                "mime_type",
                "name",
                "file_index",
                "time_ms",
                "duration_ms",
                "attachment",
                "role",
                "speaker",
                "person_id",
                "page",
                "pages",
                "ocr",
            )
            if k in b
        }
        if album:
            block.setdefault("file_index", len(normalized))
        if b.get("type") == "json":
            block["data"] = b.get("data")
        if "time_ms" in block:
            a, z = _span(block["time_ms"])
            if a < offset:
                raise ValueError("media starts before its entry")
            block["start"], block["end"] = (a - offset) / 1000, (z - offset) / 1000
            end = max(end, at + timedelta(milliseconds=z - offset))
        elif "duration_ms" in block:
            _, duration = _span([0, block["duration_ms"]])
            end = max(end, at + timedelta(milliseconds=duration))
        blob = (block.get("ref") or {}).get("blob_id")
        if blob and blobs and blob in blobs:
            raw = blobs[blob]
            if not isinstance(raw, bytes):
                raise TypeError("expected bytes for a blob")
            block["sha256"] = hashlib.sha256(raw).hexdigest()
        normalized.append(block)
    data = {
        k: row[k]
        for k in (
            "thread_id",
            "observation_id",
            "segment_id",
            "owner_app_id",
            "kind",
            "subtype",
            "utc_offset",
        )
        if k in row
    }
    data.update(source={"item_id": item, "locator": loc}, blocks=normalized)
    # Parsers often emit text blocks without the file reference. Recover
    # only the authorized blob ID, never additional pages or file contents.
    if original and stream == "media/file" and version is not None:
        ref = original.get("payload", {}).get("ref") or {}
        if ref.get("blob_id"):
            data["source"]["blob_id"] = label(ref["blob_id"])
    if "version" in row or version is not None:
        data["source"]["item_version"] = row.get("version", version)
    origin = row.get("source")
    if stream == "document/doc":
        marker = _document_purpose(row)
        if "entries" in row:
            if len(row["entries"]) > 1 and isinstance(origin, dict):
                # Segment-wide attributes cannot confer membership across documents.
                origin = {
                    k: v
                    for k, v in origin.items()
                    if k not in ("purpose", "library", "aliases", "related")
                }
                marker = None
            if original is not None and version is not None:
                specific = _document_purpose(original)
                if specific is not None:
                    marker = specific if marker in (None, specific) else "document"
        if marker == "knowledge_base" and (not origin or isinstance(origin, dict)):
            origin = {**(origin or {}), "purpose": marker}
        elif isinstance(origin, dict) and origin.get("purpose") == "knowledge_base":
            origin = {k: v for k, v in origin.items() if k != "purpose"}
    if origin:
        data["origin"] = origin
    for key in ("role", "speaker", "person_id"):
        if entry.get(key):
            data[key] = label(entry[key])
    if "payload" in row:
        for key in ("title", "author"):
            if row["payload"].get(key):
                data[key] = label(row["payload"][key])
    return Change(stream, source, rev, at=at, end=end, observed_at=seen, data=data)


def normalize(
    rows: Iterable[Change | Row] | Row | Change,
    revision: int | None,
    observed_at: Time | None,
    blobs: Mapping[str, bytes] | None,
    user: str,
) -> Iterator[Change]:
    """Accept raw rows or the authorized items/segments array from a paged reader."""
    originals: dict[tuple, Row] = {}
    if isinstance(rows, Mapping):
        if rows.get("user_id", user) != user:
            raise PermissionError("different input user")
        # Traces can include the originals as well. Only use clocks, versions,
        # file coordinates and explicit document purpose. Never turn excluded material into extra searchable records.
        if "segments" in rows:
            for item in _array(rows.get("items", []), "items"):
                if item.get("user_id", user) != user:
                    raise PermissionError("different original user")
                if not item.get("withheld") and not item.get("superseded"):
                    originals[(item.get("owner_app_id"), item.get("item_id"))] = item
            rows = _array(rows["segments"], "segments")
        elif "items" in rows:
            rows = _array(rows["items"], "items")
        else:
            rows = [dict(rows)]
    if isinstance(rows, Change):
        rows = [rows]
    for row in rows:
        if isinstance(row, Change) or "kind" not in row:
            if revision is not None or observed_at is not None:
                raise ValueError("supply revision and observed_at directly on Change")
            yield row if isinstance(row, Change) else Change(**row)
            continue
        if row.get("user_id", user) != user:
            raise PermissionError("different input user")
        stream = f"{row['kind']}/{row.get('subtype', '')}"
        if stream not in TYPES:
            raise ValueError(f"unsupported input type {stream}")
        if row.get("withheld") or row.get("superseded"):
            raise PermissionError("withheld or superseded input")
        for index, entry in enumerate(_records(row, TYPES[stream])):
            if entry.get("withheld") or entry.get("user_id", user) != user:
                raise PermissionError("unauthorized entry")
            if entry.get("role") in ("system", "tool"):
                continue
            yield _change(row, entry, stream, index, revision, observed_at, originals, blobs)


def locate(event: Event, segment: Segment) -> dict[str, Any]:
    """Return a structured address, never the actual block, URI or attachment bytes."""
    data = event.data
    if event.ref.stream not in TYPES or "blocks" not in data:
        return {
            "stream": event.ref.stream,
            "source": event.ref.source,
            "version": event.ref.version,
            "locator": segment.locator,
        }
    address = dict(data["source"])
    for k in ("owner_app_id", "segment_id", "observation_id", "thread_id"):
        if k in data:
            address[k] = data[k]
    address["path"] = segment.locator
    if match := re.match(r"^\$\.blocks\[(\d+)\]", segment.locator):
        i = int(match[1])
        if i >= len(data["blocks"]):
            raise ValueError("unknown block in the evidence locator")
        block = data["blocks"][i]
        address["block"] = i
        if blob_id := (block.get("ref") or {}).get("blob_id"):
            address["blob_id"] = blob_id
        for k in ("time_ms", "file_index", "page", "pages"):
            if k in block:
                address["locator"][k] = block[k]
    return address
