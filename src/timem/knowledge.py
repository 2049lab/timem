"""Read a linked reference library without adding owner events. See docs/knowledge.md."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Iterable

from .model import Event, Ref
from .ranking import TextIndex, normalize


@dataclass(frozen=True)
class KnowledgePage:
    """One visible source entry and its explicit, versioned relations."""

    ref: Ref
    item_id: str
    library: str | None
    title: str
    text: str
    aliases: tuple[str, ...]
    related: tuple[Ref, ...] = ()
    backlinks: tuple[Ref, ...] = ()


def _terms(values: object) -> tuple[str, ...]:
    if not isinstance(values, list):
        return ()
    return tuple(dict.fromkeys(s for s in values if isinstance(s, str) and s.strip()))


def pages(
    events: Iterable[Event], query: str, library: str | None, limit: int | None
) -> list[KnowledgePage]:
    """Resolve links against visible identities before narrowing the returned set."""
    records = {}
    targets = defaultdict(list)
    edges = {}
    for event in events:
        data = event.data
        origin = data.get("origin")
        if not isinstance(origin, dict) or origin.get("purpose") != "knowledge_base":
            continue
        collection = origin.get("library")
        if collection is not None and not isinstance(collection, str):
            continue
        if library is not None and collection != library:
            continue
        source = data.get("source")
        if not isinstance(source, dict) or not isinstance(source.get("item_id"), str):
            continue
        item = source["item_id"]
        app = data.get("owner_app_id")
        if not isinstance(app, str) or not app:
            # A missing app scope cannot be used to join independent documents.
            app = event.ref
        ref = event.ref
        body = "\n".join(
            b["text"]
            for b in data.get("blocks", ())
            if isinstance(b, dict)
            and b.get("type") == "text"
            and isinstance(b.get("text"), str)
        )
        records[ref] = KnowledgePage(
            ref, item, collection, data.get("title", ""), body, _terms(origin.get("aliases"))
        )
        targets[app, collection, item].append(ref)
        edges[ref] = [
            (app, collection, key) for key in _terms(origin.get("related")) if key != item
        ]

    outgoing = defaultdict(list)
    incoming = defaultdict(list)
    for ref, destinations in edges.items():
        for key in destinations:
            for target in targets.get(key, ()):
                outgoing[ref].append(target)
                incoming[target].append(ref)

    catalog = sorted(records.values(), key=lambda p: (normalize(p.title), p.ref.source))
    if query.strip():
        term = normalize(query)
        exact = [p for p in catalog if any(normalize(n) == term for n in (p.title, *p.aliases))]
        if exact:
            catalog = sorted(exact, key=lambda p: normalize(p.title) != term)
        else:
            index = TextIndex(((p.title, *p.aliases), p.text) for p in catalog)
            catalog = [catalog[i] for i in index.rank(query)]
    return [
        replace(page, related=tuple(outgoing[page.ref]), backlinks=tuple(incoming[page.ref]))
        for page in catalog[:limit]
    ]
