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

from . import assets, evolution, media, processors, retrieval, storage
from .inference import Judge, Model
from .inputs import TYPES, locate, normalize
from .knowledge import KnowledgePage, pages
from .model import (
    Change,
    Conflict,
    Episode,
    Event,
    Link,
    Ref,
    Segment,
    Story,
    Stream,
    Time,
    instant,
    label,
    stamp,
)
from .search import Search

_GAP = evolution.GAP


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
            s.want,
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
        recognizers: Mapping[str, media.Recognizer] | None = None,
        model: Model | None = None,
        pipeline: retrieval.RetrievalPipeline | None = None,
    ):
        if storage.PROCESSING.get():
            raise RuntimeError(
                "cannot access Memory inside a callback. Use Context in processors"
            )
        if similarity is not None and not callable(similarity):
            raise TypeError("similarity must be a callable")
        if pipeline is not None and not isinstance(pipeline, retrieval.RetrievalPipeline):
            raise TypeError("Expected a RetrievalPipeline")
        self._pipeline = pipeline if pipeline is not None else retrieval.RetrievalPipeline()
        self._similarity = similarity
        self._recognizers = dict(recognizers or {})
        self._model = model
        if model is not None:
            self._recognizers.setdefault("caption", model.caption)
        self._bound = user is not None
        self._user = "default" if user is None else label(user)
        self._streams: dict[str, Stream] = {}
        for s in streams:
            if s.name in self._streams:
                raise ValueError("duplicate stream name")
            self._streams[s.name] = s
        self._signature = _signature(self._streams)
        if model is not None:
            self._signature += "/model-1/" + hashlib.sha256(model.version.encode()).hexdigest()
        self._db = storage.connect(str(path))
        self._index = storage.Index(self._db, self._user, self._streams, self._model)
        try:
            self._initialize(rebuild)
        except BaseException:
            self._db.close()
            raise

    @classmethod
    def from_config(
        cls,
        config: Mapping[str, Any] | str,
        path: str | Path = ":memory:",
        *,
        user: str | None = None,
        rebuild: bool = False,
    ) -> Memory:
        """Open a journal from a mapping or JSON string. Storage and user stay local."""
        if isinstance(config, str):
            config = json.loads(config, object_pairs_hook=retrieval._unique_fields)
        if not isinstance(config, Mapping) or set(config) - {"streams", "pipeline"}:
            raise ValueError("Expected a configuration with streams and/or pipeline")
        streams = config.get("streams", ())
        if not isinstance(streams, (list, tuple)):
            raise ValueError("streams must be a list of stream definitions")
        return cls(
            path,
            user=user,
            rebuild=rebuild,
            streams=[Stream.from_config(s) for s in streams],
            pipeline=retrieval.RetrievalPipeline.from_config(config.get("pipeline", {})),
        )

    def to_config(self) -> dict[str, Any]:
        """Return shareable rules and retrieval settings, excluding journal contents."""
        if self._model is not None or self._recognizers or self._similarity is not None:
            raise ValueError("Cannot export models, recognizers or similarity callbacks")
        return {
            "streams": [s.to_config() for s in self._streams.values()],
            "pipeline": self._pipeline.to_config(),
        }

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
            if not self._db.execute(
                "SELECT 1 FROM steps WHERE user=? LIMIT 1", (self._user,)
            ).fetchone():
                clock = self._db.execute(
                    "SELECT frontier FROM projection_clock WHERE user=?", (self._user,)
                ).fetchone()
                frontier = clock[0] if clock else self._index.reset_clock()
                if frontier:
                    evolution.reset(self._db, self._user, frontier, self._index.judge)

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
        scoped._index = storage.Index(self._db, user_id, self._streams, self._model)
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

    def _verify(self, *, write: bool = False) -> None:
        policy = self._policy()
        if (
            not write
            and self._model is None
            and policy
            and policy.startswith(self._signature + "/model-1/")
        ):
            # The stored decisions can be viewed without installing model dependencies.
            return
        if policy != self._signature:
            raise Conflict(
                "stream policies differ. Supply the original streams and model or reopen with rebuild=True"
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
                self._verify(write=write)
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

    def _request(self, stream: str, want: Iterable[str]) -> Iterable[str]:
        policy = self._streams.get(stream)
        return policy.want if policy and not want else want

    def _prepare(
        self, item: Event, inputs: assets.Input, blobs: Mapping[str, bytes] | None = None
    ) -> Event:
        self._validate(item)
        name = item.ref.stream
        policy = self._streams.get(name)
        token = storage.PROCESSING.set(True)
        try:
            result = inputs.project(
                self._db,
                item,
                policy.kind if policy else TYPES.get(name, name),
                self._recognizers,
                blobs,
            )
        finally:
            storage.PROCESSING.reset(token)
        if result is not item:
            self._validate(result)
        return result

    def _matches(self, old: Event, candidate: Event, inputs: assets.Input) -> bool:
        original = assets.Input.load(self._db, old)
        return (
            inputs.digest == original.digest
            and inputs.want == original.want
            and _same(
                replace(candidate, ref=old.ref, observed_at=old.observed_at),
                replace(old, data=original.data),
            )
        )

    def _store(
        self, previous: Event | None, item: Event, inputs: assets.Input, *, reuse: bool = False
    ) -> Ref:
        if reuse and previous is not None:
            projected = replace(item, data=previous.data)
            self._validate(projected)
        else:
            projected = self._prepare(item, inputs)
        if (
            previous
            and self._matches(previous, item, inputs)
            and _same(
                replace(projected, ref=previous.ref, observed_at=previous.observed_at), previous
            )
        ):
            return previous.ref
        storage.append(self._db, projected)
        inputs.save(self._db, projected)
        self._index.replace([(previous, projected)])
        return projected.ref

    def content(
        self, ref: Ref, *, user_id: str | None = None, as_of: Time | None = None
    ) -> bytes:
        """Read the bytes supplied for this exact revision. Never dereference a URI."""
        self = self._scope(user_id)
        self._check_user(ref)
        cutoff = stamp(_now() if as_of is None else as_of)
        with self._transaction():
            row = self._db.execute(
                """SELECT b.payload FROM events e
                JOIN inputs i USING(user,stream,source,version) JOIN blobs b USING(user,digest)
                WHERE e.user=? AND e.stream=? AND e.source=? AND e.version=?
                AND e.observed<=? AND e.finish<=?""",
                (*assets.key(ref), cutoff, cutoff),
            ).fetchone()
            if row is None:
                raise KeyError(ref)
            return row[0]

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
        content: bytes | None = None,
        want: Iterable[str] = (),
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
            inputs = assets.Input.capture(
                self._db, self._user, item.data, content, self._request(stream, want)
            )
            if old:
                self._validate(item)
                if self._matches(old, item, inputs):
                    return old.ref
                raise Conflict("source already exists. Use update with its current ref")
            return self._store(None, item, inputs)

    def ingest(
        self,
        changes: Iterable[Change | Mapping[str, Any]] | Mapping[str, Any] | Change,
        *,
        user_id: str | None = None,
        revision: int | None = None,
        observed_at: Time | None = None,
        blobs: Mapping[str, bytes] | None = None,
    ) -> list[Ref]:
        """Import authorized items, segments or journal changes in one transaction."""
        self = self._scope(user_id)
        page = list(normalize(changes, revision, observed_at, blobs, self._user))
        with self._transaction(write=True):
            now = _now()
            pending: list[tuple[Event | None, Event]] = []
            refs = []
            touched: set[tuple[str, str]] = set()
            for row in page:
                key = row.stream, row.source
                # Validate each revision, even if a later row supersedes it in this page.
                if key in touched or (
                    self._model is not None
                    and pending
                    and pending[-1][1].observed_at
                    != (instant(row.observed_at) if row.observed_at is not None else now)
                ):
                    self._index.replace(pending)
                    pending.clear()
                    touched.clear()
                refs.append(self._import_change(row, now, pending, blobs))
                touched.add(key)
            self._index.replace(pending)
            return refs

    def _import_change(
        self,
        row: Change,
        now: datetime,
        pending: list[tuple[Event | None, Event]],
        blobs: Mapping[str, bytes] | None,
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
        inputs = assets.Input.capture(
            self._db,
            self._user,
            item.data,
            row.content,
            () if row.deleted else self._request(row.stream, row.want),
        )
        if old and self._matches(old, item, inputs):
            ref = old.ref
        elif retry:
            raise Conflict("an imported revision cannot change its content")
        else:
            if old and old.deleted:
                raise Conflict("deleted sources cannot be reused")
            if old and seen < old.observed_at:
                raise ValueError("revision predates the previous observation")
            item = self._prepare(item, inputs, blobs)
            storage.append(self._db, item)
            inputs.save(self._db, item)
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
            prior = assets.Input.load(self._db, old)
            content = changes.pop("content", None)
            fresh = delete or content is not None or changes.get("uri", old.uri) != old.uri
            reuse = not fresh and not {"text", "data", "messages", "want"}.intersection(changes)
            if fresh and "messages" not in changes:
                changes.setdefault("data", {})
                changes.setdefault("text", "")
            original = replace(old, data={} if fresh else prior.data)
            want = changes.pop("want", () if delete else prior.want)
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
                    **original.data,
                    "messages": processors.messages(changes.pop("messages")),
                }
                changes["text"] = ""
            elif "text" in changes and "data" not in changes and "messages" in original.data:
                changes["data"] = {k: v for k, v in original.data.items() if k != "messages"}
            item = replace(
                original,
                deleted=delete,
                observed_at=seen,
                ref=replace(ref, version=ref.version + 1),
                **changes,
            )
            inputs = assets.Input.capture(self._db, self._user, item.data, content, want)
            if not fresh:
                inputs = replace(inputs, digest=prior.digest)
            return self._store(old, item, inputs, reuse=reuse)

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
        if changes.keys() - {
            "messages",
            "at",
            "end",
            "text",
            "topic",
            "uri",
            "data",
            "content",
            "want",
        }:
            raise TypeError(
                "only at, end, text, messages, topic, uri, data, content and want can be changed"
            )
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

    def locate(
        self, segment: Segment, *, user_id: str | None = None, as_of: Time | None = None
    ) -> dict[str, Any]:
        """Resolve a visible hit to its upstream item, block and source coordinates."""
        self = self._scope(user_id)
        cutoff = _now() if as_of is None else as_of
        self.trace(segment, as_of=cutoff, limit=1)
        return locate(self.get(segment.ref, as_of=cutoff), segment)

    @contextmanager
    def _snapshot(self, as_of: Time | None) -> Iterator[tuple[sqlite3.Connection, str]]:
        with self._transaction():
            cutoff = stamp(_now() if as_of is None else as_of)
            with storage.snapshot(
                self._db, self._user, self._streams, cutoff, self._model
            ) as db:
                yield db, cutoff

    def _view(self, db: sqlite3.Connection, cutoff: str):
        judge = Judge(self._model, self._streams, db, self._db, True) if self._model else None
        return evolution.view(db, self._user, cutoff, judge)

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
        states: dict[Link, sqlite3.Row] | None = None,
        pipeline: retrieval.RetrievalPipeline | None = None,
        ranking: str | None = None,
        reranker: retrieval.Reranker | None = None,
    ) -> tuple[list[Segment], bool]:
        _check_limit(limit)
        if not isinstance(query, str):
            raise TypeError("expected a text query")
        order = Search(self._pipeline if pipeline is None else pipeline, ranking, reranker)
        # Give a reranker a chance to change even a one-result page.
        depth = min(1000, max(64, limit * 3)) if order.reorder else limit
        with self._snapshot(as_of) as (db, cutoff):

            def finish(rows: list[Segment], clipped: bool) -> tuple[list[Segment], bool]:
                if order.reorder:
                    clipped |= len(rows) > limit
                    rows = order.order(query, rows)[:limit]
                if states is not None and rows:
                    if any(x is not None for x in (start, end, stream, topic)):
                        states.update(evolution.subset(rows))
                        return rows, clipped
                    with self._view(db, cutoff) as index:
                        states.update(
                            (s.link, evolution.lookup(index, s, cutoff)) for s in rows
                        )
                        # Completing a history after selection could reintroduce
                        # an excluded item or displace a hit chosen by the caller.
                        if (
                            ranked
                            and query
                            and not order.reorder
                            and order.pipeline.candidates is None
                        ):
                            clipped |= evolution.complete(
                                db, index, rows, states, cutoff, limit, query
                            )
                return rows, clipped

            where = "s.user=? AND s.finish<=?"
            params: list[Any] = [self._user, cutoff]
            if start is not None:
                where += " AND s.clip_end>=?"
                params.append(stamp(start))
            if end is not None:
                where += " AND s.clip_start<=?"
                params.append(stamp(end))
            if topic is not None:
                where += " AND s.topic=?"
                params.append(label(topic))
            if stream is not None:
                where += " AND s.stream=?"
                params.append(label(stream))
            if order.pipeline.candidates is not None:
                where = order.restrict(db, query, where, params)
                if not where:
                    return [], False
            if not ranked:
                literal = " AND instr(s.searchable,?)>0" if query else ""
                sql = "SELECT s.* FROM segments s WHERE " + where + literal
                sql += " ORDER BY s.finish DESC,s.stream DESC,s.source DESC,s.part DESC LIMIT ?"
                args = [*params, query.casefold()] if query else params
                result = [storage.segment(row) for row in db.execute(sql, (*args, depth))]
                if (
                    literal_only
                    or result
                    or not query
                    or (len(query.split()) < 2 and len(retrieval.tokens(query)) < 2)
                ):
                    return finish(result, False)
            rows, clipped = retrieval.rank(
                db,
                self._user,
                query,
                where,
                params,
                depth,
                expand=ranked,
                similarity=self._score
                if ranked and self._similarity is not None and order.pipeline.recall == "hybrid"
                else None,
                historical=storage.is_historical(db),
                routes=order.routes,
            )
            return finish([storage.segment(row) for row in rows], clipped)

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
        pipeline: retrieval.RetrievalPipeline | None = None,
        ranking: str | None = None,
        reranker: retrieval.Reranker | None = None,
    ) -> list[Segment]:
        """Prefer literal hits, then direct cues. Higher reranker scores come first."""
        self = self._scope(user_id)
        return self._select(
            query,
            topic,
            stream,
            start,
            end,
            as_of,
            limit,
            literal_only=literal,
            pipeline=pipeline,
            ranking=ranking,
            reranker=reranker,
        )[0]

    def knowledge(
        self,
        query: str = "",
        *,
        library: str | None = None,
        user_id: str | None = None,
        as_of: Time | None = None,
        limit: int | None = None,
    ) -> list[KnowledgePage]:
        """Read explicitly curated documents and visible links at one journal cutoff."""
        self = self._scope(user_id)
        if not isinstance(query, str):
            raise TypeError("query must be a string")
        if library is not None:
            label(library)
        if limit is not None and (type(limit) is not int or limit < 1):
            raise ValueError("limit must be a positive integer")
        cutoff = stamp(_now() if as_of is None else as_of)
        with self._transaction():
            events = storage.visible(self._db, self._user, cutoff, stream="document/doc")
            return pages(events, query, library, limit)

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
        states: dict[Link, sqlite3.Row] = {}
        segments, _ = self._select(
            "",
            topic,
            stream,
            start,
            end,
            as_of,
            limit,
            states=states,
            pipeline=retrieval.RetrievalPipeline(),
        )
        return list(evolution.episodes(segments, states, gap))

    def memories(
        self,
        query: str = "",
        *,
        user_id: str | None = None,
        as_of: Time | None = None,
        limit: int = 20,
    ) -> list[Story]:
        """Read materialized memories with their successive episodes and exact evidence."""
        self = self._scope(user_id)
        _check_limit(limit)
        if not isinstance(query, str):
            raise TypeError("expected a text query")
        with (
            self._snapshot(as_of) as (db, cutoff),
            self._view(db, cutoff) as index,
        ):
            matches = None
            if query:
                rows, _ = retrieval.rank(
                    db,
                    self._user,
                    query,
                    "s.user=? AND s.finish<=?",
                    [self._user, cutoff],
                    min(1000, max(50, limit * 4)),
                    historical=storage.is_historical(db),
                    similarity=self._score if self._similarity is not None else None,
                )
                matches = [storage.segment(r) for r in rows]
            return evolution.memories(db, index, self._user, cutoff, limit, matches, query)

    def visualize(
        self, *, user_id: str | None = None, as_of: Time | None = None, limit: int = 500
    ) -> str:
        """Return a self-contained, private HTML snapshot of the newest visible evidence."""
        from . import viewer

        return viewer.render(viewer.build(self, user_id=user_id, as_of=as_of, limit=limit))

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
        pipeline: retrieval.RetrievalPipeline | None = None,
        ranking: str | None = None,
        reranker: retrieval.Reranker | None = None,
    ) -> Story:
        """Recall related evidence in time order, with a character-bounded overview."""
        self = self._scope(user_id)
        if budget is not None and (type(budget) is not int or budget < 1):
            raise ValueError("budget must be a positive character count")
        states: dict[Link, sqlite3.Row] = {}
        rows, clipped = self._select(
            query,
            topic,
            stream,
            start,
            end,
            as_of,
            limit,
            ranked=True,
            states=states,
            pipeline=pipeline,
            ranking=ranking,
            reranker=reranker,
        )
        overview, short, passages = retrieval.summarize(rows, query, budget or 2000)
        return Story(
            query or topic or "",
            evolution.episodes(rows, states, gap),
            clipped or short,
            overview,
            highlights=tuple(p.link for p in passages),
            passages=passages,
        )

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
