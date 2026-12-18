"""Translate dated conversations and source coordinates. All retrieval is in Memory.recall."""

from __future__ import annotations

import re
from datetime import datetime
from typing import NamedTuple

from timem import Change, Memory, Stream


class Passage(NamedTuple):
    at: datetime
    text: str
    positions: tuple[tuple[int, int], ...]


def changes(sessions):
    """Assign stable coordinates within a fixed input, keeping generated replies together."""
    for i, (stream, turns) in enumerate(sessions):
        groups = {}
        for j, (at, speaker, text) in enumerate(turns):
            if not speaker.strip() or not isinstance(text, str):
                raise ValueError("expected a speaker and text for each turn")
            if not groups or speaker not in ("assistant", "tool"):
                first = j
                groups[first] = []
            groups[first].append((at, speaker, text))
        for j, group in groups.items():
            at, speaker, text = group[0]
            end = group[-1][0]
            source = f"{i:04d}-{j:04d}"
            messages = [
                {"role": role, "content": body} if body.strip() else f"{role}:"
                for _, role, body in group
            ]
            yield Change(
                f"{i}/{stream}",
                source,
                1,
                at=at,
                end=end,
                observed_at=end,
                text=f"{speaker}: {text}" if len(group) == 1 else "",
                data={"messages": messages} if len(group) > 1 else None,
            )


def coordinates(passage):
    session, first = map(int, passage.link.ref.source.split("-"))
    positions = []
    for locator in passage.locators:
        match = re.match(r"\$\.messages\[(\d+)\]", locator)
        positions.append((session, first + (int(match[1]) if match else 0)))
    return Passage(passage.at, passage.text, tuple(dict.fromkeys(positions)))


def contexts(sessions, questions, *, similarity=None, budget=12600, limit=15):
    """Supply one already authorized snapshot per call. Keep labels outside the input."""
    if type(budget) is not int or budget < 64:
        raise ValueError("budget must be an integer of at least 64 characters")
    events = list(changes(sessions))
    latest = max((e.end for e in events), default=None)
    streams = [Stream(name, "chat") for name in sorted({e.stream for e in events})]
    with Memory(similarity=similarity, streams=streams) as memory:
        memory.ingest(events)
        for question in questions:
            story = memory.recall(question, as_of=latest, limit=limit, budget=budget)
            yield [coordinates(p) for p in story.passages]
