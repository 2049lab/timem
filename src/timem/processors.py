"""Small, deterministic adapters. No file access, inference service or language detection."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterator, Sequence
from statistics import fmean
from typing import Any

from . import blocks, media
from .inputs import TYPES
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


def messages(value: object) -> list[dict[str, Any] | str]:
    """Normalize a single message or a list of turns without flattening content parts."""
    if isinstance(value, dict) and ("content" in value or "text" in value):
        value = [value]
    if not isinstance(value, list) or not value:
        raise ValueError("expected a message or a nonempty message list")
    if any(not isinstance(turn, (str, dict)) for turn in value):
        raise TypeError("messages must be strings or objects")
    return list(value)


def _fragments(item: dict[str, Any] | str, path: str) -> Iterator[tuple[object, str, str]]:
    """Yield text, source locator and a safe display label for unrecognized parts."""
    if isinstance(item, str):
        yield item, path, path
        return
    content = item.get("content")
    if not isinstance(content, list) or not content:
        field = "text" if "text" in item else "content"
        text = item.get(field)
        if isinstance(text, str) and text.strip():
            path += f".{field}"
        yield text, path, item.get("uri") or path
        return

    if isinstance(item.get("text"), str) and item["text"].strip():
        yield item["text"], path + ".text", path
    for j, part in enumerate(content):
        location = f"{path}.content[{j}]"
        if isinstance(part, str):
            yield part, location, location
            continue
        if isinstance(part, dict):
            kind = part.get("type")
            text = part.get("text")
            if (
                kind in (None, "text", "input_text", "output_text")
                and isinstance(text, str)
                and text.strip()
            ):
                yield text, location + ".text", location
                continue
            if isinstance(kind, str) and kind.strip():
                yield None, location, kind
                continue
        yield None, location, location


def preview(points: Sequence[Point]) -> str:
    # Keep the opening and the latest signal of each kind in the preview.
    selected = {point.stage: i for i, point in enumerate(points)}
    return " · ".join(
        (
            ""
            if points[i].stage == "unknown"
            or points[i].text.startswith(("user: ", "assistant: ", "tool: "))
            else f"{points[i].stage}: "
        )
        + points[i].text[:100]
        for i in sorted({0, *selected.values()})
    )


def _parts(event: Event, stream: Stream, key: str, timeline: media._Timeline) -> list[Finding]:
    groups: dict[tuple[str | None, int], list[Point]] = defaultdict(list)
    missing = []
    timed = []
    exchange = 0
    exchange_topic = None
    items = event.data[key]
    if not isinstance(items, list):
        raise ValueError(f"{key} must be an array")
    for i, item in enumerate(items):
        path = f"$.{key}[{i}]"
        if not isinstance(item, (str, dict)):
            raise ValueError(f"expected a string or object at {path}")
        turn = item if isinstance(item, dict) else {}
        topic = turn.get("topic") or event.topic
        if key == "messages":
            if turn.get("role") in ("user", "client"):
                exchange, exchange_topic = i, topic
            elif topic is None and turn.get("role") in ("assistant", "tool"):
                topic = exchange_topic
        who = turn.get("speaker") or turn.get("role")
        offset = media._timecode(turn) if key == "chunks" or "seconds" in turn else ""
        isolated = key == "chunks" and (
            offset or turn.get("status") in ("pending", "uncertain")
        )
        points = [] if isolated else groups[topic, 0 if topic else exchange]
        for text, locator, fallback in _fragments(item, path):
            locator += offset
            if not isinstance(text, str) or not text.strip():
                missing.append(Finding(fallback, topic, locator, status="pending"))
                continue
            text = text.strip()
            default = "section" if key == "sections" else _stage(text, not points, stream)
            points.append(
                Point(turn.get("stage") or default, f"{who}: {text}" if who else text, locator)
            )

        if isolated and points:
            status = turn.get("status")
            timed.append(
                Finding(
                    " · ".join(p.text for p in points),
                    topic,
                    path + offset,
                    (*points, *timeline.during(turn)),
                    status if status in ("pending", "uncertain") else "ready",
                    span=media._span(turn),
                )
            )

    result = []
    for (topic, _), points in groups.items():
        if not points:
            continue
        result.append(Finding(preview(points), topic, f"$.{key}", tuple(points)))
    return result + timed + missing


def pending(event: Event, stream: Stream) -> Finding:
    return Finding(
        event.text.strip() or (event.uri or "").strip() or f"{stream.kind} input",
        status="pending",
    )


def _observation(data: dict, path: str) -> Finding:
    """A reading shared by sensors, upstream annotations and recognizers."""
    if not isinstance(data, dict) or not {"name", "value"} <= data.keys():
        raise ValueError("each observation needs a name and a scalar value")
    name, value = label(data["name"]), data["value"]
    if type(value) not in (int, float, str, bool) or not str(value).strip():
        raise ValueError("expected a scalar reading")
    subject = label(data["subject"]) if "subject" in data else ""
    unit = label(data["unit"]) if data.get("unit") else ""
    points = tuple(
        Point(k, v, path + "." + k)
        for k, v in (
            ("subject", subject),
            ("name", name),
            ("value", str(value)),
            ("unit", unit),
        )
        if v
    )
    return Finding(
        " ".join(p.text for p in points),
        locator=data.get("locator", path + ".value" + media._timecode(data)),
        points=points,
        status=data.get("status", "ready"),
        span=media._span(data),
    )


def process(event: Event, stream: Stream) -> list[Finding]:
    """Keep original speech, observations and unresolved requests side by side."""
    data = event.data
    if event.ref.stream in TYPES and "blocks" in data:
        return blocks.findings(event)
    timeline = media._Timeline()
    readings = []
    for i, note in enumerate(data.get("observations", [])):
        reading = _observation(note, f"$.observations[{i}]")
        readings.append(reading)
        if reading.status == "ready":
            at = note.get("start", note.get("seconds"))
            timeline.mark(at, Point("observation", reading.text, reading.locator))
    additional = media.findings(stream.kind, data, timeline) + readings
    base = _base(event, stream, timeline)
    if additional and len(base) == 1 and base[0].status == "pending" and base[0].locator == "$":
        base = []
    return base + additional


def _base(event: Event, stream: Stream, timeline: media._Timeline) -> list[Finding]:
    kind, data = stream.kind, event.data
    key = {
        "chat": "messages",
        "ai": "messages",
        "audio": "chunks",
        "transcript": "chunks",
        "video": "chunks",
        "document": "sections",
    }.get(kind)
    if (
        key is None
        and isinstance(data.get("messages"), list)
        and not event.text.strip()
        and kind not in ("image", "sensor", "activity", "event")
    ):
        key = "messages"
    if key and key in data:
        parts = _parts(event, stream, key, timeline)
        if parts:
            return parts
    if kind in ("sensor", "activity", "event") and data.get("name") and "value" in data:
        return [_observation(data, "$")]
    if kind == "sensor" and data.get("samples"):
        values = data["samples"]
        if not all(type(v) in (int, float) and math.isfinite(v) for v in values):
            raise ValueError("samples must be finite numbers")
        unit = data.get("unit", "")
        return [
            Finding(
                f"n={len(values)} min={min(values):g} mean={fmean(values):g} max={max(values):g} {unit}".rstrip(),
                locator="$.samples",
                points=tuple(media._steps(values, timeline, unit=unit))
                if not any(k in data for k in ("hz", "threshold", "window"))
                else (),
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
    if not isinstance(finding, Finding) or finding.status not in (
        "ready",
        "pending",
        "uncertain",
    ):
        raise ValueError("expected a ready, uncertain or pending Finding")
    if finding.span is not None and (
        not isinstance(finding.span, tuple)
        or len(finding.span) != 2
        or not all(media._seconds(x) for x in finding.span)
        or finding.span[0] > finding.span[1]
    ):
        raise ValueError("span must be an ordered pair of nonnegative seconds")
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
