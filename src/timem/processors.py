"""Small, deterministic adapters. No file access, inference service or language detection."""

from __future__ import annotations

import math
from collections import defaultdict
from statistics import fmean

from .model import Event, Finding, Point, Stream, label

# The first matching prefix wins. Explicit stage annotations always win over rules.
_CUES = (
    ("because ", "trigger"),
    ("request:", "trigger"),
    ("goal:", "trigger"),
    ("tried ", "action"),
    ("built ", "action"),
    ("sent ", "action"),
    ("feedback:", "feedback"),
    ("result:", "feedback"),
    ("failed ", "feedback"),
    ("instead ", "turn"),
    ("but ", "turn"),
    ("changed ", "turn"),
    ("decided ", "decision"),
    ("agreed ", "decision"),
    ("todo:", "open"),
    ("open:", "open"),
)


def _stage(text: str, first: bool, stream: Stream) -> str:
    for prefix, stage in stream.rules + _CUES:
        if text.casefold().startswith(prefix.casefold()):
            return stage
    if text.endswith(("?", "？")):
        return "trigger" if first else "open"
    return "unknown"


def _parts(event: Event, stream: Stream, key: str) -> list[Finding]:
    groups: dict[str | None, list[Point]] = defaultdict(list)
    missing = []
    text: object
    items = event.data[key]
    if not isinstance(items, list):
        raise ValueError(f"{key} must be an array")
    for i, item in enumerate(items):
        path = f"$.{key}[{i}]"
        if isinstance(item, str):
            text, item = item, {}
        elif isinstance(item, dict):
            field = "text" if "text" in item else "content"
            text = item.get(field)
            if isinstance(text, str) and text.strip():
                path += f".{field}"
        else:
            raise ValueError(f"expected a string or object at {path}")
        topic = item.get("topic") or event.topic
        if not isinstance(text, str) or not text.strip():
            missing.append(Finding(item.get("uri") or path, topic, path, status="pending"))
            continue
        text = text.strip()
        points = groups[topic]
        if key == "sections":
            default = "section"
        else:
            default = _stage(text, not points, stream)
        who = item.get("speaker") or item.get("role")
        if "seconds" in item:
            path += f" @ {item['seconds']}s"
        points.append(
            Point(item.get("stage") or default, f"{who}: {text}" if who else text, path)
        )

    result = []
    for topic, points in groups.items():
        # Keep the opening and the latest signal of each kind in the preview.
        selected = {point.stage: i for i, point in enumerate(points)}
        preview = " · ".join(
            f"{points[i].stage}: {points[i].text[:100]}"
            for i in sorted({0, *selected.values()})
        )
        result.append(Finding(preview, topic, f"$.{key}", tuple(points)))
    return result + missing


def pending(event: Event, stream: Stream) -> Finding:
    return Finding(
        event.text.strip() or (event.uri or "").strip() or f"{stream.kind} input",
        status="pending",
    )


def process(event: Event, stream: Stream) -> list[Finding]:
    kind, data = stream.kind, event.data
    key = {
        "chat": "messages",
        "ai": "messages",
        "audio": "chunks",
        "transcript": "chunks",
        "video": "chunks",
        "document": "sections",
    }.get(kind)
    if key and key in data:
        parts = _parts(event, stream, key)
        if parts:
            return parts
    if kind == "sensor" and data.get("samples"):
        values = data["samples"]
        if not all(type(v) in (int, float) and math.isfinite(v) for v in values):
            raise ValueError("samples must be finite numbers")
        unit = data.get("unit", "")
        return [
            Finding(
                f"n={len(values)} min={min(values):g} mean={fmean(values):g} max={max(values):g} {unit}".rstrip(),
                locator="$.samples",
            )
        ]
    if kind in ("activity", "event") and data.get("name"):
        return [Finding(data["name"], locator="$.name")]
    if kind in ("image", "video") and data.get("caption"):
        return [Finding(data["caption"], locator="$.caption")]
    if kind == "audio" and data.get("transcript"):
        return [Finding(data["transcript"], locator="$.transcript")]
    if event.text.strip() and kind in (
        "text",
        "chat",
        "ai",
        "document",
        "transcript",
        "activity",
        "event",
        "audio",
        "image",
        "video",
    ):
        return [Finding(event.text, locator="$.text")]
    return [pending(event, stream)]


def validate(finding: Finding) -> None:
    if not isinstance(finding, Finding) or finding.status not in ("ready", "pending"):
        raise ValueError("expected a ready or pending Finding")
    if finding.topic is not None:
        label(finding.topic)
    for text in (finding.text, finding.locator):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("empty finding or locator")
    for point in finding.points:
        label(point.stage)
        label(point.locator)
        if not isinstance(point.text, str) or not point.text.strip():
            raise ValueError("invalid point")
