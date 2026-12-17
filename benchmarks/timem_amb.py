"""Adapter loaded by the external Agent Memory Benchmark v1 runner."""

from __future__ import annotations

import json
from importlib.metadata import PackageNotFoundError, version

from benchmarks.agent_memory.adapters.base import (
    Ask,
    MemoryAnswer,
    Usage,
    indexable,
    wants_a_date,
)
from benchmarks.agent_memory.normalization import phrase_in, tokens

from timem import Event, Memory, Segment


def slot(subject, predicate):
    return json.dumps((subject, predicate))


def words(text):
    return set(tokens(text.replace("_", " ").replace("-", " ")))


def resolve(question: str, matches: list[Segment], fetch) -> list[Event]:
    """Rank subject-anchored paths of length one or two by lexical coverage."""
    # The input is newest first. Only the current assertion in each slot can start a path.
    live = {}
    for segment in matches:
        live.setdefault(segment.topic, segment)
    # Topics already carry the subject. Fetch originals only along candidate paths.
    subjects = [(json.loads(topic)[0], segment) for topic, segment in live.items()]
    paths = []
    for subject, segment in subjects:
        if not phrase_in(question, subject.replace("_", " ")):
            continue
        first = fetch(segment)
        paths.append([first])
        target = words(first.data["value"])
        for other, second in subjects:
            if target == words(other):
                paths.append([first, fetch(second)])
    query = words(question)

    def rank(path):
        covered = set().union(*(words(row.text) for row in path))
        return len(query & covered), -len(path)

    return max(paths, key=rank, default=[])


class Timem:
    name = "timem"
    try:
        version = version("timem-core")
    except PackageNotFoundError:
        version = "source checkout"

    def reset(self, predicates):
        self.memory = Memory()
        self.predicates = predicates
        self.heads = {}
        self.calls = 0
        self.sdk_reads = 0

    def remember(self, event):
        if event.valid_to is not None:
            raise ValueError("This adapter handles v1 events without explicit expiry")
        topic = slot(event.subject, event.predicate)
        # Distinct effective times are changes. Same-time corrections share a revision chain.
        many = not self.predicates[event.predicate].single_valued
        key = json.dumps((topic, event.valid_from.isoformat(), event.object if many else None))
        data = dict(subject=event.subject, value=event.object, source=event.source, id=event.id)
        if key in self.heads:
            ref = self.memory.update(
                self.heads[key], text=indexable(event), data=data, observed_at=event.recorded_at
            )
        else:
            ref = self.memory.add(
                indexable(event),
                topic=topic,
                source=key,
                data=data,
                at=event.valid_from,
                observed_at=event.recorded_at,
            )
        self.heads[key] = ref

    def query(self, ask: Ask) -> MemoryAnswer:
        self.calls += 1
        cutoff = ask.known_at or ask.evaluated_at
        topic = slot(*ask.probe) if ask.probe else None
        matches = self.memory.search(topic=topic, end=ask.at, as_of=cutoff, limit=1000)
        # The harness counts each call into the adapter. Also count public SDK reads.
        self.sdk_reads += 1

        def fetch(segment):
            self.sdk_reads += 1
            return self.memory.get(segment.ref, as_of=cutoff)

        if not ask.probe:
            rows = resolve(ask.question, matches, fetch)
        elif ask.category == "provenance":
            # Who reported a value? Include later retracted reports.
            self.sdk_reads += len(matches)
            rows = [r for s in matches for r in self.memory.versions(s.ref, as_of=cutoff)]
            rows.sort(key=lambda r: r.observed_at, reverse=True)
        else:
            rows = [fetch(s) for s in matches]
        if ask.about is not None:
            rows = [r for r in rows if r.data["value"] == ask.about]
        if not rows:
            return MemoryAnswer()
        support = tuple(row.data["id"] for row in rows)
        if ask.category == "change_detection" or (
            ask.probe and not self.predicates[ask.probe[1]].single_valued and not ask.about
        ):
            return MemoryAnswer(
                values=tuple(sorted({r.data["value"] for r in rows})), support=support
            )
        # Use the first attestation for a named value and the latest for a state query.
        row = rows[-1] if ask.about is not None or not ask.probe else rows[0]
        if wants_a_date(ask):
            when = row.observed_at if ask.category == "knowledge_time" else row.at
            value = when.date().isoformat()
        elif ask.category == "provenance":
            value = row.data["source"]
        else:
            value = row.data["value"]
        return MemoryAnswer(value=value, support=(row.data["id"],) if ask.probe else support)

    def usage(self):
        return Usage(
            llm_calls=0,
            tokens=0,
            texts_embedded=0,
            db_reads=self.calls,
            extra={"sdk_read_calls": self.sdk_reads},
        )

    def close(self):
        self.memory.close()
