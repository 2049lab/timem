"""Recall by cue, then reopen the most useful evidence. No model or global corpus stats."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import unicodedata
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from .model import Segment, instant, stamp

# Grammatical words and prompt scaffolding do not make good links between events.
_STOP = frozenset(
    """
a an the it he she they their there this that those these is was are were be being been
my your i we our us me you do did does had have has having in at to of or for on as and
how who what where when why which whose would should can could will shall may tell about
from by before after into with then than so if any not no remember recall during most last
again later happen happened get please give want know find show all its his her them him
user assistant unknown section feedback open trigger action system role said ask result
""".split()
)
_CJK = re.compile(
    r"[\u3400-\u9fff\u3040-\u30ff]+|[^\W_\u3400-\u9fff\u3040-\u30ff]+", re.UNICODE
)
_BREAK = re.compile(
    r"什么时候|什么地方|为什么|怎么|如何|哪些|什么|谁是|哪[天里个次儿]|有没有|是不是|"
    r"帮我|请问|当时|之前|后来|我们|他们|关于|那个|记得|最后|请帮|一下|[的了是在吗呢？]"
)
_SIGNALS = re.compile(
    r"\b(because|reason|decid\w*|instead|changed?|failed|cancel\w*|switch\w*|blocked|"
    r"first|goal|initial\w*|decision|trigger|turn)\b|因为|由于|决定|改为|改成|改用|原先|最初|原来|取消|改期|失败|放弃|转向",
    re.I,
)
_DEPTH = {"low": 0, "normal": 1, "high": 2}


def _latin(word: str) -> str:
    if re.fullmatch("[a-z]{5,}", word):
        if word.endswith("ies"):
            return word[:-3] + "y"
        if word.endswith("s") and not word.endswith(("ss", "us", "is")):
            return word[:-1]
    return word


def tokens(text: str) -> tuple[str, ...]:
    """English words and overlapping CJK pairs. Preserve first occurrence order."""
    terms: dict[str, None] = {}
    for match in _CJK.finditer(unicodedata.normalize("NFKC", text).casefold()):
        word = match[0]
        if "\u3040" <= word[0] <= "\u9fff":
            for part in _BREAK.split(word):
                for j in range(len(part) - 1):
                    terms[part[j : j + 2]] = None
        elif word not in _STOP and (len(word) > 1 or word.isdigit()):
            terms[_latin(word[:64])] = None
    return tuple(terms)


def _keys(text: str) -> str:
    keys = tokens(text)
    # Keep the beginning and end of oversized documents. All text remains in search().
    if len(keys) > 256:
        keys = keys[:128] + keys[-128:]
    return json.dumps(("", *keys), ensure_ascii=False)


def setup(db: sqlite3.Connection) -> None:
    db.create_function("timem_keys", 1, _keys)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS cues (
          user TEXT, token TEXT, finish TEXT, stream TEXT, source TEXT, part INTEGER, until TEXT,
          PRIMARY KEY(user,token,finish,stream,source,part,until)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS cue_users (user TEXT PRIMARY KEY);
        CREATE TEMP TRIGGER index_segment AFTER INSERT ON main.segments BEGIN
          INSERT INTO cues SELECT NEW.user, value, NEW.finish, NEW.stream, NEW.source, NEW.part, ''
          FROM json_each(timem_keys(NEW.searchable));
        END;
        CREATE TRIGGER IF NOT EXISTS retire_cues AFTER INSERT ON retired_segments BEGIN
          UPDATE cues SET until=NEW.until WHERE user=NEW.user AND stream=NEW.stream
            AND source=NEW.source AND part=NEW.part AND until='' AND finish=NEW.finish
            AND token IN (SELECT value FROM json_each(timem_keys(NEW.searchable)));
        END;
        CREATE TRIGGER IF NOT EXISTS clear_cues AFTER DELETE ON segments BEGIN
          DELETE FROM cues WHERE user=OLD.user AND stream=OLD.stream AND source=OLD.source
            AND part=OLD.part AND until='' AND finish=OLD.finish
            AND token IN (SELECT value FROM json_each(timem_keys(OLD.searchable)));
        END;
        CREATE TRIGGER IF NOT EXISTS clear_retired_cues AFTER DELETE ON retired_segments BEGIN
          DELETE FROM cues WHERE user=OLD.user AND stream=OLD.stream AND source=OLD.source
            AND part=OLD.part AND until=OLD.until AND finish=OLD.finish
            AND token IN (SELECT value FROM json_each(timem_keys(OLD.searchable)));
        END;
    """)


def migrate(db: sqlite3.Connection, user: str) -> None:
    """Index a pre-0.3 journal once, without invoking its processors."""
    if db.execute("INSERT OR IGNORE INTO cue_users VALUES (?)", (user,)).rowcount:
        db.execute(
            """INSERT OR IGNORE INTO cues
        SELECT s.user, k.value, s.finish, s.stream,s.source,s.part,''
        FROM segments s, json_each(timem_keys(s.searchable)) k WHERE s.user=?""",
            (user,),
        )


def _key(row):
    return row["stream"], row["source"], row["part"]


def _strength(term: str) -> float:
    if term.isdigit():
        return 0.2
    if any(c.isdigit() for c in term):
        return 1.4  # A short alphanumeric identifier can carry a whole linkage.
    if "\u3040" <= term[0] <= "\u9fff":
        return 1.0
    return min(1.4, len(term) / 4)


def _identifiers(text: str) -> set[str]:
    # Letters mixed with numbers, acronyms, CamelCase and names inside a sentence.
    return {
        _latin(m[0].casefold())
        for m in re.finditer(r"[A-Za-z0-9]{2,}", text)
        if not m[0].isdigit()
        and (
            any(c.isdigit() or c.isupper() for c in m[0][1:])
            or (
                m[0][0].isdigit()
                or (m[0][0].isupper() and m.start() and text[m.start() - 1] == " ")
            )
        )
    }


def related(a: Segment, b: Segment) -> bool:
    """A gap only limits eligible neighbours. Joining needs shared content or a link."""
    if a.link in b.basis or b.link in a.basis:
        return True
    left, right = set(tokens(a.text)), set(tokens(b.text))
    common = left & right
    return bool(common) and (
        len(common) >= 2
        or (max(map(_strength, common)) >= 1 and len(common) * 3 >= min(len(left), len(right)))
    )


def rank(
    db: sqlite3.Connection,
    user: str,
    query: str,
    where: str,
    params: list[Any],
    limit: int,
    effort: str,
    *,
    historical: bool = False,
) -> tuple[list[sqlite3.Row], bool]:
    """Bound keyword lookups by depth. Apply the caller's scope before every top-k."""
    if not isinstance(effort, str) or effort not in _DEPTH:
        raise ValueError("effort must be low, normal or high")
    depth = _DEPTH[effort]
    terms = tokens(query)[:24]
    if not terms and query:
        # One CJK character cannot form a pair. Fall back to its literal text,
        # still applying every time, origin and stream constraint.
        if not re.fullmatch(r"[\u3400-\u9fff]", query.strip()):
            return [], False
        sql = "SELECT s.* FROM segments s WHERE " + where + " AND instr(s.searchable,?)>0"
        rows = list(
            db.execute(
                sql + " ORDER BY s.finish DESC,s.stream DESC,s.source DESC,s.part DESC LIMIT ?",
                (*params, query.strip(), limit + 1),
            )
        )
        return rows[:limit], len(rows) > limit
    active = "coalesce(s.until,'')" if historical else "''"
    # Project the ordering columns too. This lets SQLite merge the two branches
    # of a historical view directly from their indexes instead of scanning it.
    sql = f"""SELECT s.*,c.finish AS cf,c.stream AS cs,c.source AS ck,c.part AS cp
        FROM cues c JOIN segments s ON
        s.user=c.user AND s.stream=c.stream AND s.source=c.source AND s.part=c.part
        AND c.until={active} AND c.finish=s.finish
        WHERE c.user=? AND c.token=? AND {where}"""
    order = " ORDER BY c.finish DESC,c.stream DESC,c.source DESC,c.part DESC LIMIT ?"
    width = (8, 24, 64)[depth]
    pool: dict[tuple, sqlite3.Row] = {}
    words: dict[tuple, set[str]] = {}
    identifiers: dict[tuple, set[str]] = {}
    hits: dict[str, set] = {}
    clipped = False

    def remember(row):
        key = _key(row)
        if key not in pool:
            pool[key] = row
            words[key] = set(tokens(row["searchable"]))
            identifiers[key] = _identifiers(row["text"])
        return key

    def lookup(term):
        nonlocal clipped
        if term in hits:
            return hits[term]
        args = (user, term, *params)
        rows = list(db.execute(sql + order, (*args, width + 1)))
        if len(rows) > width:
            clipped = True
            rows = rows[:width]
            # Thin old history geometrically. Always leave a path to its beginning.
            origin = instant(rows[0]["finish"])
            earliest = sql + " ORDER BY c.finish,c.stream,c.source,c.part LIMIT 1"
            rows.extend(db.execute(earliest, args))
            for hours in (1, 24, 168, 720, 8760):
                try:
                    edge = stamp(origin - timedelta(hours=hours))
                except OverflowError:
                    break
                rows.extend(
                    db.execute(sql + " AND c.finish<=?" + order, (*args, edge, 1 + depth))
                )
        found = {remember(row) for row in rows}
        hits[term] = found
        return found

    candidates = set()
    for term in terms or ("",):
        candidates.update(lookup(term))
    if not candidates:
        return [], False
    if not terms:
        ordered = sorted(candidates, key=lambda k: (pool[k]["finish"], k), reverse=True)
        return _sample([pool[k] for k in ordered], limit), clipped or len(ordered) > limit

    named = _identifiers(query)
    weights = {
        t: (1.8 if t in named else 1) * _strength(t) / math.sqrt(max(1, len(hits[t])))
        for t in terms
    }

    def direct(k):
        matched = words[k].intersection(terms)
        return sum(weights[t] for t in terms if t in matched) * (1 + 0.16 * len(matched))

    # For a detailed question, one stray word is weak evidence. A short cue
    # (including a bare project name or a two-character word) remains sufficient.
    if len(terms) > 3:
        candidates = {k for k in candidates if len(words[k].intersection(terms)) >= 2}
        if not candidates:
            return [], False
    raw = {k: direct(k) for k in candidates}
    best = max(raw.values())
    scores = {k: v for k, v in raw.items() if v >= best * 0.30}

    def priority(k):
        row = pool[k]
        return scores[k], row["finish"], k

    # Restore context by following shared cues in a few strong witnesses, never a
    # global nearest neighbour. Each extra hop loses weight and consumes probes.
    frontier = sorted(scores, key=priority, reverse=True)[:4]
    for _ in range(depth):
        probes = 12 + depth * 6
        additions: Counter = Counter()
        for k in frontier:
            # A processor citation is a strong lead, still subject to all query filters.
            for link in json.loads(pool[k]["basis"])[:4]:
                ref = link["ref"]
                if ref["user"] != user:
                    continue
                row = db.execute(
                    "SELECT s.* FROM segments s WHERE "
                    + where
                    + " AND s.stream=? AND s.source=? AND s.version=? AND s.part=?",
                    (*params, ref["stream"], ref["source"], ref["version"], link["part"]),
                ).fetchone()
                if row is None or _key(row) in scores:
                    continue
                neighbor = remember(row)
                additions[neighbor] = max(additions[neighbor], scores[k] * 0.9)
            anchors = [t for t in tokens(pool[k]["searchable"]) if t not in terms]
            anchors.sort(key=lambda t: (t in identifiers[k], _strength(t)), reverse=True)
            for cue in anchors[:6]:
                if not probes or _strength(cue) < 0.8:
                    continue
                probes -= 1
                linked = lookup(cue)
                if len(linked) > 8:
                    continue
                for neighbor in linked:
                    if neighbor == k or neighbor in scores:
                        continue
                    overlap = (words[neighbor] & words[k]) - set(terms)
                    strong = sum(_strength(t) for t in sorted(overlap))
                    specific = overlap & identifiers[k] & identifiers[neighbor]
                    # Two ordinary words in otherwise different accounts can
                    # be an incidental phrase. Require corroboration in that case.
                    ordinary = all(t.isascii() and t.islower() for t in overlap) and not (
                        overlap & (identifiers[k] | identifiers[neighbor])
                    )
                    sparse = 3 * len(overlap) < len(words[k] | words[neighbor])
                    if not specific and (
                        strong < 1.8 or (ordinary and len(overlap) == 2 and sparse)
                    ):
                        continue
                    confidence = min(0.84, 0.40 + strong * 0.12) / math.sqrt(
                        max(1, len(linked) - 1)
                    )
                    additions[neighbor] = max(additions[neighbor], scores[k] * confidence)
        scores.update(additions)
        frontier = sorted(additions, key=priority, reverse=True)[:3]

    ordered = sorted(scores, key=priority, reverse=True)
    # When reports repeat, keep the latest and give the beginning a place near the top.
    if len(ordered) > 2 and limit >= 3 and (len(ordered) > limit or clipped):
        first = min((k for k in ordered if k in raw), key=lambda k: (pool[k]["finish"], k))
        if ordered[0] != first:
            ordered.remove(first)
            ordered.insert(1, first)
    chosen: list[tuple] = []
    represented: set[frozenset[str]] = set()
    for k in ordered:
        signature = frozenset(t for t in words[k] if not t.isdigit())
        if (clipped or len(ordered) > limit) and signature in represented and len(chosen) > 1:
            continue
        chosen.append(k)
        represented.add(signature)
        if len(chosen) == limit:
            break
    return [pool[k] for k in chosen], clipped or len(chosen) < len(ordered)


def _sample(rows, limit):
    """Retain recency, the original motivation, and sparse landmarks in between."""
    if len(rows) < 3 or limit < 3:
        return rows[:limit]
    anchors = [rows[0], rows[-1]]
    middle = rows[1:-1]
    keep = sorted(middle, key=lambda r: bool(_SIGNALS.search(r["text"])), reverse=True)[
        : limit - 2
    ]
    return [*anchors, *keep]


def excerpt(body: str, terms: set[str], size: int) -> str:
    """Keep the matched passage even when it is outside the opening preview."""
    if len(body) <= size:
        return body
    if size < 4:
        return body[: size - 1] + "…"
    folded = body.casefold()
    positions = [at for term in terms if (at := folded.find(term)) >= 0]
    start = min(positions, default=0)
    if start < size - 12:
        return body[: size - 1] + "…"
    start = max(0, min(start - size // 4, len(body) - size + 1))
    if start + size - 1 >= len(body):
        return "…" + body[start:]
    return "…" + body[start : start + size - 2] + "…"


def summarize(rows: list[Segment], query: str, budget: int) -> tuple[str, bool]:
    """Allocate space by rank, write in time order. Never synthesize new statements."""
    if not rows:
        return "", False
    terms = set(tokens(query)[:24])
    newest = max(s.end for s in rows)
    lines: list[tuple[datetime, int, str]] = []
    short = False
    remaining = budget
    for i, s in enumerate(rows):
        if remaining <= 0:
            short = True
            break
        body = s.text
        if s.points and terms:

            def overlap(text):
                return len(terms.intersection(tokens(text)))

            point = max(s.points, key=lambda p: overlap(p.text))
            if overlap(point.text) > overlap(body):
                body = point.text
                short = True
        age = (newest - s.end).days
        cap = 320 if age < 2 else 160 if age < 30 else 96
        prefix = s.at.strftime("%Y-%m-%d %H:%M  ")
        if s.status == "pending":
            prefix += "[pending] "
        if remaining <= len(prefix) + 8:
            if lines:
                short = True
                break
            prefix = ""
        # Reserve space for at least one other source when a long recent note
        # would otherwise fill the whole prompt.
        available = (
            remaining // 2 if not lines and len(rows) > 1 and remaining >= 96 else remaining
        )
        size = min(cap, available - len(prefix))
        if len(body) > size:
            short = True
            body = excerpt(body, terms, size)
        line = prefix + body
        lines.append((s.at, i, line))
        remaining -= len(line) + 1
    return "\n".join(line for _, _, line in sorted(lines)), short
