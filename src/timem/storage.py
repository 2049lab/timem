"""SQLite journal and materialized segment index. Timestamps sort as UTC strings."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import deque
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Iterable, Iterator

from . import assets, evolution, processors, retrieval
from .context import Context
from .inference import Judge, Model
from .inputs import TYPES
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
    basis TEXT, origins TEXT, earliest TEXT, searchable TEXT, recording TEXT, clip_start TEXT, clip_end TEXT,
    PRIMARY KEY (user,stream,source,part)
);
CREATE INDEX IF NOT EXISTS timeline ON segments(user,finish,stream,source,part);
CREATE INDEX IF NOT EXISTS topic_time ON segments(user,topic,finish,stream,source,part);
CREATE INDEX IF NOT EXISTS by_stream ON segments(user,stream,finish);
CREATE INDEX IF NOT EXISTS by_recording ON segments(user,recording,clip_end,clip_start) WHERE recording IS NOT NULL;
CREATE TABLE IF NOT EXISTS projection_clock (
    user TEXT PRIMARY KEY, frontier TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS replay_ranges (
    user TEXT, lo TEXT, hi TEXT, PRIMARY KEY (user,hi,lo)
);
CREATE TABLE IF NOT EXISTS active_since (
    user TEXT, stream TEXT, source TEXT, since TEXT,
    PRIMARY KEY (user,stream,source)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS retired_segments AS
    SELECT *, CAST('' AS TEXT) AS since, CAST('' AS TEXT) AS until FROM segments WHERE 0;
CREATE INDEX IF NOT EXISTS retired_time ON retired_segments(user,finish,stream,source,part);
CREATE INDEX IF NOT EXISTS retired_topic ON retired_segments(user,topic,finish,stream,source,part);
CREATE INDEX IF NOT EXISTS retired_source ON retired_segments(user,stream,source,part,until);
CREATE TABLE IF NOT EXISTS watches (
    user TEXT, stream TEXT, source TEXT, target TEXT, lo TEXT, hi TEXT,
    PRIMARY KEY (user,stream,source,target,lo,hi)
);
CREATE INDEX IF NOT EXISTS by_range ON watches(user,target,hi,lo);
"""


def connect(path: str) -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None, timeout=10)
    db.row_factory = sqlite3.Row
    columns = {row[1] for row in db.execute("PRAGMA table_info(steps)")}
    segments = {row[1] for row in db.execute("PRAGMA table_info(segments)")}
    if (columns and "trail" not in columns) or (segments and "clip_end" not in segments):
        db.close()
        raise ValueError("Incompatible memory format. Replay your sources in a new database.")
    db.executescript(SCHEMA + assets.SCHEMA + evolution.SCHEMA)
    retrieval.setup(db)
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
        (instant(row["clip_start"]), instant(row["clip_end"])),
        row["recording"],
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


def visible(
    db: sqlite3.Connection, user: str, cutoff: str, *, stream: str | None = None
) -> Iterable[Event]:
    # Rank before applying the tombstone and event-time filters. A moved source
    # must not reveal its superseded version while its new end lies in the future.
    rows = db.execute(
        """
        WITH heads AS (
          SELECT stream,source,max(version) AS version FROM events
          WHERE user=? AND observed<=? AND (? IS NULL OR stream=?) GROUP BY stream,source
        )
        SELECT e.* FROM events e JOIN heads USING (stream,source,version)
        WHERE user=? AND NOT deleted AND finish<=? ORDER BY finish,stream,source
    """,
        (user, cutoff, stream, stream, user, cutoff),
    )
    return (event(row) for row in rows)


def is_historical(db: sqlite3.Connection) -> bool:
    """The live keyword index applies only to the unshadowed current table."""
    return (
        db.execute(
            "SELECT 1 FROM sqlite_temp_master WHERE type='view' AND name='segments'"
        ).fetchone()
        is not None
    )


@contextmanager
def _view(db: sqlite3.Connection, query: str) -> Iterator[sqlite3.Connection]:
    db.execute("CREATE TEMP VIEW segments AS " + query)
    try:
        yield db
    finally:
        db.execute("DROP VIEW temp.segments")


@contextmanager
def snapshot(
    db: sqlite3.Connection,
    user: str,
    streams: dict[str, Stream],
    cutoff: str,
    model: Model | None = None,
) -> Iterator[sqlite3.Connection]:
    """Select projections valid at the cutoff, inside the caller's read transaction."""
    if not db.execute(
        "SELECT 1 FROM events WHERE user=? AND observed>? LIMIT 1", (user, cutoff)
    ).fetchone():
        yield db
        return
    covered = db.execute(
        """SELECT 1 FROM projection_clock WHERE user=? AND NOT EXISTS (
           SELECT 1 FROM replay_ranges WHERE user=? AND lo<=? AND hi>?)""",
        (user, user, cutoff, cutoff),
    ).fetchone()
    if not covered:
        # A legacy store, new rules, or a backdated observation may invalidate a
        # past interval. Never mix its evidence with the latest derived state.
        with closing(connect(":memory:")) as scratch:
            index = Index(scratch, user, streams)
            for item in visible(db, user, cutoff):
                index.project(item)
            evolution.reset(
                scratch, user, "", Judge(model, streams, scratch, db, True) if model else None
            )
            with _view(
                scratch, "SELECT rowid, *, NULL AS since, NULL AS until FROM main.segments"
            ):
                yield scratch
        return

    # SQLite view definitions cannot bind parameters. SQLite quotes both values.
    # Keep column affinities equal across the UNION so SQLite can merge indexed
    # results and stop at LIMIT instead of sorting every visible row.
    owner, t = db.execute("SELECT quote(?),quote(?)", (user, cutoff)).fetchone()
    with _view(
        db,
        f"""
        SELECT s.rowid AS rowid,s.*,a.since,CAST(NULL AS TEXT) AS until
        FROM main.segments s JOIN main.active_since a USING(user,stream,source)
        WHERE s.user={owner} AND a.since<={t} AND s.finish<={t}
        UNION ALL
        SELECT CAST(-r.rowid AS INTEGER),r.* FROM main.retired_segments r
        WHERE r.user={owner} AND r.since<={t} AND r.until>{t} AND r.finish<={t}
    """,
    ):
        yield db


class Index:
    def __init__(
        self,
        db: sqlite3.Connection,
        user: str,
        streams: dict[str, Stream],
        model: Model | None = None,
    ):
        self.db = db
        self.user = user
        self.streams = streams
        self.judge = Judge(model, streams, db, db) if model else None

    def reset_clock(self) -> str:
        # 0.2 stores have current projections but no activation times. Preserve
        # their live rows without forcing any retired inputs through new code.
        frontier = (
            self.db.execute(
                "SELECT max(observed) FROM events WHERE user=?", (self.user,)
            ).fetchone()[0]
            or ""
        )
        self.db.execute(
            "INSERT OR REPLACE INTO projection_clock VALUES (?,?)", (self.user, frontier)
        )
        if frontier:
            self.db.execute(
                "INSERT OR IGNORE INTO replay_ranges VALUES (?, '', ?)", (self.user, frontier)
            )
            self.db.execute(
                """INSERT OR REPLACE INTO active_since SELECT user,stream,source,? FROM segments
                   WHERE user=? AND part=0""",
                (frontier, self.user),
            )
        return frontier

    def rebuild(self) -> None:
        """Reset only this user's projections when their processing policy changes."""
        for table in (
            "segments",
            "watches",
            "active_since",
            "retired_segments",
            "replay_ranges",
        ):
            self.db.execute(f"DELETE FROM {table} WHERE user=?", (self.user,))
        for item in visible(self.db, self.user, "9999-12-31T23:59:59.999999+00:00"):
            self.project(item)
        evolution.reset(self.db, self.user, self.reset_clock(), self.judge)

    def _history(
        self,
        item: Event,
        policy: Stream,
        names: tuple[str, ...],
        since: datetime,
        count: int,
        topic: str | None,
        *,
        request: str | None = None,
    ):
        r = item.ref
        lo, hi = stamp(since), stamp(item.at)
        # Also retain empty reads. A late arrival can change a negative result.
        self.db.executemany(
            "INSERT OR IGNORE INTO watches VALUES (?,?,?,?,?,?)",
            [(r.user, r.stream, r.source, name, lo, hi) for name in names],
        )
        params = [r.user, lo, hi, lo]
        where = "s.user=? AND s.finish>=? AND s.finish<? AND s.earliest>=?"
        if topic is not None:
            where += " AND s.topic=?"
            params.append(topic)
        if "*" not in names:
            where += " AND s.stream IN (" + ",".join("?" for _ in names) + ")"
            params.extend(names)
        # A derived hint may itself contain information from other streams.
        if "*" not in policy.read:
            where += """ AND NOT EXISTS (
                SELECT 1 FROM json_each(s.origins)
                WHERE value NOT IN (SELECT value FROM json_each(?)))"""
            params.append(json.dumps((policy.name, *policy.read)))
        rows: Iterable[sqlite3.Row]
        if request is not None:
            rows, _ = retrieval.rank(self.db, r.user, request, where, params, count)
        else:
            query = (
                """SELECT s.user,s.stream,s.source,s.version,s.part,s.at,s.finish,s.topic,
                       substr(s.text,1,512) AS text,s.status,s.origins,s.earliest
                       FROM segments s WHERE """
                + where
            )
            query += " ORDER BY s.finish DESC,s.stream DESC,s.source DESC,s.part DESC LIMIT ?"
            rows = self.db.execute(query, (*params, count))
        for row in rows:
            hint = Hint(
                Link(ref(row), row["part"]),
                instant(row["at"]),
                instant(row["finish"]),
                row["topic"],
                row["text"][:512],
                row["status"],
            )
            yield hint, set(json.loads(row["origins"])), instant(row["earliest"])

    def project(self, item: Event) -> None:
        r = item.ref
        policy = self.streams.get(r.stream) or Stream(
            r.stream, TYPES.get(r.stream, r.stream if r.stream != "notes" else "text")
        )
        ctx = Context(
            item,
            policy,
            lambda *args: self._history(item, policy, *args),
            recall=lambda query, names, since, count: self._history(
                item, policy, names, since, count, None, request=query
            ),
        )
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
            recording = None
            # The source stays atomic for visibility and replay. An offset outside
            # its declared duration remains a locator, never an inferred clock.
            start, end = item.at, item.end
            timed = f.span is None or f.span[1] <= (end - start).total_seconds()
            if f.span is not None and timed:
                start = item.at + timedelta(seconds=f.span[0])
                end = item.at + timedelta(seconds=f.span[1])
            if (
                timed
                and item.uri
                and policy.kind in ("image", "video", "audio", "transcript")
                and f.locator
                not in ("$.acoustic", "$.visual", "$.frames", "$.motion", "$.samples")
            ):
                # Group on an exact source without exposing file paths or signed URLs.
                recording = hashlib.sha256(json.dumps([r.user, item.uri]).encode()).hexdigest()
            self.db.execute(
                "INSERT INTO segments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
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
                    json.dumps([asdict(link) for link in ctx._citations(f)]),
                    json.dumps(sorted(ctx._origins)),
                    stamp(ctx._earliest),
                    searchable,
                    recording,
                    stamp(start),
                    stamp(end),
                ),
            )

    def _gap(self, lo: str, hi: str) -> None:
        if lo < hi:
            self.db.execute(
                "INSERT OR IGNORE INTO replay_ranges VALUES (?,?,?)", (self.user, lo, hi)
            )

    def _mark_readers(
        self, dirty: dict[tuple[str, str], str], stream: str, end: str, seen: str
    ) -> None:
        """Changes arrive in observation order. The first visit ends the old validity."""
        queue = deque([(stream, end)])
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
                    dirty[reader] = seen
                    queue.append((reader[0], row["finish"]))

    def replace(self, changes: Iterable[tuple[Event | None, Event]]) -> None:
        """Archive displaced projections, then evaluate each reader once per page."""
        page = sorted(changes, key=lambda pair: pair[1].observed_at)
        if not page:
            return
        row = self.db.execute(
            "SELECT frontier FROM projection_clock WHERE user=?", (self.user,)
        ).fetchone()
        frontier = row[0] if row else self.reset_clock()
        # A backdated observation can only invalidate stored history between
        # its own timestamp and the prior frontier. A late event observed now is fine.
        self._gap(stamp(page[0][1].observed_at), frontier)
        dirty: dict[tuple[str, str], str] = {}
        signals = []
        for old, new in page:
            observed = max(frontier, stamp(new.observed_at))
            dirty.setdefault((new.ref.stream, new.ref.source), observed)
            for end in {e.end for e in (old, new) if e and not e.deleted}:
                signals.append((end, observed))
                self._mark_readers(dirty, new.ref.stream, stamp(end), observed)

        todo = []
        for (stream, source), seen in dirty.items():
            key = (self.user, stream, source)
            # A derived segment can change without its own source changing.
            # Archive its whole projection, including links, at that same boundary.
            self.db.execute(
                """INSERT INTO retired_segments SELECT s.*,a.since,?
                   FROM segments s JOIN active_since a USING (user,stream,source)
                   WHERE s.user=? AND s.stream=? AND s.source=? AND a.since<?""",
                (seen, *key, seen),
            )
            self.db.execute(
                "DELETE FROM active_since WHERE user=? AND stream=? AND source=?", key
            )
            self.db.execute("DELETE FROM watches WHERE user=? AND stream=? AND source=?", key)
            self.db.execute("DELETE FROM segments WHERE user=? AND stream=? AND source=?", key)
            current = latest(self.db, *key)
            if current:
                # This reader may also be edited later within the same page.
                self._gap(seen, stamp(current.observed_at))
                if not current.deleted:
                    todo.append((current, seen))

        # A page may combine different observation times. If a later change
        # precedes a reader in event time, its intermediate result is unknown.
        # Every dependency chain has strictly decreasing event end times.
        signals.sort(reverse=True)
        first = stamp(signals[-1][0]) if signals else None
        latest_signal = ""
        for item, seen in sorted(
            todo, key=lambda row: (row[0].end, row[0].ref.stream, row[0].ref.source)
        ):
            self.project(item)
            while signals and signals[-1][0] < item.end:
                latest_signal = max(latest_signal, signals.pop()[1])
            key = self.user, item.ref.stream, item.ref.source
            if (
                seen < latest_signal
                and self.db.execute(
                    "SELECT 1 FROM watches WHERE user=? AND stream=? AND source=? LIMIT 1", key
                ).fetchone()
            ):
                self._gap(seen, latest_signal)
            self.db.execute("INSERT INTO active_since VALUES (?,?,?,?)", (*key, seen))
        if first is not None:
            evolution.project(
                self.db,
                self.user,
                first,
                observed,
                stamp(page[0][1].observed_at),
                self.judge,
            )
        self.db.execute(
            "UPDATE projection_clock SET frontier=? WHERE user=?", (observed, self.user)
        )
