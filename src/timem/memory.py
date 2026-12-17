"""A user-scoped journal with versioned writes and snapshot queries."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import deque
from contextlib import contextmanager
from copy import copy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from itertools import islice
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping
from uuid import uuid4

from . import processors, retrieval, storage
from .model import (
    Change,
    Conflict,
    Episode,
    Event,
    Ref,
    Segment,
    Story,
    Stream,
    Time,
    instant,
    label,
    stamp,
)

_GAP = timedelta(hours=2)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _signature(streams: dict[str, Stream]) -> str:
    specs = [
        (
            s.name,
            s.kind,
            s.processor is not None,
            s.guide,
            s.rules,
            s.read,
            str(s.lookback),
            s.limit,
            s.version,
        )
        for _, s in sorted(streams.items())
    ]
    return hashlib.sha256(json.dumps(specs).encode()).hexdigest()


def _same(a: Event, b: Event) -> bool:
    # Python considers True, 1 and 1.0 equal. They are distinct JSON inputs.
    return a == b and json.dumps(a.data, sort_keys=True) == json.dumps(b.data, sort_keys=True)


def _check_limit(limit: int) -> None:
    if not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("limit must be 1..1000")


def _episodes(segments: list[Segment], gap: timedelta) -> tuple[Episode, ...]:
    if gap < timedelta(0):
        raise ValueError("gap must be nonnegative")
    groups: list[list[Segment]] = []
    active: dict[object, tuple[datetime, list[Segment]]] = {}
    for s in sorted(segments, key=lambda s: (s.at, s.end, s.ref.stream, s.ref.source, s.part)):
        key: object = s.topic if s.topic is not None else s.link
        if s.topic is None:
            # Only examine recent unlabelled neighbours. Proximity alone is insufficient.
            for candidate in islice(reversed(active), 32):
                end, parts = active[candidate]
                if (
                    parts[0].topic is None
                    and s.at - end <= gap
                    and retrieval.related(parts[-1], s)
                ):
                    key = candidate
                    break
        if key not in active or s.at - active[key][0] > gap:
            groups.append([s])
            active[key] = s.end, groups[-1]
        else:
            end, parts = active.pop(key)
            parts.append(s)
            active[key] = max(end, s.end), parts
    return tuple(Episode(g[0].topic, g[0].at, max(s.end for s in g), tuple(g)) for g in groups)


class Memory:
    """Bind a SQLite database to one user and one set of processor definitions."""

    def __init__(
        self,
        path: str | Path = ":memory:",
        *,
        user: str | None = None,
        streams: Iterable[Stream] = (),
        rebuild: bool = False,
        similarity: retrieval.Similarity | None = None,
    ):
        if storage.PROCESSING.get():
            raise RuntimeError(
                "cannot access Memory inside a callback. Use Context in processors"
            )
        if similarity is not None and not callable(similarity):
            raise TypeError("similarity must be a callable")
        self._similarity = similarity
        self._bound = user is not None
        self._user = "default" if user is None else label(user)
        self._streams: dict[str, Stream] = {}
        for s in streams:
            if s.name in self._streams:
                raise ValueError("duplicate stream name")
            self._streams[s.name] = s
        self._signature = _signature(self._streams)
        self._db = storage.connect(str(path))
        self._index = storage.Index(self._db, self._user, self._streams)
        try:
            self._initialize(rebuild)
        except BaseException:
            self._db.close()
            raise

    def _initialize(self, rebuild: bool) -> None:
        with self._transaction(write=True, initializing=True):
            if rebuild or self._policy() is None:
                self._db.execute(
                    "INSERT OR REPLACE INTO policies VALUES (?,?)",
                    (self._user, self._signature),
                )
                self._index.rebuild()
            self._verify()
            retrieval.migrate(self._db, self._user)

    def _scope(self, user_id: str | None) -> Memory:
        """Select a tenant for one call without mutating the shared handle."""
        if user_id is None or label(user_id) == self._user:
            return self
        if self._bound:
            raise PermissionError("memory is bound to another user")
        if storage.PROCESSING.get():
            raise RuntimeError("use Context.history or Context.recall inside processors")
        scoped = copy(self)
        scoped._user = user_id
        scoped._bound = True
        scoped._index = storage.Index(self._db, user_id, self._streams)
        if not retrieval.indexed(self._db, user_id):
            scoped._initialize(False)
        return scoped

    def __enter__(self) -> Memory:
        return self

    def __exit__(self, *args) -> None:
        self.close()

    def close(self) -> None:
        if storage.PROCESSING.get():
            raise RuntimeError("cannot close memory inside a callback")
        self._db.close()

    def _policy(self) -> str | None:
        row = self._db.execute(
            "SELECT signature FROM policies WHERE user=?", (self._user,)
        ).fetchone()
        return row[0] if row else None

    def _verify(self) -> None:
        if self._policy() != self._signature:
            raise Conflict(
                "stream policies differ. Supply the original streams or reopen with rebuild=True"
            )

    @contextmanager
    def _transaction(self, *, write=False, initializing=False) -> Iterator[None]:
        if storage.PROCESSING.get():
            raise RuntimeError(
                "cannot access Memory inside a callback. Use Context in processors"
            )
        self._db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            if not initializing:
                self._verify()
            yield
            self._db.commit()
        except BaseException:
            self._db.rollback()
            raise

    @staticmethod
    def _validate(item: Event) -> None:
        if item.end < item.at:
            raise ValueError("end precedes start")
        if item.topic is not None:
            label(item.topic)
        if not isinstance(item.text, str) or (
            item.uri is not None and not isinstance(item.uri, str)
        ):
            raise TypeError("expected string text and optional string uri")
        if (
            not isinstance(item.data, dict)
            or json.loads(json.dumps(item.data, allow_nan=False)) != item.data
        ):
            raise TypeError("data must be a JSON object with string keys")

    def _store(self, previous: Event | None, item: Event) -> Ref:
        self._validate(item)
        storage.append(self._db, item)
        self._index.replace([(previous, item)])
        return item.ref

    def add(
        self,
        text: str | list[Any] | dict[str, Any] = "",
        *,
        messages: list[Any] | dict[str, Any] | None = None,
        user_id: str | None = None,
        stream: str | None = None,
        source: str | None = None,
        at: Time | None = None,
        end: Time | None = None,
        observed_at: Time | None = None,
        topic: str | None = None,
        uri: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> Ref:
        """Append a source. An exact retry of the current content returns its existing ref."""
        self = self._scope(user_id)
        if messages is not None:
            if text != "":
                raise ValueError("pass text or messages once")
            text = messages
        if data is not None and not isinstance(data, dict):
            raise TypeError("data must be a JSON object")
        if messages is not None or not isinstance(text, str):
            if data is not None and "messages" in data:
                raise ValueError("duplicate messages")
            data = {**(data or {}), "messages": processors.messages(text)}
            text = ""
            if stream is None:
                stream = "chat"
        stream = "notes" if stream is None else label(stream)
        source = label(source) if source is not None else uuid4().hex
        with self._transaction(write=True):
            old = storage.latest(self._db, self._user, stream, source)
            seen = instant(observed_at) if observed_at is not None else _now()
            start = instant(at) if at is not None else (old.at if old else seen)
            finish = instant(end) if end is not None else start
            item = Event(
                Ref(self._user, stream, source, 1),
                start,
                finish,
                seen,
                text,
                topic,
                uri,
                {} if data is None else data,
            )
            if old:
                if _same(replace(item, ref=old.ref, observed_at=old.observed_at), old):
                    return old.ref
                raise Conflict("source already exists. Use update with its current ref")
            return self._store(None, item)

    def ingest(
        self, changes: Iterable[Change | Mapping[str, Any]], *, user_id: str | None = None
    ) -> list[Ref]:
        """Atomically import a page of full snapshots. Each retry returns its original ref."""
        self = self._scope(user_id)
        page = [row if isinstance(row, Change) else Change(**row) for row in changes]
        with self._transaction(write=True):
            now = _now()
            pending: list[tuple[Event | None, Event]] = []
            refs = []
            touched: set[tuple[str, str]] = set()
            for row in page:
                key = row.stream, row.source
                # Validate each revision, even if a later row supersedes it in this page.
                if key in touched:
                    self._index.replace(pending)
                    pending.clear()
                    touched.clear()
                refs.append(self._import_change(row, now, pending))
                touched.add(key)
            self._index.replace(pending)
            return refs

    def _import_change(
        self, row: Change, now: datetime, pending: list[tuple[Event | None, Event]]
    ) -> Ref:
        key = self._user, row.stream, row.source
        last = self._db.execute(
            """SELECT revision,version FROM receipts WHERE user=? AND stream=? AND source=?
               ORDER BY revision DESC LIMIT 1""",
            key,
        ).fetchone()
        old: Event | None
        retry = last is not None and row.revision <= last["revision"]
        if retry:
            saved = self._db.execute(
                """SELECT e.* FROM events e JOIN receipts r USING (user,stream,source,version)
                   WHERE r.user=? AND r.stream=? AND r.source=? AND r.revision=?""",
                (*key, row.revision),
            ).fetchone()
            if not saved:
                raise Conflict("unseen revision precedes a newer imported revision")
            old = storage.event(saved)
        else:
            old = storage.latest(self._db, *key)
            if old and (last is None or last["version"] != old.ref.version):
                raise Conflict("source has local edits outside this feed")

        seen = instant(row.observed_at) if row.observed_at is not None else now
        if row.deleted:
            start, finish = (old.at, old.end) if old else (seen, seen)
        else:
            assert row.at is not None
            start = instant(row.at)
            finish = instant(row.end) if row.end is not None else start
        item = Event(
            Ref(*key, old.ref.version + 1 if old else 1),
            start,
            finish,
            seen,
            row.text,
            row.topic,
            row.uri,
            {} if row.data is None else row.data,
            row.deleted,
        )
        self._validate(item)
        if old and _same(replace(item, ref=old.ref, observed_at=old.observed_at), old):
            ref = old.ref
        elif retry:
            raise Conflict("an imported revision cannot change its content")
        else:
            if old and old.deleted:
                raise Conflict("deleted sources cannot be reused")
            if old and seen < old.observed_at:
                raise ValueError("revision predates the previous observation")
            storage.append(self._db, item)
            pending.append((old, item))
            ref = item.ref
        if not retry:
            self._db.execute(
                "INSERT INTO receipts VALUES (?,?,?,?,?)", (*key, row.revision, ref.version)
            )
        return ref

    def _check_user(self, ref: Ref) -> None:
        if ref.user != self._user:
            raise PermissionError("reference belongs to another user")

    def _revise(self, ref: Ref, observed_at: Time | None, delete: bool, changes: dict) -> Ref:
        self._check_user(ref)
        with self._transaction(write=True):
            old = storage.latest(self._db, ref.user, ref.stream, ref.source)
            if not old or old.ref != ref or old.deleted:
                raise Conflict("missing, deleted or stale source")
            seen = instant(observed_at) if observed_at is not None else _now()
            if seen < old.observed_at:
                raise ValueError("revision predates the previous observation")
            if "at" in changes:
                changes["at"] = instant(changes["at"])
                if "end" not in changes:
                    changes["end"] = changes["at"] + (old.end - old.at)
            if "end" in changes:
                changes["end"] = instant(changes["end"])
            if "messages" in changes:
                if "text" in changes or "data" in changes:
                    raise ValueError("change messages separately from text and data")
                changes["data"] = {
                    **old.data,
                    "messages": processors.messages(changes.pop("messages")),
                }
                changes["text"] = ""
            elif "text" in changes and "data" not in changes and "messages" in old.data:
                changes["data"] = {k: v for k, v in old.data.items() if k != "messages"}
            item = replace(old, deleted=delete, **changes)
            if _same(item, old):
                return ref
            return self._store(
                old, replace(item, ref=replace(ref, version=ref.version + 1), observed_at=seen)
            )

    def update(
        self,
        ref: Ref,
        *,
        user_id: str | None = None,
        observed_at: Time | None = None,
        **changes: Any,
    ) -> Ref:
        """Replace selected fields. Moving only 'at' keeps the previous duration."""
        self = self._scope(user_id)
        if changes.keys() - {"messages", "at", "end", "text", "topic", "uri", "data"}:
            raise TypeError("only at, end, text, messages, topic, uri and data can be changed")
        return self._revise(ref, observed_at, False, changes)

    def delete(
        self, ref: Ref, *, user_id: str | None = None, observed_at: Time | None = None
    ) -> Ref:
        """Append a tombstone. Prior revisions remain in the journal."""
        self = self._scope(user_id)
        return self._revise(
            ref, observed_at, True, dict(text="", topic=None, uri=None, data={})
        )

    def versions(
        self, ref: Ref, *, user_id: str | None = None, as_of: Time | None = None
    ) -> list[Event]:
        """Read the audit history of this source up to both time cutoffs."""
        self = self._scope(user_id)
        self._check_user(ref)
        cutoff = stamp(_now() if as_of is None else as_of)
        with self._transaction():
            rows = self._db.execute(
                """SELECT * FROM events WHERE user=? AND stream=? AND source=?
                AND observed<=? AND finish<=? ORDER BY version""",
                (ref.user, ref.stream, ref.source, cutoff, cutoff),
            )
            return [storage.event(row) for row in rows]

    def get(self, ref: Ref, *, user_id: str | None = None, as_of: Time | None = None) -> Event:
        """Resolve an exact journal revision, including superseded ones."""
        self = self._scope(user_id)
        self._check_user(ref)
        cutoff = stamp(_now() if as_of is None else as_of)
        with self._transaction():
            row = self._db.execute(
                """SELECT * FROM events WHERE user=? AND stream=? AND source=?
                AND version=? AND observed<=? AND finish<=?""",
                (ref.user, ref.stream, ref.source, ref.version, cutoff, cutoff),
            ).fetchone()
            if not row:
                raise KeyError(ref)
            return storage.event(row)

    @contextmanager
    def _snapshot(self, as_of: Time | None) -> Iterator[tuple[sqlite3.Connection, str]]:
        with self._transaction():
            cutoff = stamp(_now() if as_of is None else as_of)
            with storage.snapshot(self._db, self._user, self._streams, cutoff) as db:
                yield db, cutoff

    def _score(self, query: str, texts: tuple[str, ...]) -> list[float | None]:
        """Keep the guard active through evaluation of lazy callbacks."""
        assert self._similarity is not None
        token = storage.PROCESSING.set(True)
        try:
            return list(islice(self._similarity(query, texts), len(texts) + 1))
        finally:
            storage.PROCESSING.reset(token)

    def _select(
        self,
        query: str,
        topic: str | None,
        stream: str | None,
        start: Time | None,
        end: Time | None,
        as_of: Time | None,
        limit: int,
        ranked: bool = False,
        literal_only: bool = False,
    ) -> tuple[list[Segment], bool]:
        _check_limit(limit)
        if not isinstance(query, str):
            raise TypeError("expected a text query")
        with self._snapshot(as_of) as (db, cutoff):
            where = "s.user=? AND s.finish<=?"
            params = [self._user, cutoff]
            if start is not None:
                where += " AND s.finish>=?"
                params.append(stamp(start))
            if end is not None:
                where += " AND s.at<=?"
                params.append(stamp(end))
            if topic is not None:
                where += " AND s.topic=?"
                params.append(label(topic))
            if stream is not None:
                where += " AND s.stream=?"
                params.append(label(stream))
            if not ranked:
                literal = " AND instr(s.searchable,?)>0" if query else ""
                sql = "SELECT s.* FROM segments s WHERE " + where + literal
                sql += " ORDER BY s.finish DESC,s.stream DESC,s.source DESC,s.part DESC LIMIT ?"
                args = [*params, query.casefold()] if query else params
                result = [storage.segment(row) for row in db.execute(sql, (*args, limit))]
                if (
                    literal_only
                    or result
                    or not query
                    or (len(query.split()) < 2 and len(retrieval.tokens(query)) < 2)
                ):
                    return result, False
            rows, clipped = retrieval.rank(
                db,
                self._user,
                query,
                where,
                params,
                limit,
                expand=ranked,
                similarity=self._score if ranked and self._similarity is not None else None,
                historical=storage.is_historical(db),
            )
            return [storage.segment(row) for row in rows], clipped

    def search(
        self,
        query: str = "",
        *,
        user_id: str | None = None,
        topic: str | None = None,
        stream: str | None = None,
        start: Time | None = None,
        end: Time | None = None,
        as_of: Time | None = None,
        limit: int = 20,
        literal: bool = False,
    ) -> list[Segment]:
        """Prefer literal hits. For a multi-term question, fall back to direct cue matches."""
        self = self._scope(user_id)
        return self._select(
            query, topic, stream, start, end, as_of, limit, literal_only=literal
        )[0]

    def timeline(
        self,
        *,
        user_id: str | None = None,
        start: Time | None = None,
        end: Time | None = None,
        topic: str | None = None,
        stream: str | None = None,
        as_of: Time | None = None,
        limit: int = 100,
        gap: timedelta = _GAP,
    ) -> list[Episode]:
        """Group the latest 'limit' matching segments, then return episodes oldest first."""
        self = self._scope(user_id)
        segments = self.search(
            topic=topic, stream=stream, start=start, end=end, as_of=as_of, limit=limit
        )
        return list(_episodes(segments, gap))

    def recall(
        self,
        query: str = "",
        *,
        user_id: str | None = None,
        topic: str | None = None,
        stream: str | None = None,
        as_of: Time | None = None,
        start: Time | None = None,
        end: Time | None = None,
        limit: int = 50,
        gap: timedelta = _GAP,
        budget: int | None = None,
    ) -> Story:
        """Recall related evidence in time order, with a character-bounded overview."""
        self = self._scope(user_id)
        if budget is not None and (type(budget) is not int or budget < 1):
            raise ValueError("budget must be a positive character count")
        rows, clipped = self._select(
            query, topic, stream, start, end, as_of, limit, ranked=True
        )
        overview, short = retrieval.summarize(rows, query, budget or 2000)
        return Story(query or topic or "", _episodes(rows, gap), clipped or short, overview)

    def trace(
        self,
        segment: Segment,
        *,
        user_id: str | None = None,
        as_of: Time | None = None,
        limit: int = 20,
    ) -> list[Segment]:
        """Follow processor reads breadth-first within the same snapshot, including the root."""
        self = self._scope(user_id)
        self._check_user(segment.ref)
        _check_limit(limit)
        with self._snapshot(as_of) as (db, cutoff):
            queue = deque([segment.link])
            seen = {segment.link}
            result: list[Segment] = []
            while queue and len(result) < limit:
                link = queue.popleft()
                r = link.ref
                self._check_user(r)
                row = db.execute(
                    """SELECT * FROM segments WHERE user=? AND stream=? AND source=?
                   AND version=? AND part=? AND finish<=?""",
                    (r.user, r.stream, r.source, r.version, link.part, cutoff),
                ).fetchone()
                if not row:
                    raise KeyError(link)
                current = storage.segment(row)
                if not result and current != segment:
                    raise Conflict("segment changed. Read it again in the same snapshot")
                result.append(current)
                for parent in current.basis:
                    if parent not in seen:
                        seen.add(parent)
                        queue.append(parent)
            return result
