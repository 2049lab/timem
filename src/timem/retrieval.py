"""Recall by cue, then reopen the most useful evidence. Only visible evidence affects rank."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import zip_longest
from types import MappingProxyType
from typing import (
    Any,
    Callable,
    Collection,
    Iterable,
    Iterator,
    Mapping,
    Optional,
    Sequence,
    TypeVar,
)

from .inputs import REFERENCES
from .model import Passage, Point, Segment, instant, label, stamp
from .processors import preview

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
Similarity = Callable[[str, tuple[str, ...]], Iterable[Optional[float]]]
Reranker = Callable[[Segment], float]


def _reciprocal(rank: int) -> float:
    return 1 / (60 + rank)


def _latin(word: str) -> str:
    """Conflate common inflections, leaving numbers and mixed codes intact."""
    if len(word) < 4 or not (word.isascii() and word.isalpha()):
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith(("is", "us", "ss")):
        word = word[:-1]
    if word.endswith("ing") and len(word) > 5:
        word = word[:-3]
        if word[-1] == word[-2] and word[-1] not in "lsz":
            word = word[:-1]
    elif word.endswith("ed") and len(word) > 4:
        word = word[:-2]
    if word.endswith("e") and len(word) > 3 and not word.endswith("ee"):
        word = word[:-1]
    return word


def _terms(text: str) -> Iterator[str]:
    for match in _CJK.finditer(unicodedata.normalize("NFKC", text).casefold()):
        word = match[0]
        if "\u3040" <= word[0] <= "\u9fff":
            for part in _BREAK.split(word):
                for j in range(len(part) - 1):
                    yield part[j : j + 2]
        elif word not in _STOP and (len(word) > 1 or word.isdigit()):
            yield _latin(word[:64])


def tokens(text: str) -> tuple[str, ...]:
    """Distinct terms, preserving first occurrence order."""
    return tuple(dict.fromkeys(_terms(text)))


def _keys(text: str) -> str:
    # Bound reads, not coverage. A unique clue inside a long record must remain reachable.
    return json.dumps(("", *tokens(text)), ensure_ascii=False)


def setup(db: sqlite3.Connection) -> None:
    db.create_function("timem_keys", 1, _keys)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS cues (
          user TEXT, token TEXT, finish TEXT, stream TEXT, source TEXT, part INTEGER, until TEXT,
          PRIMARY KEY(user,token,finish,stream,source,part,until)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS cue_users (user TEXT PRIMARY KEY, format INTEGER DEFAULT 0);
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
    """Reindex live and retired projections together, without calling processors."""
    if not any(r[1] == "format" for r in db.execute("PRAGMA table_info(cue_users)")):
        db.execute("ALTER TABLE cue_users ADD COLUMN format INTEGER DEFAULT 0")
    if indexed(db, user):
        return
    db.execute("DELETE FROM cues WHERE user=?", (user,))
    for table, until in (("segments", "''"), ("retired_segments", "s.until")):
        db.execute(
            f"""INSERT INTO cues
            SELECT s.user,k.value,s.finish,s.stream,s.source,s.part,{until}
            FROM {table} s,json_each(timem_keys(s.searchable)) k WHERE s.user=?""",
            (user,),
        )
    db.execute("INSERT OR REPLACE INTO cue_users VALUES (?,2)", (user,))


def indexed(db: sqlite3.Connection, user: str) -> bool:
    return (
        db.execute("SELECT 1 FROM cue_users WHERE user=? AND format=2", (user,)).fetchone()
        is not None
    )


def _key(row):
    return row["stream"], row["source"], row["part"]


CODE = re.compile(r"(?=.*[a-z])(?=.*[0-9])[a-z0-9]+$")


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


def _speaker(text: str) -> str:
    match = re.match(r"^([\w .'-]{1,32})[:：]\s*", text)
    return match[1].strip().casefold() if match and not match[1].isdigit() else ""


def _blend(scores, keys, values):
    """Fuse on the same scale. Constant or absent signals leave lexical order alone."""
    values = list(values)
    if len(values) != len(keys):
        raise ValueError("similarity must return one score per passage")
    extra = {k: float(v) for k, v in zip(keys, values) if v is not None}
    if not all(math.isfinite(v) for v in extra.values()):
        raise ValueError("similarity scores must be finite")
    if not extra:
        return False
    high, low = max(extra.values()), min(extra.values())
    if high == low and (high <= 0 or len(keys) == len(extra) > 1):
        return False
    scale = max(scores.values(), default=1.0)
    for k, v in extra.items():
        fraction = (v - low) / (high - low) if high != low else 1.0
        if fraction > 0:
            scores[k] = scores.get(k, 0.0) + scale * fraction
    return True


_Key = TypeVar("_Key")


def _lexical(
    terms: Sequence[str],
    candidates: Collection[_Key],
    words: Mapping[_Key, Counter[str]],
    frequency: Mapping[str, int],
    size: int,
) -> tuple[dict[_Key, float], dict[_Key, float]]:
    weights = {t: math.log((size + 1) / (frequency[t] + 0.5)) for t in terms}
    lengths = {k: sum(words[k].values()) for k in candidates}
    average = sum(lengths.values()) / max(1, len(candidates)) or 1.0

    def direct(k: _Key) -> float:
        penalty = 1.3 * (0.75 + 0.25 * lengths[k] / average)
        return sum(
            weights[t] * words[k][t] / (words[k][t] + penalty) for t in terms if t in words[k]
        )

    raw = {k: direct(k) for k in candidates}
    best = max(raw.values(), default=0.0)
    # A rare cue may occur just once. Repeating an ordinary word twice
    # should not be the only way into the result for a long question.
    rare = {t for t in terms if frequency[t] * 100 <= size}
    scores = {
        k: v
        for k, v in raw.items()
        if v >= best * 0.10
        and (
            len(terms) <= 3
            or (v >= best * 0.5 and not rare.isdisjoint(words[k]))
            or sum(words[k][t] for t in terms) >= 2
        )
    }
    return raw, scores


def _bridge(left, right, overlap, first, second, frequency):
    """Prefer a shared identifier. A common phrase needs more corroboration."""
    strong = sum(_strength(t) for t in sorted(overlap))
    if not overlap & first & second:
        ordinary = all(t.isascii() and t.islower() for t in overlap) and not (
            overlap & (first | second)
        )
        sparse = 3 * len(overlap) < len(left.keys() | right.keys())
        if strong < 1.8 or (ordinary and len(overlap) == 2 and sparse):
            return 0.0
    return min(0.21, 0.10 + strong * 0.03) / math.sqrt(max(1, frequency - 1))


def _corroborate(pool, words, scores, raw, terms):
    """Two streams can cover different parts of the question at the same time."""
    # Operate on a small shortlist of already authorized hits. A time match
    # never establishes identity or creates a new citation.
    best = max(raw.values(), default=0.0)
    keys = sorted(raw, key=lambda k: (raw[k], k), reverse=True)[:48]
    parts = {k: words[k].keys() & set(terms) for k in keys}
    times = {k: (instant(pool[k]["clip_start"]), instant(pool[k]["clip_end"])) for k in keys}
    extra: Counter = Counter()
    for i, key in enumerate(keys):
        if raw[key] < best * 0.15:
            break
        if pool[key]["status"] != "ready":
            continue
        left = pool[key]
        start, end = times[key]
        for other in keys[i + 1 :]:
            if raw[other] < best * 0.15:
                break
            right = pool[other]
            if (
                right["status"] != "ready"
                or left["stream"] == right["stream"]
                or left["topic"] != right["topic"]
            ):
                continue
            if parts[other] == parts[key]:
                continue
            begin, finish = times[other]
            gap = max(start - finish, begin - end, timedelta(0))
            if gap > timedelta(seconds=30):
                continue
            for a, b in ((key, other), (other, key)):
                if parts[b] - parts[a]:
                    extra[a] = max(extra[a], raw[b] * 0.5 / (1 + gap.total_seconds() / 10))
    for k, v in extra.items():
        scores[k] = scores.get(k, raw[k]) + v


def _companion(db, where, params, row):
    """Reopen a synchronized track. A point belongs to a half-open interval."""
    if not row["recording"] or row["status"] != "ready":
        return None
    start, end = row["clip_start"], row["clip_end"]
    sql = f"""SELECT s.* FROM segments s WHERE {where} AND s.recording=? AND
              s.stream<>? AND s.topic IS ? AND s.status='ready' AND """
    args = (*params, row["recording"], row["stream"], row["topic"])

    def covering(at, args):
        return db.execute(
            sql
            + """s.clip_start<=? AND s.clip_end>?
                    ORDER BY s.clip_end,s.clip_start DESC,s.stream,s.source,s.part LIMIT 1""",
            (*args, at, at),
        ).fetchone()

    if start == end:
        return covering(start, args)
    middle = instant(start) + (instant(end) - instant(start)) / 2
    # Seek to either side of the midpoint, even in a very dense sequence.
    points = []
    for op, order in (("<", "DESC"), (">=", "ASC")):
        hit = db.execute(
            sql
            + f"""s.clip_start=s.clip_end AND s.clip_end>=? AND s.clip_end<?
                    AND s.clip_end{op}? ORDER BY s.clip_end {order},s.stream,s.source,s.part LIMIT 1""",
            (*args, start, end, stamp(middle)),
        ).fetchone()
        if hit:
            points.append(hit)
    for point in sorted(points, key=lambda r: abs(instant(r["clip_start"]) - middle)):
        # Reopening a point cannot assign it to a different overlapping turn.
        owner = covering(
            point["clip_start"], (*params, row["recording"], point["stream"], row["topic"])
        )
        if owner and _key(owner) == _key(row):
            return point
    # Separate continuous tracks can both describe the same instant.
    return covering(stamp(middle), args)


def _exchange(db, where, params, row):
    """Only adjacent, non-overlapping turns in the same visible stream."""
    if row["status"] != "ready":
        return
    who = _speaker(row["text"])
    question = row["text"].rstrip().endswith(("?", "？"))
    for op, direction in (("<", "DESC"), (">", "ASC")):
        # Any answer can recover its question. Only a question or short named
        # turn can also lend weight to the next message.
        if op == ">" and not (question or (who and len(row["text"]) <= 512)):
            continue
        neighbor = db.execute(
            f"SELECT s.* FROM segments s WHERE {where} AND s.stream=? AND s.finish{op}?"
            f" ORDER BY s.finish {direction},s.source {direction},s.part {direction} LIMIT 1",
            (*params, row["stream"], row["finish"]),
        ).fetchone()
        if not neighbor or row["topic"] != neighbor["topic"] or neighbor["status"] != "ready":
            continue
        earlier, later = (neighbor, row) if op == "<" else (row, neighbor)
        gap = instant(later["at"]) - instant(earlier["finish"])
        if not timedelta(0) <= gap <= timedelta(minutes=5):
            continue
        other = _speaker(neighbor["text"])
        if (who and other and (who != other or who == "user")) or earlier[
            "text"
        ].rstrip().endswith(("?", "？")):
            yield neighbor


def _cue(row, previous):
    """Keep the author's words distinct from a generated response in a long exchange."""
    text = row["text"]
    if row["locator"] == "$.messages":
        points = tuple(Point(**p) for p in json.loads(row["points"]))
        if points and text == preview(points):
            return points[0].text
    if previous is not None and _speaker(text) and _speaker(previous["text"]):
        gap = instant(row["at"]) - instant(previous["finish"])
        if (
            previous["status"] == row["status"] == "ready"
            and timedelta(0) <= gap <= timedelta(minutes=5)
            and previous["locator"] != "$.messages"
            and _speaker(previous["text"]) not in ("assistant", "tool")
        ):
            return previous["text"][-240:] + "\n" + text
    return text


def _semantic(db, where, params, query, similarity, shortlist, pool, remember, scores, limit):
    # A bounded independent page lets paraphrases compete even with zero shared cues.
    # Every row goes through the same snapshot and filters as the lexical matches.
    page = list(
        db.execute(
            "SELECT s.* FROM segments s WHERE "
            + where
            + " ORDER BY s.finish DESC,s.stream DESC,s.source DESC,s.part DESC LIMIT 1025",
            params,
        )
    )
    previous = {}
    views = {}
    for row in reversed(page[:1024]):
        group = row["stream"], row["topic"]
        views[_key(row)] = _cue(row, previous.get(group))
        previous[group] = row
    unique = list(dict.fromkeys([*(pool[k]["text"] for k in shortlist), *views.values()]))
    values = {}
    for start in reversed(range(0, len(unique), 64)):
        batch = tuple(unique[start : start + 64])
        result = list(similarity(query, batch))
        if len(result) != len(batch):
            raise ValueError("similarity must return one score per passage")
        values.update(zip(batch, result))
    blended = _blend(scores, shortlist, (values[pool[k]["text"]] for k in shortlist))
    semantic = {}
    _blend(semantic, views, (values[t] for t in views.values()))
    ranked = sorted(semantic, key=semantic.get, reverse=True)
    rows = {_key(row): row for row in page[:1024]}
    leads = [remember(rows[k]) for k in ranked[:limit]]
    return blended, leads, len(page) > 1024 or len(ranked) > limit


_MONTHS = "january february march april may june july august september october november december".split()
_CALENDAR = re.compile(
    r"(?<![0-9])(?:(?P<y>[0-9]{4})[-年](?P<m>[0-9]{1,2})(?:[-月](?P<d>[0-9]{1,2}))?"
    r"|(?:(?P<before>[0-9]{1,2})\s+)?(?P<month>"
    + "|".join(_MONTHS)
    + r")\s+(?:(?P<after>[0-9]{1,2})\s+)?(?P<year>[0-9]{4}))(?![0-9])"
)


def _calendar(query: str) -> str:
    """Recognize an explicit UTC day or month. Relative dates need a caller's clock."""
    hit = _CALENDAR.search(query.casefold().replace(",", ""))
    if not hit:
        return ""
    year = int(hit["y"] or hit["year"])
    month = int(hit["m"]) if hit["m"] else _MONTHS.index(hit["month"]) + 1
    day = hit["d"] or hit["before"] or hit["after"]
    try:
        return date(year, month, int(day or 1)).isoformat()[: 10 if day else 7]
    except ValueError:
        return ""


@dataclass
class _Routes:
    """The two orders before a journal's similarity scores are blended."""

    text: dict[tuple, int] | None = None
    semantic: dict[tuple, int] = field(default_factory=dict)


def rank(
    db: sqlite3.Connection,
    user: str,
    query: str,
    where: str,
    params: list[Any],
    limit: int,
    *,
    expand: bool = True,
    similarity: Similarity | None = None,
    historical: bool = False,
    routes: _Routes | None = None,
) -> tuple[list[sqlite3.Row], bool]:
    """Score direct evidence, then let strong leads supply missing context."""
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
    join = f""" FROM cues c JOIN segments s ON
        s.user=c.user AND s.stream=c.stream AND s.source=c.source AND s.part=c.part
        AND c.until={active} AND c.finish=s.finish
        WHERE c.user=? AND c.token=? AND {where}"""
    sql = "SELECT s.*,c.finish AS cf,c.stream AS cs,c.source AS ck,c.part AS cp" + join
    order = " ORDER BY c.finish DESC,c.stream DESC,c.source DESC,c.part DESC LIMIT ?"
    width = 64 if query else 24
    pool: dict[tuple, sqlite3.Row] = {}
    words: dict[tuple, Counter[str]] = {}
    frequency: dict[str, int] = {}
    hits: dict[str, set] = {}
    clipped = False

    def remember(row):
        key = _key(row)
        if key not in pool:
            pool[key] = row
            words[key] = Counter(_terms(row["searchable"])) if terms else Counter()
        return key

    def lookup(term):
        nonlocal clipped
        if term in hits:
            return hits[term]
        args = (user, term, *params)
        rows = list(db.execute(sql + order, (*args, width + 1)))
        frequency[term] = len(rows)
        if len(rows) > width:
            clipped = True
            if term:
                frequency[term] = db.execute(
                    "SELECT count(*) FROM (SELECT 1" + join + " LIMIT 1024)",
                    args,
                ).fetchone()[0]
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
                rows.extend(db.execute(sql + " AND c.finish<=?" + order, (*args, edge, 2)))
            # A busy week can exhaust the recent page within minutes. Keep a
            # stratified sample across the full visible lifetime of a cue.
            if term and len(rows) > width:
                oldest = instant(rows[width]["finish"])
                for part in range(1, 8):
                    edge = stamp(origin - (origin - oldest) * part / 8)
                    rows.extend(db.execute(sql + " AND c.finish<=?" + order, (*args, edge, 3)))
        found = {remember(row) for row in rows}
        hits[term] = found
        return found

    candidates = set()
    for term in terms or ("",):
        candidates.update(lookup(term))
    # Some reports have a timestamp but never mention the date in their text.
    # The same user, visibility, history and stream constraints apply to both paths.
    dated = set()
    prefix = _calendar(query) if expand else ""
    if prefix:
        page = list(
            db.execute(
                "SELECT s.* FROM segments s WHERE "
                + where
                + " AND s.finish GLOB ?"
                + " ORDER BY s.finish DESC,s.stream DESC,s.source DESC,s.part DESC LIMIT ?",
                (*params, prefix + "*", width + 1),
            )
        )
        clipped |= len(page) > width
        dated = {remember(row) for row in page[:width]}
        candidates.update(dated)
    direct_clipped = clipped
    if not candidates and similarity is None:
        return [], False
    if not query:
        ordered = sorted(candidates, key=lambda k: (pool[k]["finish"], k), reverse=True)
        return _sample([pool[k] for k in ordered], limit), clipped or len(ordered) > limit

    # Scoped BM25. A rare term carries more weight. Repetition saturates and
    # longer texts pay a small length penalty. Never consult global IDF.
    size = db.execute(
        "SELECT count(*) FROM (SELECT 1 FROM segments s WHERE " + where + " LIMIT 1024)", params
    ).fetchone()[0]
    raw, scores = _lexical(terms, candidates, words, frequency, size)
    if dated:
        bonus = max(scores.values(), default=0.0) or 1.0
        for key in dated:
            scores[key] = raw[key] + bonus
    if not scores and similarity is None:
        return [], False

    def priority(k):
        row = pool[k]
        return scores[k], row["finish"], k

    if expand and len(terms) >= 2:
        _corroborate(pool, words, scores, raw, terms)
    # Restore context by following shared cues in a few strong witnesses, never a
    # global nearest neighbour. Each extra hop loses weight and consumes probes.
    # A weak text bridge should not switch to another record identifier.
    # Direct matches, explicit citations and synchronized tracks remain eligible.
    requested_ids = {t for t in terms if CODE.fullmatch(t) and hits.get(t)}
    frontier = sorted(scores, key=priority, reverse=True)[:4]
    for _ in range(2 if expand else 0):
        if not frontier:
            break
        additions: dict[tuple, float] = {}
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
                additions[neighbor] = max(additions.get(neighbor, 0.0), scores[k] * 0.9)
            if len(scores) >= 12:
                continue
            identifiers = _identifiers(pool[k]["text"])
            anchors = [t for t in words[k] if t not in terms]
            anchors.sort(key=lambda t: (t in identifiers, _strength(t)), reverse=True)
            for cue in anchors[:6]:
                if _strength(cue) < 0.8:
                    continue
                linked = lookup(cue)
                if len(linked) > 8:
                    continue
                for neighbor in linked:
                    if neighbor == k or neighbor in scores:
                        continue
                    if requested_ids:
                        other_ids = {t for t in words[neighbor] if CODE.fullmatch(t)}
                        if other_ids and other_ids.isdisjoint(requested_ids):
                            continue
                    overlap = (words[neighbor].keys() & words[k].keys()) - set(terms)
                    confidence = _bridge(
                        words[k],
                        words[neighbor],
                        overlap,
                        identifiers,
                        _identifiers(pool[neighbor]["text"]),
                        len(linked),
                    )
                    if not confidence:
                        continue
                    additions[neighbor] = max(
                        additions.get(neighbor, 0.0), scores[k] * confidence
                    )
        scores.update(additions)
        frontier = sorted(additions, key=priority, reverse=True)[:3]

    blended = False
    semantic = []
    if similarity is not None:
        lexical = sorted(scores, key=priority, reverse=True)
        blended, semantic, overflow = _semantic(
            db, where, params, query, similarity, lexical[:64], pool, remember, scores, limit
        )
        if routes is not None:
            routes.text = {k: i for i, k in enumerate(lexical, 1)}
            routes.semantic = {k: i for i, k in enumerate(semantic, 1)}
        clipped |= overflow
    ordered = sorted(scores, key=priority, reverse=True)
    if semantic:
        pairs = zip_longest(ordered, semantic)
        ordered = list(dict.fromkeys(k for pair in pairs for k in pair if k is not None))
    if expand and ordered:
        # Open the adjacent context of strong leads just once. It must fit the
        # original result limit and cannot start another round of expansion.
        n = min(32, max(1, limit // 3))
        support = []
        for k in ordered[:n]:
            for neighbor in _exchange(db, where, params, pool[k]):
                support.append(remember(neighbor))
        ordered = list(dict.fromkeys([*ordered[:n], *support, *ordered[n:]]))
    # When reports repeat, keep the latest and give the beginning a place near the top.
    if (
        len(terms) == 1
        and len(ordered) > 2
        and direct_clipped
        and not blended
        and not semantic
        and not dated
    ):
        first = min((k for k in ordered if k in raw), key=lambda k: (pool[k]["finish"], k))
        if ordered[0] != first:
            ordered.remove(first)
            ordered.insert(1, first)
    if expand and ordered and limit > 1:
        # One aligned witness can complement the strongest lead without
        # displacing independent matches from the rest of the page.
        pair = _companion(db, where, params, pool[ordered[0]])
        if pair:
            key = remember(pair)
            if key in ordered:
                ordered.remove(key)
            ordered.insert(1, key)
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


# Preserve explicit labels exactly. A clock or a URI does not introduce a speaker.
_LABEL = r"(?!\d{1,2}:\d\d)[\w .'-]{1,32}[:：](?!//)[^\S\n]*"
_SENTENCE = re.compile(r"[^.!?。！？\n]+[.!?。！？]*")


def _focus(text: str, terms: set[str], width: int) -> int:
    """Prefer a whole matching sentence. Long sentences have overlapping windows."""
    best = start = 0
    for sentence in _SENTENCE.finditer(text):
        lo = sentence.start()
        # Find a whole word before sliding narrow windows across a long line.
        # A product code can otherwise straddle every window boundary.
        if len(terms) == 1 and len(sentence[0]) > width:
            term = next(iter(terms))
            if term.isascii():
                match = re.search(rf"\b{re.escape(term)}\b", sentence[0], re.I)
                if match:
                    return lo + match.start() - max(0, width - len(term)) // 3
        # A match at the end of a window should still leave room for what follows.
        window = width if len(sentence[0]) <= width else max(2, width // 2)
        while True:
            hi = min(sentence.end(), lo + window)
            hits = len(terms.intersection(_terms(text[lo:hi])))
            if hits > best:
                best = hits
                spare = width - (hi - lo)
                start = lo - spare // 3
                if best == len(terms):
                    return start
            if hi == sentence.end():
                break
            lo += window // 2
    return start


def excerpt(body: str, terms: set[str], size: int) -> str:
    """Leave the speaker outside the clipped passage and out of its match score."""
    if len(body) <= size:
        return body
    label = re.match(_LABEL, body)
    prefix = label[0] if label else ""
    width = size - len(prefix) - 2
    if width < 2:
        return body[: size - 1] + "…"
    text = body[len(prefix) :]
    focus = _focus(text, terms, width) if terms else 0
    start = max(0, min(focus, len(text) - width - 1))
    end = start + width + int(start == 0)
    if end >= len(text) - 1:
        end = len(text)
    # Avoid visibly broken words when a nearby boundary is available.
    if start and width >= 40 and text[start - 1].isalnum():
        cut = re.match(r"\S{0,16}?(?:\s+|[。！？])", text[start:end])
        if cut:
            start += cut.end()
    if end < len(text) and width >= 40 and text[end].isalnum():
        cut = re.search(r"(?:\s|(?<=[。！？]))[^\s。！？]{1,16}$", text[start:end])
        if cut:
            end = start + cut.start()
    passage = text[start:end].strip()
    return prefix + ("…" if start else "") + passage + ("…" if end < len(text) else "")


def _sizes(lengths: list[int], budget: int, separator: int) -> list[int]:
    """Reserve a readable excerpt in rank order. Share unused space among long items."""
    used = 0
    n = 0
    for length in lengths:
        used += min(length, 64) + (separator if n else 0)
        if n and used > budget:
            break
        n += 1
    sizes = [0] * n
    remaining = budget - (n - 1) * separator
    for pos, i in enumerate(sorted(range(n), key=lengths.__getitem__)):
        sizes[i] = min(lengths[i], remaining // (n - pos))
        remaining -= sizes[i]
    return sizes


def _ranked_sizes(
    lengths: list[int], leads: list[int], budget: int, separator: int
) -> list[int]:
    """Keep a readable lead per result, then finish the strongest matches first."""
    reserves = [min(n, max(64, min(lead, 512))) for n, lead in zip(lengths, leads)]
    sizes = _sizes(reserves, budget, separator)
    spare = budget - sum(sizes) - max(0, len(sizes) - 1) * separator
    for i, n in enumerate(sizes):
        extra = min(lengths[i] - n, spare)
        sizes[i] += extra
        spare -= extra
    return sizes


def _excerpts(turns: list[str], terms: set[str], size: int) -> list[tuple[int, str]]:
    """Keep original turn indexes even when only one voice fits."""
    if sum(map(len, turns)) + 3 * (len(turns) - 1) <= size:
        return list(enumerate(turns))
    order = list(range(len(turns)))
    # Preserve a first-hand statement before spending its space on a generated reply.
    if (
        len(turns) > 1
        and _speaker(turns[0]) == "user"
        and all(_speaker(t) in ("assistant", "tool") for t in turns[1:])
        and len(turns[0]) <= min(512, size)
        and (
            size - len(turns[0]) >= 27
            or not terms
            or terms.intersection(_terms(turns[0]))
            or not any(terms.intersection(_terms(t)) for t in turns[1:])
        )
    ):
        rest = size - len(turns[0]) - 3
        sizes = [len(turns[0])]
        if rest >= min(len(turns[1]), 24):
            sizes.extend(_sizes([len(t) for t in turns[1:]], rest, 3))
    else:
        if terms:
            order.sort(key=lambda i: len(terms.intersection(_terms(turns[i]))), reverse=True)
        sizes = _sizes([len(turns[i]) for i in order], size, 3)
    return [(i, excerpt(turns[i], terms, n)) for i, n in sorted(zip(order, sizes))]


def summarize(
    rows: list[Segment], query: str, budget: int
) -> tuple[str, bool, tuple[Passage, ...]]:
    """Allocate space by rank, write in time order. Never synthesize new statements."""
    if not rows:
        return "", False, ()
    terms = set(tokens(query)[:24])
    parts = []
    lengths = []
    leads = []
    for s in rows:
        prefix = s.interval[0].strftime("%Y-%m-%d %H:%M  ")
        tag = f"[{s.status}] " if s.status != "ready" else ""
        if s.ref.stream in REFERENCES:
            tag = "[reference] " + tag
        if budget <= len(prefix) + len(tag) + 8:
            prefix = ""
            if s.ref.stream not in REFERENCES:
                tag = ""
        partial = False
        bodies = [(s.text, s.locator, True)]
        if s.points and s.locator in ("$.messages", "$.chunks", "$.sections"):
            # Respect a custom processor's own summary.
            if s.text == preview(s.points):
                # Only free-form text can contain multiple speakers. Nested labels
                # in a structured message may be quotations by its author.
                bodies = [
                    (p.text, p.locator, bool(re.fullmatch(r"\$\.\w+\[\d+\]", p.locator)))
                    for p in s.points
                ]
        elif s.points and terms:

            def overlap(text):
                return len(terms.intersection(_terms(text)))

            point = max(s.points, key=lambda p: overlap(p.text))
            # A custom summary can change the segment locator as well as its text.
            # Reopen original turns only through the verified preview above.
            if not point.locator.startswith(
                ("$.messages[", "$.chunks[", "$.sections[")
            ) and overlap(point.text) > overlap(s.text):
                bodies = [(point.text, point.locator, False)]
                partial = True
        turns = []
        locators = []
        for body, locator, freeform in bodies:
            lines = re.split(rf"(?:\n| · )(?={_LABEL})", body) if freeform else [body]
            for line in lines:
                if line.strip():
                    turns.append(line)
                    locators.append(locator)
        parts.append((prefix, tag, turns, locators, partial))
        header = len(prefix) + len(tag)
        lengths.append(header + sum(map(len, turns)) + 3 * (len(turns) - 1))
        leads.append(header + len(turns[0]) + (64 if len(turns) > 1 else 0))

    sizes = _ranked_sizes(lengths, leads, budget, 1)
    overview = []
    passages = []
    for i in sorted(range(len(sizes)), key=lambda j: rows[j].interval[0]):
        prefix, tag, turns, locators, partial = parts[i]
        if sizes[i] <= len(prefix) + len(tag):
            continue
        shown = _excerpts(turns, terms, sizes[i] - len(prefix) - len(tag))
        text = tag + " · ".join(body for _, body in shown)
        # A one-character budget may leave only an inserted ellipsis.
        visible = dict.fromkeys(
            locators[j] for j, body in shown if body != "…" or body == turns[j]
        )
        s = rows[i]
        clipped = partial or sizes[i] < lengths[i]
        passages.append(Passage(s.link, s.interval[0], text, tuple(visible), clipped))
        overview.append(prefix + text)
    short = len(passages) < len(rows) or any(p.truncated for p in passages)
    return "\n".join(overview), short, tuple(passages)


@dataclass(frozen=True)
class RankedCandidate:
    """Source ranks for a trusted strategy. Never expose mutable hits or citations."""

    item: str
    at: str
    candidate_rank: int | None
    text_rank: int | None
    vector_rank: int | None
    fusion_rank: int
    stages: tuple[str, ...] = ()


def _checked_ids(ids: Iterable[str], visible: Collection[str]) -> list[str]:
    if isinstance(ids, (str, bytes, Mapping, set, frozenset)) or not isinstance(ids, Iterable):
        raise ValueError("Expected an ordered sequence of source IDs")
    seen: dict[str, None] = {}
    for item in ids:
        if type(item) is not str or item not in visible or item in seen:
            raise ValueError("Unknown or duplicate source ID")
        seen[item] = None
    return list(seen)


@dataclass(frozen=True)
class RetrievalPipeline:
    """Select recall and ordering for a journal or a prepared passage index."""

    recall: str = "hybrid"
    ranking: str = "default"
    candidates: Callable[[str, Mapping[str, str]], Iterable[str]] | None = None
    ranker: Callable[[str, tuple[RankedCandidate, ...]], Iterable[str]] | None = None
    prefer_stages: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.recall) is not str or self.recall not in ("hybrid", "text"):
            raise ValueError("Unknown recall strategy")
        if type(self.ranking) is not str or self.ranking not in ("default", "fusion", "recent"):
            raise ValueError("Unknown ranking strategy")
        for strategy in (self.candidates, self.ranker):
            if strategy is not None and not callable(strategy):
                raise ValueError("Expected callable strategy")
        if not isinstance(self.prefer_stages, (list, tuple)):
            raise ValueError("prefer_stages must be a sequence of stage names")
        stages = tuple(label(s) for s in self.prefer_stages)
        if len(set(stages)) != len(stages):
            raise ValueError("Repeated stage in prefer_stages")
        object.__setattr__(self, "prefer_stages", stages)

    @classmethod
    def from_config(cls, config: Mapping[str, Any]) -> RetrievalPipeline:
        """Only built-in strategies may be selected by data."""
        if not isinstance(config, Mapping) or set(config) - {
            "recall",
            "ranking",
            "prefer_stages",
        }:
            raise ValueError("Expected a retrieval strategy object")
        return cls(**config)

    def to_config(self) -> dict[str, Any]:
        """Export portable settings. Never silently drop a Python strategy."""
        if self.candidates is not None or self.ranker is not None:
            raise ValueError("Cannot export Python retrieval callbacks")
        result: dict[str, Any] = {"recall": self.recall, "ranking": self.ranking}
        if self.prefer_stages:
            result["prefer_stages"] = list(self.prefer_stages)
        return result

    @classmethod
    def from_json(cls, value: str) -> RetrievalPipeline:
        if type(value) is not str or len(value) > 1024:
            raise ValueError("Expected a small JSON strategy object")
        return cls.from_config(json.loads(value, object_pairs_hook=_unique_fields))

    @property
    def reorders(self) -> bool:
        return self.ranking != "default" or bool(self.prefer_stages) or self.ranker is not None

    def shortlist(self, term: str, visible: dict[str, str]) -> list[str]:
        if self.candidates is None:
            return list(visible)
        return _checked_ids(self.candidates(term, MappingProxyType(visible)), visible)

    def order(self, term: str, rows: list[RankedCandidate]) -> list[str]:
        if self.ranking == "recent":
            rows.sort(key=lambda row: row.at, reverse=True)
        elif self.ranking == "fusion":
            rows.sort(key=lambda row: row.fusion_rank)
        if self.prefer_stages:
            priority = {stage: i for i, stage in enumerate(self.prefer_stages)}
            rows.sort(
                key=lambda row: min(
                    (priority[s] for s in row.stages if s in priority), default=len(priority)
                )
            )
        if self.ranker is None:
            return [row.item for row in rows]
        visible = {row.item for row in rows}
        items = _checked_ids(self.ranker(term, tuple(rows)), visible)
        if len(items) != len(visible):
            raise ValueError("Expected one rank for every candidate")
        return items


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate configuration field")
    return fields
