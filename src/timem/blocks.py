"""Ordered evidence blocks shared by documents, messages and prepared media."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Iterator, Mapping

from . import media
from .model import Event, Finding, Point


def enrich(
    data: dict,
    blobs: Mapping[str, bytes],
    models: Mapping[str, media.Recognizer],
    want: tuple[str, ...],
    cache: media.Cache,
) -> dict:
    """Use only caller-provided bytes. Keep the original reference with every result."""
    blocks = []
    for block in data["blocks"]:
        kind = block["type"]
        ref = block.get("ref") or {}
        raw = blobs.get(ref["blob_id"]) if ref.get("blob_id") else None
        result = block.copy()
        blocks.append(result)
        if not raw or kind not in ("audio", "video", "image", "file"):
            continue
        if not isinstance(raw, bytes):
            raise TypeError("expected bytes for blob content")
        goal = {
            "audio": "transcript",
            "image": "caption",
            "video": "script",
            "file": "file_text",
        }[kind]
        known = block.get("description") or block.get("text")
        if known and not want:
            continue
        if kind == "file" and not known and "file_text" not in models and not want:
            mime = str(block.get("mime_type", "")).split(";")[0]
            if mime.startswith("text/") or mime in ("application/json", "application/xml"):
                try:
                    result["text"] = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    pass
            continue
        derived = media.enrich(
            kind,
            {goal: known} if known else {},
            content=raw,
            want=want or (goal,),
            recognizers=models,
            cache=cache,
        )
        if known:
            derived.pop(goal, None)
        if goal in derived and not isinstance(derived[goal], str):
            raise TypeError(f"{goal} must return text")
        if kind in ("file", "image", "video") and goal in derived:
            result["description"] = derived.pop(goal)
        result["derived"] = derived
    return {**data, "blocks": blocks}


def _parts(block: dict, path: str) -> Iterator[Finding]:
    kind = block["type"]
    if "file_index" in block:
        path += f" @ file[{block['file_index']}]"
    if "time_ms" in block:
        lo, hi = block["time_ms"]
        path += f" @ {lo}–{hi}ms"
    span = media._span(block)
    text = block.get("text") or block.get("description")
    if kind == "json":
        text = json.dumps(block.get("data"), ensure_ascii=False, sort_keys=True)
    ready = False
    if isinstance(text, str) and text.strip():
        ready = True
        if kind in ("text", "file") and ("\n#" in text or len(text) > 2400):
            # Keep headings attached to their text and retain original offsets.
            for section in re.finditer(r"(?ms).+?(?=^#{1,6}\s|\Z)", text):
                start, stop = section.span()
                while start < stop:
                    cut = min(start + 2400, stop)
                    if cut < stop:
                        newline = text.rfind("\n", start, cut)
                        if newline > start:
                            cut = newline + 1
                    if text[start:cut].strip():
                        yield Finding(
                            text[start:cut].strip(),
                            locator=f"{path} @ chars[{start}:{cut}]",
                            span=span,
                        )
                    start = cut
        else:
            yield Finding(text.strip(), locator=path, span=span)
    if block.get("ocr"):
        ready = True
        yield Finding(block["ocr"], locator=path + ".ocr", span=span)
    values = block.get("derived", {})
    if values:
        if values.get("chunks"):
            for j, chunk in enumerate(values["chunks"]):
                yield Finding(
                    chunk["text"], locator=f"{path}.chunks[{j}]", span=media._span(chunk)
                )
        elif values.get("transcript") and kind != "video":
            yield Finding(values["transcript"], locator=path + ".transcript", span=span)
        for result in media.findings(kind, values):
            yield replace(result, locator=path + result.locator[1:])
    elif not ready:
        yield Finding(f"{kind} pending", locator=path, status="pending", span=span)


def findings(event: Event) -> list[Finding]:
    results = []
    data = event.data
    for i, block in enumerate(data["blocks"]):
        role = block.get("role") or data.get("role")
        speaker = block.get("speaker") or data.get("speaker")
        for part in _parts(block, f"$.blocks[{i}]"):
            if part.status != "ready":
                results.append(part)
                continue
            who = role or speaker
            text = f"{who}: {part.text}" if who else part.text
            points = list(part.points)
            if speaker and speaker != who:
                points.append(Point("speaker", speaker, part.locator))
            if data.get("title"):
                points.append(Point("title", data["title"], "$.title"))
            results.append(replace(part, text=text, points=tuple(points)))
    return results
