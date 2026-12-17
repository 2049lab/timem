"""Fold observations in event order. An edit replaces a suffix, never a life event."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import timedelta
from typing import Iterable, Iterator

from . import retrieval
from .inference import Judge
from .model import Episode, Interpretation, Link, Ref, Segment, Story, instant, stamp

GAP = timedelta(hours=2)

# A step holds the episode and long-term memory *after* one piece of evidence.
# During replay only the latest step per matching cue is needed from each trail.
SCHEMA = """
CREATE TABLE IF NOT EXISTS steps (
    position INTEGER PRIMARY KEY,
    user TEXT, stream TEXT, source TEXT, part INTEGER, version INTEGER,
    finish TEXT, memory TEXT, episode TEXT, phase TEXT, words TEXT,
    opening TEXT, turning TEXT, latest TEXT, reading TEXT,
    since TEXT, until TEXT, decision TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS by_evidence ON steps(user,stream,source,part,until);
CREATE INDEX IF NOT EXISTS by_memory ON steps(user,memory,until,finish);
CREATE INDEX IF NOT EXISTS by_step_time ON steps(user,until,finish);
CREATE TABLE IF NOT EXISTS anchors(
    user TEXT, token TEXT, step INTEGER, PRIMARY KEY(user,token,step)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS by_step ON anchors(step);
CREATE TABLE IF NOT EXISTS gaps (
    user TEXT, lo TEXT, hi TEXT, PRIMARY KEY(user,hi,lo)
);
"""
_TURN = re.compile(
    r"\b(?:first|finally|changed?|instead|now|switched?|stopped|began|no longer|moved)\b|开始|首次|第一次|改为|改成|终于|不再|已经|取消|搬到|决定",
    re.I,
)
_HEDGE = re.compile(
    r"\b(?:maybe|possibly|uncertain|unconfirmed|might)\b|可能|不确定|疑似|待确认|也许", re.I
)
_TITLE = re.compile(r"《([^》]{1,64})》|「([^」]{1,64})」|“([^”]{1,64})”")
_CODE = re.compile(r"(?=.*[a-z])(?=.*[0-9])[a-z0-9]+$")


def _id(s: Segment) -> str:
    return hashlib.sha256(
        json.dumps([s.ref.user, s.ref.stream, s.ref.source, s.part]).encode()
    ).hexdigest()[:24]


def _features(s: Segment) -> tuple[list[str], str]:
    """Only evidence text, processor links and supplied facts can join accounts."""
    fields = {p.stage: p.text for p in s.points}
    if "name" in fields and "value" in fields:
        key = json.dumps(
            [fields.get(k) for k in ("subject", "name", "unit")], ensure_ascii=False
        )
        return ["=" + key], fields["value"]
    if s.topic is not None:
        return ["#" + s.topic], ""
    if s.status == "pending" or s.locator in (
        "$.acoustic",
        "$.visual",
        "$.frames",
        "$.motion",
        "$.samples",
    ):
        return [], ""
    # Keep a speaker's name out of the general vocabulary of an entire conversation.
    text = re.sub(r"(?m)^[\w .'-]{1,32}[:：]\s+", "", s.text[:1024])
    names = ["@" + m[0][1:-1].casefold() for m in _TITLE.finditer(text)]
    words = [w for w in retrieval.tokens(text) if not w.isdigit()]
    return list(dict.fromkeys(names + words))[:32], ""


def _affinity(words: list[str], old: list[str], text: str, near: bool) -> float:
    shared = set(words).intersection(old)
    if not shared:
        return 0
    if any(t.startswith("@") for t in words) and any(t.startswith("@") for t in old):
        return 4 if any(t.startswith("@") for t in shared) else 0
    if any(k[0] in "=#" or _CODE.fullmatch(k) for k in shared):
        return 3
    # Longer shared phrases and rare identifiers carry more information than one name.
    fraction = len(shared) / min(len(words), len(old))
    # Generic overlap does not outweigh an unmatched identifying code.
    if len(shared) == 2 and not near and any(_CODE.fullmatch(w) for w in words + old):
        return 0
    if len(shared) >= 2 and (near or fraction >= 0.16 or len(shared) >= 3):
        return 1 + fraction
    if len(shared) > 1:
        return 0
    one = next(iter(shared))
    if near and (
        (one.isascii() and len(one) >= 5 and fraction >= 0.16)
        or (not one.isascii() and fraction >= 0.25)
    ):
        return fraction
    if (
        _TURN.search(text)
        and text.casefold().startswith(one)
        and (not one.isascii() or len(one) >= 5)
    ):
        return 0.4
    return 0


def _prior(db: sqlite3.Connection, s: Segment, words: list[str]) -> sqlite3.Row | None:
    user = s.ref.user
    candidates: dict[int, sqlite3.Row] = {}
    for link in () if words and words[0].startswith("=") else s.basis[:4]:
        r = link.ref
        if r.user != user:
            continue
        row = db.execute(
            """SELECT * FROM steps WHERE user=? AND stream=? AND source=? AND
            part=? AND version=? AND until=''""",
            (user, r.stream, r.source, link.part, r.version),
        ).fetchone()
        if row and (not s.topic or "#" + s.topic in json.loads(row["words"])):
            return row
    for w in sorted(words, key=lambda w: not _CODE.fullmatch(w))[:12]:
        for row in db.execute(
            """SELECT a.step,m.* FROM anchors a JOIN steps m ON a.step=m.rowid
            WHERE a.user=? AND a.token=? ORDER BY a.step DESC LIMIT 4""",
            (user, w),
        ):
            candidates[row["step"]] = row
    best = None
    score = (0.0, 0)
    for pos, row in candidates.items():
        weight = _affinity(
            words, json.loads(row["words"]), s.text, s.at - instant(row["finish"]) <= GAP
        )
        if weight and (weight, pos) > score:
            score, best = (weight, pos), row
    return best


def _resolve(
    words: list[str], prior: sqlite3.Row | None, parent: sqlite3.Row | None
) -> sqlite3.Row | None:
    """Protect exact matches and require independent support for a proposed merge."""
    local = set(words).intersection(json.loads(prior["words"])) if prior else set()
    if any(w.startswith("@") or _CODE.fullmatch(w) for w in local):
        return prior
    if parent is not None:
        old = set(json.loads(parent["words"]))
        titles = {t for t in words if t.startswith("@")}
        conflicting = (
            titles and any(t.startswith("@") for t in old) and not titles.intersection(old)
        )
        if not conflicting and any(
            not t.isascii() or len(t) >= 4 for t in old.intersection(words)
        ):
            return parent
    # A single weak cue without model support can be a coincidence.
    return prior if len(local) >= 2 else None


def _write(db: sqlite3.Connection, s: Segment, since: str, judge: Judge | None = None) -> None:
    words, value = _features(s)
    prior = _prior(db, s, words)
    ancillary = s.locator in ("$.acoustic", "$.visual", "$.frames", "$.motion")
    if ancillary and s.part and not s.topic:
        prior = db.execute(
            """SELECT * FROM steps WHERE user=? AND stream=? AND source=?
                             AND part=0 AND until=''""",
            (s.ref.user, s.ref.stream, s.ref.source),
        ).fetchone()
    decision = None
    state = ""
    if judge and not (
        s.topic
        or value
        or s.basis
        or ancillary
        or s.locator == "$.samples"
        or s.status != "ready"
    ):
        result = judge.decide(db, s)
        if result is not None:
            parent, state = result
            prior = _resolve(words, prior, parent)
            link = None
            if parent is not None and prior is not None and parent["memory"] == prior["memory"]:
                link = [parent[k] for k in ("stream", "source", "version", "part")]
            decision = json.dumps([judge.model.version, state, link], ensure_ascii=False)
    anchor = _id(s)
    memory = episode = anchor
    phase = "started"
    quote = s.text.replace("\n", " ")
    line = f"{s.at:%Y-%m-%d}  " + (quote if len(quote) <= 180 else quote[:179] + "…")
    opening = latest = line
    turning = ""
    tentative = s.status != "ready" or state == "uncertain" or _HEDGE.search(s.text)
    if prior:
        memory = prior["memory"]
        head = db.execute(
            """SELECT * FROM steps WHERE user=? AND memory=? AND until=''
            ORDER BY finish DESC,rowid DESC LIMIT 1""",
            (s.ref.user, memory),
        ).fetchone()
        opening, turning = head["opening"], head["turning"]
        if ancillary and head["phase"] != "pending":
            latest = head["latest"]
        changed = (
            value != head["reading"]
            if value
            else state == "changed" or bool(_TURN.search(s.text))
        )
        if value and tentative:
            value = head["reading"]
        same_window = s.at - instant(head["finish"]) <= GAP
        uncertain = head["phase"] in ("pending", "uncertain")
        # A change within a conversation can be part of that same episode.
        split = (value and changed) or (bool(tentative) != uncertain)
        if same_window and not split:
            episode = head["episode"]
            phase = head["phase"]
        else:
            phase = "changed" if changed else "continued"
        if changed and not tentative and not uncertain:
            turning = head["latest"]
    if tentative:
        if not prior:
            value = ""
        if prior and head["phase"] not in ("pending", "uncertain"):
            turning = head["latest"]
        phase = "pending" if s.status == "pending" else "uncertain"
        latest = f"[{phase}] {line}"
        if not prior:
            opening = latest
    r = s.ref
    fields = (
        r.user,
        r.stream,
        r.source,
        s.part,
        r.version,
        stamp(s.end),
        memory,
        episode,
        phase,
        json.dumps(words, ensure_ascii=False),
        opening,
        turning,
        latest,
        value,
    )
    # Preserve one continuous validity interval when replay changed nothing.
    # Still append in event order so anchor recency is independent of arrival.
    if since:
        old = db.execute(
            "SELECT * FROM steps WHERE user=? AND stream=? AND source=? AND part=? AND until=?",
            (*fields[:4], since),
        ).fetchone()
        if old and old[1:-3] == fields and old["decision"] == decision:
            since = old["since"]
            db.execute("DELETE FROM steps WHERE position=?", (old["position"],))
    cur = db.execute(
        """INSERT INTO steps VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'',?)""",
        (*fields, since, decision),
    )
    db.executemany(
        "INSERT INTO anchors VALUES (?,?,?)", [(r.user, w, cur.lastrowid) for w in words[:32]]
    )


def _fold(
    target: sqlite3.Connection,
    rows: Iterable[sqlite3.Row],
    since: str,
    judge: Judge | None = None,
) -> None:
    from .storage import segment

    for row in rows:
        _write(target, segment(row), since, judge)


def project(
    db: sqlite3.Connection,
    user: str,
    start: str,
    seen: str,
    lo: str,
    judge: Judge | None = None,
) -> None:
    """Append in the common case. Repair from the first affected event on an edit."""
    if lo < seen:
        db.execute("INSERT OR IGNORE INTO gaps VALUES(?,?,?)", (user, lo, seen))
    args = user, start
    where = "user=? AND finish>=? AND until=''"
    db.execute(
        f"DELETE FROM anchors WHERE step IN (SELECT rowid FROM steps WHERE {where})", args
    )
    db.execute(f"DELETE FROM steps WHERE {where} AND since=? ", (*args, seen))
    db.execute(f"UPDATE steps SET until=? WHERE {where}", (seen, *args))
    rows = db.execute(
        """SELECT * FROM segments WHERE user=? AND finish>=?
                ORDER BY finish,stream,source,part""",
        args,
    )
    _fold(db, rows, seen, judge)


def reset(db: sqlite3.Connection, user: str, seen: str, judge: Judge | None = None) -> None:
    for table in ("anchors", "steps", "gaps"):
        db.execute(f"DELETE FROM {table} WHERE user=?", (user,))
    project(db, user, "", seen, "", judge)


@contextmanager
def view(
    db: sqlite3.Connection, user: str, cutoff: str, judge: Judge | None = None
) -> Iterator[sqlite3.Connection]:
    # An intermediate observation within one page can lack a persisted prefix.
    # Fold that snapshot only, without changing the active journal or calling recognizers.
    if not db.execute(
        "SELECT 1 FROM gaps WHERE user=? AND lo<=? AND hi>? LIMIT 1", (user, cutoff, cutoff)
    ).fetchone():
        yield db
        return
    with closing(sqlite3.connect(":memory:")) as scratch:
        scratch.row_factory = sqlite3.Row
        scratch.executescript(SCHEMA)
        rows = db.execute(
            """SELECT * FROM segments WHERE user=? AND finish<=?
                         ORDER BY finish,stream,source,part""",
            (user, cutoff),
        )
        _fold(scratch, rows, "", judge)
        yield scratch


def subset(parts: list[Segment]) -> dict[Link, sqlite3.Row]:
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        for s in sorted(parts, key=lambda s: (s.end, s.ref.stream, s.ref.source, s.part)):
            _write(db, s, "")
        return {s.link: lookup(db, s, "") for s in parts}


def complete(
    db: sqlite3.Connection,
    index: sqlite3.Connection,
    rows: list[Segment],
    states: dict[Link, sqlite3.Row],
    cutoff: str,
    limit: int,
) -> None:
    """Reopen the first and newest evidence of a strong lead when room remains."""
    from .storage import segment

    if not rows or len(rows) >= limit or len(rows) > 3:
        return
    head = states[rows[0].link]
    if any(states[s.link]["memory"] != head["memory"] for s in rows[:3]):
        return
    user = rows[0].ref.user
    for direction in ("DESC", "ASC"):
        if direction == "ASC" and head["phase"] != "changed":
            continue
        for step in index.execute(
            f"""SELECT * FROM steps WHERE user=? AND memory=?
               AND finish<=? AND since<=? AND (until='' OR until>?)
               ORDER BY finish {direction},stream {direction},source {direction},part {direction} LIMIT 3""",
            (user, head["memory"], cutoff, cutoff, cutoff),
        ):
            if direction == "DESC" and step["phase"] != "changed":
                continue
            row = db.execute(
                """SELECT * FROM segments WHERE user=? AND stream=? AND source=?
                           AND part=? AND version=?""",
                (user, step["stream"], step["source"], step["part"], step["version"]),
            ).fetchone()
            s = segment(row)
            if s.link not in states:
                states[s.link] = step
                rows.append(s)
                if len(rows) >= limit:
                    return
                break


def lookup(db: sqlite3.Connection, s: Segment, cutoff: str) -> sqlite3.Row:
    r = s.ref
    row = db.execute(
        """SELECT * FROM steps WHERE user=? AND stream=? AND source=? AND part=?
          AND version=? AND since<=? AND (until='' OR until>?)""",
        (r.user, r.stream, r.source, s.part, r.version, cutoff, cutoff),
    ).fetchone()
    if row is None:
        raise RuntimeError("incomplete memory projection")
    return row


def _interpret(s: Segment, row: sqlite3.Row) -> Interpretation | None:
    if not row["decision"]:
        return None
    model, state, link = json.loads(row["decision"])
    prev = Link(Ref(s.ref.user, *link[:3]), link[3]) if link else None
    return Interpretation(model, state, s.link, prev)


def episodes(
    segments: list[Segment],
    states: dict[Link, sqlite3.Row],
    gap: timedelta = GAP,
    *,
    interpret: bool = False,
) -> tuple[Episode, ...]:
    if gap < timedelta(0):
        raise ValueError("gap must be nonnegative")
    groups: dict[str, list[Segment]] = {}
    recent: dict[str, tuple[str, str]] = {}
    for s in sorted(segments, key=lambda s: (s.at, s.end, s.ref.stream, s.ref.source, s.part)):
        row = states[s.link]
        key = row["episode"]
        if gap != GAP:
            # A custom display window changes only the presentation of a memory.
            old = recent.get(row["memory"])
            key = old[0] if old and s.at - instant(old[1]) <= gap else _id(s)
            recent[row["memory"]] = (key, max(old[1] if old else "", row["finish"]))
        groups.setdefault(key, []).append(s)
    return tuple(
        Episode(
            g[0].topic,
            g[0].at,
            max(s.end for s in g),
            tuple(g),
            k,
            states[g[-1].link]["phase"],
            next(
                (
                    _interpret(s, states[s.link])
                    for s in reversed(g)
                    if states[s.link]["decision"]
                ),
                None,
            )
            if interpret
            else None,
        )
        for k, g in groups.items()
    )


def memories(
    db: sqlite3.Connection,
    index: sqlite3.Connection,
    user: str,
    cutoff: str,
    limit: int,
    matches: list[Segment] | None,
) -> list[Story]:
    from .storage import segment

    visible = "user=? AND finish<=? AND since<=? AND (until='' OR until>?)"
    args = (user, cutoff, cutoff, cutoff)
    if matches is None:
        ids = [
            row[0]
            for row in index.execute(
                f"""SELECT memory FROM steps WHERE {visible}
             GROUP BY memory ORDER BY max(finish) DESC,memory LIMIT ?""",
                (*args, limit),
            )
        ]
    else:
        ids = list(dict.fromkeys(lookup(index, s, cutoff)["memory"] for s in matches))[:limit]
    result = []
    for identity in ids:
        steps = list(
            index.execute(
                f"""SELECT * FROM steps WHERE {visible} AND memory=?
                  ORDER BY finish DESC,stream DESC,source DESC,part DESC LIMIT 1001""",
                (*args, identity),
            )
        )
        states = {}
        parts = []
        for step in steps[:1000]:
            row = db.execute(
                """SELECT * FROM segments WHERE user=? AND stream=? AND source=?
                       AND part=? AND version=?""",
                (user, step["stream"], step["source"], step["part"], step["version"]),
            ).fetchone()
            s = segment(row)
            states[s.link] = step
            parts.append(s)
        head = steps[0]
        lines = dict.fromkeys(head[k] for k in ("opening", "turning", "latest") if head[k])
        if len(steps) > 1000:
            # Do not claim an origin that has fallen out of the evidence page.
            lines = dict.fromkeys([head["latest"]])
        result.append(
            Story(
                parts[0].topic or "",
                episodes(parts, states, interpret=len(steps) <= 1000),
                len(steps) > 1000,
                "\n".join(lines),
                identity,
            )
        )
    return result
