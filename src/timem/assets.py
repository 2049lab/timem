"""Immutable media and derived values live beside the journal, within one user's scope."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, replace
from typing import Any, Iterable, Mapping

from . import blocks, media
from .inputs import TYPES
from .model import Event, Ref, label

SCHEMA = """
CREATE TABLE IF NOT EXISTS blobs(
    user TEXT, digest TEXT, payload BLOB NOT NULL, PRIMARY KEY(user,digest)
);
CREATE TABLE IF NOT EXISTS inputs(
    user TEXT, stream TEXT, source TEXT, version INTEGER,
    digest TEXT, upstream TEXT, requested TEXT, PRIMARY KEY(user,stream,source,version)
);
CREATE TABLE IF NOT EXISTS recognition(
    user TEXT, key TEXT, result TEXT, PRIMARY KEY(user,key)
);
"""


def key(r: Ref) -> tuple:
    return r.user, r.stream, r.source, r.version


@dataclass(frozen=True)
class Input:
    data: dict[str, Any]
    digest: str | None = None
    want: tuple[str, ...] = ()

    @classmethod
    def load(cls, db: sqlite3.Connection, event: Event) -> Input:
        row = db.execute(
            "SELECT * FROM inputs WHERE user=? AND stream=? AND source=? AND version=?",
            key(event.ref),
        ).fetchone()
        if not row:
            return cls(event.data)
        return cls(
            json.loads(row["upstream"]), row["digest"], tuple(json.loads(row["requested"]))
        )

    @classmethod
    def capture(
        cls,
        db: sqlite3.Connection,
        user: str,
        data: dict,
        content: bytes | None,
        want: Iterable[str],
    ) -> Input:
        if isinstance(want, str):
            raise TypeError("want must be a sequence of names")
        names = tuple(dict.fromkeys(label(k) for k in want))
        if content is None:
            return cls(data, None, names)
        if not isinstance(content, bytes):
            raise TypeError("expected bytes for content")
        digest = hashlib.sha256(content).hexdigest()
        db.execute("INSERT OR IGNORE INTO blobs VALUES(?,?,?)", (user, digest, content))
        return cls(data, digest, names)

    def save(self, db: sqlite3.Connection, event: Event) -> None:
        if self.digest is not None or self.want or self.data != event.data:
            db.execute(
                "INSERT INTO inputs VALUES(?,?,?,?,?,?,?)",
                (
                    *key(event.ref),
                    self.digest,
                    json.dumps(self.data, allow_nan=False),
                    json.dumps(self.want),
                ),
            )

    def project(
        self,
        db: sqlite3.Connection,
        event: Event,
        kind: str,
        models: Mapping[str, media.Recognizer],
        blobs: Mapping[str, bytes] | None = None,
    ) -> Event:
        typed = event.ref.stream in TYPES and "blocks" in self.data
        if not (
            (typed and blobs)
            or self.digest is not None
            or self.want
            or (kind == "sensor" and (self.data.get("samples") or self.data.get("xyz")))
        ):
            return event
        user = event.ref.user

        def cached(name, run):
            row = db.execute(
                "SELECT result FROM recognition WHERE user=? AND key=?", (user, name)
            ).fetchone()
            if row:
                return json.loads(row[0])
            result = run()
            if result is not None:
                db.execute(
                    "INSERT INTO recognition VALUES(?,?,?)",
                    (user, name, json.dumps(result, allow_nan=False)),
                )
            return result

        if typed:
            return replace(
                event, data=blocks.enrich(self.data, blobs or {}, models, self.want, cached)
            )
        content = None
        if self.digest is not None:
            content = db.execute(
                "SELECT payload FROM blobs WHERE user=? AND digest=?", (user, self.digest)
            ).fetchone()[0]
        data = self.data.copy()
        if event.text:
            data["text"] = event.text
        want = self.want
        if (
            not want
            and content is not None
            and kind == "image"
            and "caption" in models
            and not event.text
        ):
            want = ("caption",)
        result = media.enrich(
            kind, data, content=content, want=want, recognizers=models, cache=cached
        )
        if event.text:
            if "text" in self.data:
                result["text"] = self.data["text"]
            else:
                result.pop("text", None)
        return replace(event, data=result)
