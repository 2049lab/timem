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
from .inputs import REFERENCES
from .model import Episode, Interpretation, Link, Ref, Segment, Story, instant, stamp

GAP = timedelta(hours=2)

# A step holds the episode and long-term memory *after* one piece of evidence.
# During replay only the latest step per matching cue is needed from each trail.
SCHEMA = """
CREATE TABLE IF NOT EXISTS steps (
    position INTEGER PRIMARY KEY,
    user TEXT, stream TEXT, source TEXT, part INTEGER, version INTEGER,
    finish TEXT, memory TEXT, episode TEXT, phase TEXT, words TEXT,
    trail TEXT, reading TEXT,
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
_CODE = retrieval.CODE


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
    # A direct address is a reply cue within one conversation, not a project ID.
    speaker = retrieval._speaker(s.text)
    if speaker and speaker not in ("user", "assistant", "tool", "system"):
        names.append("~" + speaker)
        recipient = re.match(r"@?([\w.-]{2,32})[,：:]|@(\w+)", text.strip())
        if recipient:
            names.append(">" + (recipient[1] or recipient[2]).casefold())
            text = text.strip()[recipient.end() :]

    # Multiword proper names give one cue, not independent votes for every
    # part of a person's or place's name.
    def phrase(match):
        names.append(":" + match[0].casefold())
        return " "

    text = re.sub(r"\b[A-Z][a-z]+(?: [A-Z][a-z]+)+\b", phrase, text)
    words = [w for w in retrieval.tokens(text) if not w.isdigit()]
    return list(dict.fromkeys(names + words))[:32], ""


def _conflict(words, old):
    for marker in ("@", "#", "="):
        a = {w for w in words if w.startswith(marker)}
        b = {w for w in old if w.startswith(marker)}
        if a and b and not a.intersection(b):
            return True
    # A shared title, a direct reply or a quoted phrase cannot override distinct IDs.
    codes = {w for w in words if _CODE.fullmatch(w)}
    if not codes:
        return False
    previous = {w for w in old if _CODE.fullmatch(w)}
    return bool(previous and codes.isdisjoint(previous))


def _affinity(words, old, text, gap, same_stream):
    if _conflict(words, old):
        return 0
    shared = set(words).intersection(old)
    if any(k[0] in "=#@" or _CODE.fullmatch(k) for k in shared):
        return 4
    if same_stream and timedelta(0) <= gap <= timedelta(minutes=5):
        # Direct reply and response to a direct address.
        if any(("~" + w[1:]) in old for w in words if w.startswith(">")) or any(
            (">" + w[1:]) in old for w in words if w.startswith("~")
        ):
            return 3
    a = [w for w in words if w[0] not in "~>"]
    b = [w for w in old if w[0] not in "~>"]
    shared = set(a).intersection(b)
    if not shared:
        return 0
    fraction = len(shared) / min(len(a), len(b))
    density = 2 * len(shared) / (len(a) + len(b))
    if any(t.startswith("~") for t in words) and any(t.startswith("~") for t in old):
        if len(shared) < 2 or density < 0.3:
            return 0
    if len(shared) >= 2 and all(not t.isascii() for t in shared):
        # Overlapping character pairs from a single short word count once.
        if (
            len(shared) == 2
            and density < 0.35
            and any(x != y and x[-1] == y[0] for x in shared for y in shared)
        ):
            return 0
    if len(shared) == 1:
        term = next(iter(shared))
        if (
            _TURN.search(text)
            and text.casefold().startswith(term.lstrip(":"))
            and len(term) >= 5
        ):
            return 0.4
        if term.startswith(":"):
            return 0
        if (
            gap <= GAP
            and fraction >= 0.16
            and (
                (term.isascii() and len(term) >= 5) or (not term.isascii() and fraction >= 0.25)
            )
        ):
            return fraction
        return 0
    if len(shared) == 2 and gap > GAP and any(_CODE.fullmatch(w) for w in a + b):
        return 0
    if density < 0.16 and len(shared) < 3 and gap > GAP:
        return 0
    return 1 + density + fraction / 2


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
    probes = [("~" if w[0] == ">" else ">") + w[1:] if w[0] in "~>" else w for w in words]
    # A partial sample can hide a second plausible history. Read one extra
    # anchor to detect overflow without changing the direct-match candidates.
    complete = len(probes) <= 12
    for w in sorted(probes, key=lambda w: not _CODE.fullmatch(w))[:12]:
        rows = db.execute(
            """SELECT a.step,m.* FROM anchors a JOIN steps m ON a.step=m.rowid
            WHERE a.user=? AND a.token=? ORDER BY a.step DESC LIMIT 5""",
            (user, w),
        ).fetchall()
        if len(rows) > 4 and w[0] not in "~>":
            complete = False
        for row in rows[:4]:
            candidates[row["step"]] = row
    best = None
    score = (0.0, 0)
    histories: dict[str, list[sqlite3.Row]] = {}
    for pos, row in candidates.items():
        if row["phase"] not in ("pending", "uncertain", "reference"):
            histories.setdefault(row["memory"], []).append(row)
        old = json.loads(row["words"])
        weight = _affinity(
            words,
            old,
            s.text,
            s.at - instant(row["finish"]),
            row["stream"] == s.ref.stream,
        )
        if (s.ref.stream in REFERENCES) != (row["stream"] in REFERENCES):
            # A single nearby noun cannot turn a reference into evidence of
            # a personal event. Explicit identifiers must agree on both sides.
            if weight < 1:
                continue
            if weight < 4 and any(_CODE.fullmatch(t) for t in words + old):
                continue
        if weight and (weight, pos) > score:
            score, best = (weight, pos), row
    if best is not None or not words or not complete:
        return best
    return _joint(words, histories)


def _joint(words, histories):
    """Two independent sources can identify a history when neither does alone."""
    # Never use this fallback to infer an explicit identity or to turn a
    # speaker, reply address or measurement into a subject.
    if any(w[0] in "#=@" or _CODE.fullmatch(w) for w in words):
        return None
    wanted = {w for w in words if w[0] not in "~>"}
    match = None
    for rows in histories.values():
        if len(rows) < 2:
            continue
        evidence: dict[tuple, set[str]] = {}
        for row in rows:
            cues = wanted.intersection(json.loads(row["words"]))
            evidence.setdefault((row["stream"], row["source"]), set()).update(cues)
        shared = set().union(*evidence.values())
        if len(shared) < 2 or 2 * len(shared) < len(wanted) or shared in evidence.values():
            continue
        # Overlapping character pairs of a single word are one clue.
        if len(shared) == 2 and all(not w.isascii() for w in shared):
            a, b = shared
            if a[-1] == b[0] or b[-1] == a[0]:
                continue
        if match is not None:
            return None
        match = max(rows, key=lambda row: row["step"])
    return match


def _resolve(words, prior, parent, grounded):
    """Trust stable identifiers. A rejected weak guess cannot silently merge stories."""
    local = set(words).intersection(json.loads(prior["words"])) if prior else set()
    if any(w.startswith("@") or _CODE.fullmatch(w) for w in local):
        return prior
    if parent is None:
        return None
    old = json.loads(parent["words"])
    if _conflict(words, old):
        return None
    shared = set(old).intersection(words)
    if grounded or any(w[0] not in "~>" and (not w.isascii() or len(w) >= 4) for w in shared):
        return parent
    return None


def _address(s: Segment) -> list:
    return [s.ref.stream, s.ref.source, s.ref.version, s.part]


def _compact(head, s: Segment, importance: int) -> str:
    """Carry recent detail and progressively coarser witnesses of each kind."""
    trail = json.loads(head["trail"]) if head else []
    trail.append([*_address(s), stamp(s.end), importance, 1])
    supported = max((i for i, item in enumerate(trail) if item[5] >= 0), default=0)
    change = max((i for i, item in enumerate(trail) if item[5] == 2), default=0)
    # An exponential histogram per kind. Keep one recent block at a scale
    # while its two older peers roll up. Never blend text or source identities.
    levels: dict[tuple[int, int], list[int]] = {}
    removed = set()
    for i in range(1, len(trail) - 2):
        if i in (supported, change):
            continue
        kind = trail[i][5]
        size = trail[i][6] if len(trail[i]) > 6 else 1
        while True:
            bucket = levels.setdefault((kind, size), [])
            bucket.append(i)
            if len(bucket) < 3:
                break
            older, newer, recent = bucket
            bucket[:] = [recent]
            removed.add(older)
            size *= 2
            trail[newer][6:] = [size]
            i = newer
    return json.dumps(
        [v for i, v in enumerate(trail) if i not in removed],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _evidence(db, user, address):
    from .storage import segment

    row = db.execute(
        """SELECT * FROM segments WHERE user=? AND stream=? AND source=?
              AND version=? AND part=?""",
        (user, *address[:4]),
    ).fetchone()
    if row is None:
        raise RuntimeError("incomplete evidence in memory snapshot")
    return segment(row)


def _write(db: sqlite3.Connection, s: Segment, since: str, judge: Judge | None = None) -> None:
    words, value = _features(s)
    prior = _prior(db, s, words)
    reference = s.ref.stream in REFERENCES
    ancillary = s.locator in ("$.acoustic", "$.visual", "$.frames", "$.motion")
    # Whole-source measurements have no unique parent turn. They remain
    # searchable without replacing speech or confirming a tentative report.
    if ancillary:
        words, prior = [], None
    decision = None
    state = ""
    if judge and not (
        s.topic
        or value
        or s.basis
        or ancillary
        or reference
        or s.locator == "$.samples"
        or s.status != "ready"
    ):
        result = judge.decide(db, s)
        if result is not None:
            parent, state, grounded = result
            prior = _resolve(words, prior, parent, grounded)
            if state in ("same", "continued") and (
                not prior or not parent or parent["memory"] != prior["memory"]
            ):
                state = "ongoing"
            link = None
            if parent is not None and prior is not None and parent["memory"] == prior["memory"]:
                link = [parent[k] for k in ("stream", "source", "version", "part")]
            decision = json.dumps([judge.model.version, state, link], ensure_ascii=False)
    anchor = _id(s)
    memory = episode = anchor
    phase = "started"
    head = None
    changed = False
    tentative = s.status != "ready" or state == "uncertain" or _HEDGE.search(s.text)
    if prior:
        memory = prior["memory"]
        head = db.execute(
            """SELECT * FROM steps WHERE user=? AND memory=? AND until=''
            ORDER BY finish DESC,rowid DESC LIMIT 1""",
            (s.ref.user, memory),
        ).fetchone()
        changed = (
            value != head["reading"]
            if value
            else state == "changed" or bool(_TURN.search(s.text))
        )
        if value and tentative:
            value = head["reading"]
        same_window = s.at - instant(head["finish"]) <= GAP
        # Later evidence can continue the same experience within this episode.
        # Only an explicit same-occurrence judgment extends the local window.
        if state == "same":
            same_window = True
        uncertain = head["phase"] in ("pending", "uncertain")
        # A change within a conversation can be part of that same episode.
        split = (value and changed) or (bool(tentative) != uncertain)
        if same_window and not split and reference == (head["phase"] == "reference"):
            episode = head["episode"]
            phase = head["phase"]
        else:
            phase = "changed" if changed else "continued"
    if tentative:
        if not prior:
            value = ""
        phase = "pending" if s.status == "pending" else "uncertain"
    elif reference:
        phase = "reference"
    weight = -1 if tentative or reference else 2 if changed else int(episode == anchor)
    trail = _compact(head, s, weight)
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
        trail,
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
        """INSERT INTO steps VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,'',?)""",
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
    query: str,
) -> bool:
    """Follow a strong lead into its compact history. Never relay a reopened link."""
    if not rows or limit == 1:
        return False
    user = rows[0].ref.user
    leader = states[rows[0].link]["memory"]
    if any(states[s.link]["memory"] != leader for s in rows[:3]):
        return False
    head = index.execute(
        """SELECT trail FROM steps WHERE user=? AND memory=? AND finish<=?
           AND since<=? AND (until='' OR until>?)
           ORDER BY finish DESC,stream DESC,source DESC,part DESC LIMIT 1""",
        (user, leader, cutoff, cutoff, cutoff),
    ).fetchone()
    trail = json.loads(head[0])
    changes = [item for item in trail if item[5] == 2]
    # A direct identifier can name the whole history. Its latest outcome may
    # have no reason to repeat that identifier, even if no value changed.
    requested = {t for t in retrieval.tokens(query) if _CODE.fullmatch(t)}
    if not changes and not requested.intersection(json.loads(states[rows[0].link]["words"])):
        return False
    # Retain the most recent confirmed state even after a pending measurement.
    supported = next((item for item in reversed(trail) if item[5] >= 0), None)
    if supported is None:
        return False
    addresses = [_address(row) for row in rows]
    # A change is meaningful relative to the state on either side of it.
    candidates = [supported]
    if any(mark[:4] in addresses for mark in changes):
        candidates.append(trail[0])
    displaced = False
    for item in candidates:
        if item[:4] in addresses:
            continue
        s = _evidence(db, user, item)
        state = lookup(index, s, cutoff)
        if requested and _conflict(requested, json.loads(state["words"])):
            continue
        if len(rows) >= limit:
            # Preserve the strongest lead. Only replace a redundant tail when
            # every selected piece belongs to this one history.
            if displaced or any(states[r.link]["memory"] != leader for r in rows):
                break
            states.pop(rows.pop().link)
            displaced = True
        states[s.link] = state
        rows.append(s)
    return displaced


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


def _aligned(segments: list[Segment]) -> dict[Link, str]:
    """Align tracks for display only, without merging their long-term histories."""
    intervals: dict[tuple, list[Segment]] = {}
    points = []
    for part in segments:
        if not part.recording or part.status != "ready":
            continue
        if part.interval[1] == part.interval[0]:
            points.append(part)
        else:
            intervals.setdefault((part.recording, part.topic), []).append(part)
    aligned = {}
    for point in points:
        spans = intervals.get((point.recording, point.topic), ())
        match = min(
            (
                s
                for s in spans
                if s.ref.stream != point.ref.stream
                and s.interval[0] <= point.interval[0] < s.interval[1]
            ),
            key=lambda s: (
                s.interval[1],
                -s.interval[0].timestamp(),
                s.ref.stream,
                s.ref.source,
                s.part,
            ),
            default=None,
        )
        if match:
            aligned[match.link] = aligned[point.link] = "sync-" + _id(match)
    return aligned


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
    aligned = {} if interpret else _aligned(segments)
    for s in sorted(segments, key=lambda s: (*s.interval, s.ref.stream, s.ref.source, s.part)):
        row = states[s.link]
        key = row["episode"]
        if gap != GAP:
            # A custom display window changes only the presentation of a memory.
            old = recent.get(row["memory"])
            key = old[0] if old and s.interval[0] - instant(old[1]) <= gap else _id(s)
            recent[row["memory"]] = (key, max(old[1] if old else "", stamp(s.interval[1])))
        groups.setdefault(aligned.get(s.link, key), []).append(s)
    return tuple(
        Episode(
            g[0].topic,
            g[0].interval[0],
            max(s.interval[1] for s in g),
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
    query: str = "",
) -> list[Story]:
    from dataclasses import replace

    def render(part: Segment, step: sqlite3.Row, focus: str):
        # The episode may be tentative even if its source is ready.
        phase = step["phase"]
        if phase in ("pending", "uncertain"):
            part = replace(part, status=phase)
        _, _, (passage,) = retrieval.summarize([part], focus, 180 + len("YYYY-MM-DD HH:MM  "))
        return passage

    def cues(text: str):
        return retrieval.tokens(text.removeprefix("[uncertain] ").removeprefix("[pending] "))

    visible = "user=? AND finish<=? AND since<=? AND (until='' OR until>?)"
    args = (user, cutoff, cutoff, cutoff)
    terms = set(retrieval.tokens(query)[:24])
    words = [(w, retrieval.tokens(w)) for w in re.findall(r"[^\W_]+", query)]
    hits: dict[str, list[tuple[Segment, sqlite3.Row]]] = {}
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
        for match in matches:
            state = lookup(index, match, cutoff)
            hits.setdefault(state["memory"], []).append((match, state))
        ids = list(hits)[:limit]
    result = []
    for identity in ids:
        steps = list(
            index.execute(
                f"""SELECT * FROM steps WHERE {visible} AND memory=?
                  ORDER BY finish DESC,stream DESC,source DESC,part DESC LIMIT 1001""",
                (*args, identity),
            )
        )
        trail = json.loads(steps[0]["trail"])
        chosen = [_evidence(db, user, item) for item in trail]
        states = {s.link: lookup(index, s, cutoff) for s in chosen}
        parts = list(chosen)
        passages = [render(s, states[s.link], query) for s in chosen]
        missing = terms.copy()
        for passage in passages:
            if not missing:
                break
            missing.difference_update(cues(passage.text))
        # Only ranked witnesses from this memory may fill a gap. Charge a cue
        # only when its text survives clipping, not merely when the source matched.
        for match, state in hits.get(identity, ()):
            if not missing or len(parts) >= 1000:
                break
            if match.link in states:
                continue
            focus = " ".join(w for w, keys in words if not missing.isdisjoint(keys))
            passage = render(match, state, focus)
            added = missing.intersection(cues(passage.text))
            if added:
                missing.difference_update(added)
                passages.append(passage)
                states[match.link] = state
                parts.append(match)
        for step in steps:
            if len(parts) >= 1000:
                break
            link = Link(
                Ref(user, step["stream"], step["source"], step["version"]), step["part"]
            )
            if link in states:
                continue
            states[link] = step
            parts.append(
                _evidence(
                    db, user, (link.ref.stream, link.ref.source, link.ref.version, link.part)
                )
            )
        passages.sort(key=lambda p: p.at)
        result.append(
            Story(
                chosen[-1].topic or "",
                episodes(parts, states, interpret=len(steps) <= 1000),
                len(steps) > 1000,
                "\n".join(f"{p.at:%Y-%m-%d %H:%M}  {p.text}" for p in passages),
                identity,
                tuple(p.link for p in passages),
                tuple(passages),
            )
        )
    return result
