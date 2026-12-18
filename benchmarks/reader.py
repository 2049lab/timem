"""Build bounded reader inputs from one authorized, fixed snapshot of a conversation.

Pass (stream, turns) pairs with dated (time, speaker, text) turns. The caller supplies
the snapshot, questions and optional similarity function. No answer labels, model
provider or dataset-specific prompts enter the selection algorithm.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable, NamedTuple

from timem import Change, Memory
from timem.retrieval import _passage, _sizes, tokens

Turn = tuple[datetime, str, str]


class Passage(NamedTuple):
    at: datetime
    text: str
    # Zero-based session and turn positions in the input, including unabridged turns.
    positions: tuple[tuple[int, int], ...]


def _index(sessions):
    """Keep the question and its generated response at a single address."""
    exchanges = {}
    adjacent = {}
    streams = {}
    for i, (stream, session) in enumerate(sessions):
        previous = None
        for j, (at, speaker, text) in enumerate(session):
            if not speaker.strip() or not isinstance(text, str):
                raise ValueError("expected a speaker and text for each turn")
            if previous is None or speaker not in ("assistant", "tool"):
                key = f"{i:04d}-{j:04d}"
                streams[key] = stream
                exchanges[key] = []
                adjacent[key] = []
                if previous is not None:
                    adjacent[previous].append(key)
                    adjacent[key].append(previous)
                previous = key
            exchanges[previous].append((at, speaker, text, (i, j)))
    return exchanges, adjacent, streams


def _change(key, turns, stream):
    at, speaker, text, _ = turns[0]
    end = turns[-1][0]
    if len(turns) == 1:
        return Change(stream, key, 1, at=at, observed_at=at, text=f"{speaker}: {text}")
    messages = [{"role": role, "content": body} for _, role, body, _ in turns]
    return Change(stream, key, 1, data={"messages": messages}, at=at, end=end, observed_at=end)


def _read(memory, query, exchanges, adjacent, latest, budget, limit):
    story = memory.recall(query, limit=limit, as_of=latest)
    hits = {ref.source for ref in story.sources}
    support = {}
    for key in hits:
        for other in adjacent[key]:
            delta = exchanges[key][0][0] - exchanges[other][0][0]
            if other not in hits and abs(delta) <= timedelta(minutes=5):
                support[other] = support.get(other, 0) + 1
    # One hop only. A turn between two hits has two independent leads.
    keys = sorted(hits) + sorted(support, key=lambda k: (-support[k], k))
    terms = set(tokens(query))
    groups = [[f"{who}: {text}".strip() for _, who, text, _ in exchanges[k]] for k in keys]
    # Preserve whole replies when a reader has room. Extras stay brief.
    lengths = [
        min(budget if k in hits else 420, sum(map(len, g)) + 3 * (len(g) - 1))
        for k, g in zip(keys, groups)
    ]
    pieces = {}
    for k, group, n in zip(keys, groups, _sizes(lengths, budget, 0)):
        turns = exchanges[k]
        pieces[k] = Passage(turns[0][0], _passage(group, terms, n), tuple(t[3] for t in turns))
    return [pieces[k] for k in sorted(pieces, key=lambda k: (pieces[k].at, k))]


def contexts(
    sessions: Iterable[tuple[str, Iterable[Turn]]],
    questions: Iterable[str],
    *,
    similarity=None,
    budget: int = 12600,
    limit: int = 15,
) -> Iterable[list[Passage]]:
    """Yield evidence for each question. Use a new call for each user and cutoff."""
    if type(budget) is not int or budget < 64:
        raise ValueError("budget must be an integer of at least 64 characters")
    exchanges, adjacent, streams = _index(sessions)
    latest = max((t[0] for turns in exchanges.values() for t in turns), default=None)
    with Memory(similarity=similarity) as memory:
        if exchanges:
            memory.ingest(_change(k, v, streams[k]) for k, v in exchanges.items())
        for query in questions:
            yield (
                _read(memory, query, exchanges, adjacent, latest, budget, limit)
                if exchanges
                else []
            )
