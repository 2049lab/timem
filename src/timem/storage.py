"""SQLite journal and materialized segment index. Timestamps sort as UTC strings."""

from __future__ import annotations

import json
import sqlite3
from collections import deque
from contextvars import ContextVar
from dataclasses import asdict
from datetime import datetime
from typing import Iterable

from . import processors
from .context import Context
from .model import Event, Finding, Hint, Link, Point, Ref, Segment, Stream, instant, stamp

PROCESSING = ContextVar("timem_processing", default=False)

SCHEMA = """
CREATE TABLE IF NOT EXISTS policies (
    user TEXT PRIMARY KEY, signature TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    user TEXT, stream TEXT, source TEXT, version INTEGER,
    at TEXT, finish TEXT, observed TEXT, text TEXT, topic TEXT, uri TEXT, data TEXT, deleted INTEGER,
    PRIMARY KEY (user,stream,source,version)
);
CREATE INDEX IF NOT EXISTS known ON events(user,observed);
CREATE TABLE IF NOT EXISTS receipts (
    user TEXT, stream TEXT, source TEXT, revision INTEGER, version INTEGER,
    PRIMARY KEY (user,stream,source,revision)
);
CREATE TABLE IF NOT EXISTS segments (
    user TEXT, stream TEXT, source TEXT, version INTEGER, part INTEGER,
    at TEXT, finish TEXT, topic TEXT, text TEXT, status TEXT, locator TEXT, points TEXT,
    basis TEXT, origins TEXT, earliest TEXT, searchable TEXT,
    PRIMARY KEY (user,stream,source,part)
);
CREATE INDEX IF NOT EXISTS timeline ON segments(user,finish,stream,source,part);
CREATE INDEX IF NOT EXISTS by_topic ON segments(user,topic,finish);
CREATE INDEX IF NOT EXISTS by_stream ON segments(user,stream,finish);
CREATE TABLE IF NOT EXISTS watches (
    user TEXT, stream TEXT, source TEXT, target TEXT, lo TEXT, hi TEXT,
    PRIMARY KEY (user,stream,source,target,lo,hi)
);
CREATE INDEX IF NOT EXISTS by_range ON watches(user,target,hi,lo);
"""


def connect(path: str) -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def ref(row: sqlite3.Row) -> Ref:
    return Ref(row["user"], row["stream"], row["source"], row["version"])


def event(row: sqlite3.Row) -> Event:
    return Event(
        ref(row),
        instant(row["at"]),
        instant(row["finish"]),
        instant(row["observed"]),
        row["text"],
        row["topic"],
        row["uri"],
        json.loads(row["data"]),
        bool(row["deleted"]),
    )


def segment(row: sqlite3.Row) -> Segment:
    return Segment(
        ref(row),
        row["part"],
        instant(row["at"]),
        instant(row["finish"]),
        row["topic"],
        row["text"],
        row["status"],
        row["locator"],
        tuple(Point(**p) for p in json.loads(row["points"])),
        tuple(Link(Ref(**p["ref"]), p["part"]) for p in json.loads(row["basis"])),
    )


def latest(db: sqlite3.Connection, user: str, stream: str, source: str) -> Event | None:
    row = db.execute(
        """SELECT * FROM events WHERE user=? AND stream=? AND source=?
                         ORDER BY version DESC LIMIT 1""",
        (user, stream, source),
    ).fetchone()
    return event(row) if row else None


def append(db: sqlite3.Connection, item: Event) -> None:
    r = item.ref
    db.execute(
        "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            r.user,
            r.stream,
            r.source,
            r.version,
            stamp(item.at),
            stamp(item.end),
            stamp(item.observed_at),
            item.text,
            item.topic,
            item.uri,
            json.dumps(item.data, allow_nan=False),
            item.deleted,
        ),
    )


def visible(db: sqlite3.Connection, user: str, cutoff: str) -> Iterable[Event]:
    # Rank before applying the tombstone and event-time filters. A moved source
    # must not reveal its superseded version while its new end lies in the future.
    rows = db.execute(
        """
        WITH heads AS (
          SELECT stream,source,max(version) AS version FROM events
          WHERE user=? AND observed<=? GROUP BY stream,source
        )
        SELECT e.* FROM events e JOIN heads USING (stream,source,version)
        WHERE user=? AND NOT deleted AND finish<=? ORDER BY finish,stream,source
    """,
        (user, cutoff, user, cutoff),
    )
    return (event(row) for row in rows)


class Index:
    def __init__(self, db: sqlite3.Connection, user: str, streams: dict[str, Stream]):
        self.db = db
        self.user = user
        self.streams = streams

    def _history(
        self,
        item: Event,
        policy: Stream,
        names: tuple[str, ...],
        since: datetime,
        count: int,
        topic: str | None,
    ):
        r = item.ref
        lo, hi = stamp(since), stamp(item.at)
        # Also retain empty reads. A late arrival can change a negative result.
        self.db.executemany(
            "INSERT OR IGNORE INTO watches VALUES (?,?,?,?,?,?)",
            [(r.user, r.stream, r.source, name, lo, hi) for name in names],
        )
        params = [r.user, lo, hi, lo]
        query = """SELECT user,stream,source,version,part,at,finish,topic,
                   substr(text,1,512) AS preview,status,origins,earliest FROM segments
                   WHERE user=? AND finish>=? AND finish<? AND earliest>=?"""
        if topic is not None:
            query += " AND topic=?"
            params.append(topic)
        if "*" not in names:
            query += " AND stream IN (" + ",".join("?" for _ in names) + ")"
            params.extend(names)
        # A derived hint may itself contain information from other streams.
        if "*" not in policy.read:
            query += """ AND NOT EXISTS (
                SELECT 1 FROM json_each(segments.origins)
                WHERE value NOT IN (SELECT value FROM json_each(?)))"""
            params.append(json.dumps((policy.name, *policy.read)))
        query += " ORDER BY finish DESC,stream DESC,source DESC,part DESC LIMIT ?"
        for row in self.db.execute(query, (*params, count)):
            hint = Hint(
                Link(ref(row), row["part"]),
                instant(row["at"]),
                instant(row["finish"]),
                row["topic"],
                row["preview"],
                row["status"],
            )
            yield hint, set(json.loads(row["origins"])), instant(row["earliest"])

    def project(self, item: Event) -> None:
        r = item.ref
        policy = self.streams.get(r.stream) or Stream(
            r.stream, r.stream if r.stream != "notes" else "text"
        )
        ctx = Context(item, policy, lambda *args: self._history(item, policy, *args))
        token = PROCESSING.set(True)
        try:
            output = policy.processor(item, ctx) if policy.processor else ctx.default()
            findings = [output] if isinstance(output, Finding) else list(output)
            for f in findings:
                processors.validate(f)
        finally:
            ctx._closed = True
            PROCESSING.reset(token)
        for i, f in enumerate(findings or [processors.pending(item, policy)]):
            topic = f.topic if f.topic is not None else item.topic
            searchable = "\n".join(
                [topic or "", f.text, *(p.text for p in f.points)]
            ).casefold()
            self.db.execute(
                "INSERT INTO segments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    r.user,
                    r.stream,
                    r.source,
                    r.version,
                    i,
                    stamp(item.at),
                    stamp(item.end),
                    topic,
                    f.text,
                    f.status,
                    f.locator,
                    json.dumps([asdict(p) for p in f.points]),
                    json.dumps([asdict(link) for link in ctx._links]),
                    json.dumps(sorted(ctx._origins)),
                    stamp(ctx._earliest),
                    searchable,
                ),
            )

    def replace(self, changes: Iterable[tuple[Event | None, Event]]) -> None:
        """Find the transitive set of readers, then replay once in causal order."""
        dirty: set[tuple[str, str]] = set()
        queue: deque[tuple[str, str]] = deque()
        for old, new in changes:
            dirty.add((new.ref.stream, new.ref.source))
            for e in (old, new):
                if e and not e.deleted:
                    queue.append((e.ref.stream, stamp(e.end)))
        while queue:
            stream, end = queue.popleft()
            readers = self.db.execute(
                """
              SELECT s.stream,s.source,s.finish FROM watches w
              JOIN segments s USING (user,stream,source)
              WHERE w.user=? AND w.target IN (?, '*') AND w.lo<=? AND w.hi>? AND s.part=0
            """,
                (self.user, stream, end, end),
            )
            for row in readers:
                reader = row["stream"], row["source"]
                if reader not in dirty:
                    dirty.add(reader)
                    queue.append((reader[0], row["finish"]))
        todo = []
        for stream, source in dirty:
            key = (self.user, stream, source)
            self.db.execute("DELETE FROM watches WHERE user=? AND stream=? AND source=?", key)
            self.db.execute("DELETE FROM segments WHERE user=? AND stream=? AND source=?", key)
            current = latest(self.db, *key)
            if current and not current.deleted:
                todo.append(current)
        for item in sorted(todo, key=lambda e: (e.end, e.ref.stream, e.ref.source)):
            self.project(item)
