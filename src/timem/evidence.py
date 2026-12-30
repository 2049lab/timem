"""Select authorized evidence before truncation. See docs/integrations.md."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from heapq import nlargest
from time import monotonic
from typing import Any, Callable, Iterable, Mapping, NamedTuple

from .intent import ContextIntent
from .passage_query import MAX_TOPIC_SPAN, PassageQuery, QuestionTerms, excerpt_of
from .passages import Hit, Source, _Entry


@dataclass(frozen=True)
class EvidencePolicy:
    """Optional controls that cannot broaden a caller's visible set."""

    context_type: str = "auto"
    intent: str = "auto"
    revision: str = "auto"
    rerank: bool = True
    deduplicate: bool = True
    max_chars: int = 4000

    def __post_init__(self) -> None:
        if self.revision not in ("auto", "current", "history"):
            raise ValueError("Unknown revision preference")
        if type(self.max_chars) is not int or not 256 <= self.max_chars <= 16000:
            raise ValueError("Invalid evidence budget")
        if type(self.rerank) is not bool or type(self.deduplicate) is not bool:
            raise ValueError("Expected boolean evidence controls")
        ContextIntent.parse("", self.context_type, self.intent)


def evidence_key(texts):
    # Keep punctuation, amounts, case and word boundaries. A copied line can gain
    # spaces at either side of Han characters when moving between text formats.
    result = []
    for text in texts:
        value = " ".join(unicodedata.normalize("NFC", text).split())
        if " " in value:
            value = re.sub(r"(?<=[\u3400-\u9fff]) | (?=[\u3400-\u9fff])", "", value)
        result.append(value)
    return tuple(result) if sum(map(len, result)) >= 8 else None


# Explicit status is a tie-breaker among matching passages. A reimport time
# or an item-local version number alone says nothing about another source.
_DRAFT = re.compile(
    r"草稿|初稿|草案|旧版|待确认|未定稿|作废|已废弃|\b(?:draft|obsolete|superseded)\b", re.I
)
_REVISED = re.compile(
    r"定稿|终稿|修订|更正|最终版|正式版|已确认|\b(?:final|revised|approved)\b", re.I
)
_BOUNDARY = re.compile(r"[。！？；\n]")


def _status(text):
    if _DRAFT.search(text):
        return -1
    return int(bool(_REVISED.search(text)))


def _revision(query, title, text, span):
    if not span:
        return 0
    if query.question:
        state = _state(title, excerpt_of(text, query.term, span))
        return -state if query.question.history and not query.question.multiple else state
    if _status(query.term):
        return 0
    explicit = _status(title)
    if explicit:
        return explicit
    _, start, end = span
    before = _BOUNDARY.split(text[max(0, start - 24) : start])[-1]
    after = _BOUNDARY.split(text[end : end + 24], maxsplit=1)[0]
    return _status(before + text[start:end] + after)


_PROVISIONAL = re.compile(
    r"暂定|待定|拟定|提议|草拟|设想|备选|征求意见|未生效|已撤销|已经撤销|已撤回|仅供讨论|已失效|"
    r"(?<![模虚草])拟(?=[\u3400-\u9fff])|尚未通过|未获批准|待审核|待核实|有待确认"
)
_APPROVED = re.compile(r"经批准|已批准|获批|核准|审核通过|审定|批准执行|已生效")
_ARCHIVE = re.compile(r"存档|留档|归档|仅供查阅|仅供参考|历史资料|备查")
_CHANGE = re.compile(
    r"改[为成到在]|变更为|调整为|更改为|迁[至到]|延[至到]|推迟|提前至|修正为|现行|正式生效"
)
_FORWARD = re.compile(
    r"转发|转述|转贴|转寄|转载|转抄|抄录|照抄|摘自|复述|复制自|原话|旧版|备份"
)
_CLAUSE = re.compile(r"[，。；：！？,;:!?\n]+")


def _state(title, text):
    # A correction may mention that a previous value is invalid. Do not
    # classify that entire record as a draft just because it explains why.
    if _DRAFT.search(title) or _PROVISIONAL.search(title):
        return -1
    if _CHANGE.search(text):
        return 2  # An explicit replacement may supersede an earlier confirmation.
    if _REVISED.search(title):
        return 1
    if _PROVISIONAL.search(text) or _DRAFT.search(text):
        return -1
    return int(bool(_REVISED.search(text) or _APPROVED.search(text)))


class _Candidate(NamedTuple):
    strength: float
    priority: int
    evidence: tuple | None
    hit: Hit
    excerpt: str
    located: bool
    affinity: int
    title: str
    channel: str
    at: str
    state: int
    forward: bool
    support: int = 0
    opening: str = ""

    def repeats(self, other):
        if (
            not self.evidence
            or not other.evidence
            or not isinstance(self.evidence[0], str)
            or not isinstance(other.evidence[0], str)
            or len(self.evidence) != 1
            or len(other.evidence) != 1
        ):
            return False
        # A lifecycle notice may precede an intact copy of a multi-clause
        # record. Never strip a suffix, which could add a correction or limit.
        source, quoted = other.evidence[0], self.evidence[0]
        if quoted.endswith(source) and len(quoted) > len(source):
            header = quoted[: -len(source)]
            if (
                len(header) <= 48
                and _CLAUSE.search(header[-1])
                and (_ARCHIVE.search(header) or _FORWARD.search(header))
            ):
                return True
        # The forwarded assertion must end at an actual clause boundary in
        # both sources. A changed number or appended qualification is distinct.
        last = _CLAUSE.split(self.evidence[0].strip(" 。！？；，,;!?"))[-1]
        parts = _CLAUSE.split(other.evidence[0].strip(" 。！？；，,;!?"))
        if other.forward:
            return len(last) >= 8 and last == parts[-1]
        return len(last) >= 8 and any(
            part.endswith(last) or (last.endswith(part) and len(part) >= 8) for part in parts
        )

    @property
    def identity(self):
        return self.evidence or self.hit.item

    @property
    def pattern(self):
        """Space out repeated session excerpts without asserting they are copies."""
        if self.opening:
            return self.strength, self.state, self.opening
        if self.located:
            text = re.sub(r"\d+", "#", self.excerpt.casefold())
            if len(text) >= 12:
                return self.strength, self.state, text
        return self.identity


def _question_results(query, groups, limit, options, trace):
    """Filter competing interpretations before giving complementary sources a slot."""
    q = query.question
    candidates = [
        max(group, key=lambda c: (c.strength, c.affinity, c.priority, c.located))
        for group in groups.values()
    ]
    # Use only the visible, query-local pool. Repeated phrases provide context
    # without indexing names, learning identities or retaining query histories.
    terms = {c.identity: q.support(c.title, c.excerpt) for c in candidates}

    def mark(pool, reason):
        if trace is not None:
            for c in pool:
                trace["pool"][c.hit.item]["reason"] = reason

    mark(candidates, "draft")
    if q.current:
        candidates = [c for c in candidates if c.state >= 0]
    mark(candidates, "weak")
    strongest = max((c.strength for c in candidates if 0 < c.strength < 1), default=0)
    pool = [c for c in candidates if not c.strength or c.strength >= strongest * 0.6]
    if not pool:
        return []
    best = max(pool, key=lambda c: (c.strength, c.priority))
    mark(pool, "scope")
    leading = terms[best.identity]
    if leading and not q.cross_scope:
        context = q.context([terms[c.identity] for c in candidates], leading)
        if context:
            pool = [c for c in pool if context <= terms[c.identity] or c.strength >= 1]
            # A common heading on its own does not support a different, long
            # question about that collection. Avoid returning a page of it.
            if (
                len(pool) >= 4
                and not q.codes
                and not q.names
                and len(q.terms) >= len(context) + 4
            ):
                pool = [c for c in pool if terms[c.identity] != context or c.strength >= 1]
        if q.multiple and not q.history and context and not q.codes:
            # A shared topic alone does not answer either half of a compound question.
            # Keep it unless two different passages supply distinct additional cues.
            common = (
                frozenset.intersection(*(terms[c.identity] for c in pool))
                if pool
                else frozenset()
            )
            topics = {terms[c.identity] - common for c in pool}
            if common and len(topics - {frozenset()}) >= 2:
                pool = [c for c in pool if terms[c.identity] != common or c.strength >= 1]
        if not q.multiple and not q.history:
            # A strict subset often names only the same project, or the same
            # person without the qualifying role. Do not fill the page with it.
            pool = [c for c in pool if not terms[c.identity] < leading or c.strength >= 1]

    if isinstance(q, QuestionTerms):
        pool = [c for c in pool if c.strength >= 1 or q.admissible(c.excerpt)]
    mark(pool, "revision")
    if not q.history:
        revisions = [c for c in pool if c.state > 0]
        pool = [
            c
            for c in pool
            if not any(
                c.state < r.state
                and (c.state < 0 or (q.current and c.at < r.at))
                and terms[c.identity]
                and terms[c.identity] <= terms[r.identity]
                for r in revisions
            )
        ]
    elif not q.multiple and any(c.state < 0 for c in pool):
        pool = [c for c in pool if c.state < 0 or c.strength >= 1]

    # Copies with a new preamble have different exact keys. Group only a
    # verified repeated statement, and let its original supply all locators.
    originals = [c for c in pool if not c.forward]
    for c in list(pool):
        if not options.deduplicate or not c.forward:
            continue
        for base in originals:
            if c.repeats(base):
                groups[base.identity].extend(groups[c.identity])
                pool.remove(c)
                break
        else:
            originals.append(c)

    mark(pool, "limit")
    result = []
    covered, channels, states = set(), set(), set()
    while pool and len(result) < limit:

        def rank(c):
            # Add coverage only among supported candidates. Relevance remains
            # primary on single-fact searches and fusion order breaks ties.
            if not options.rerank:
                return (c.strength, c.priority)
            extra = len(terms[c.identity] - covered) if q.multiple and result else 0
            phase = q.history and q.multiple and c.state not in states and c.state != 0
            return (
                int(phase),
                c.affinity,
                c.strength + extra / (1 + len(q.terms)),
                c.state if q.current else 0,
                c.priority,
                c.channel not in channels,
                not c.forward,
                tuple(t in terms[c.identity] for t in q.terms) if q.multiple else (),
            )

        selected = max(pool, key=rank)
        pool.remove(selected)
        covered.update(terms[selected.identity])
        channels.add(selected.channel)
        states.add(selected.state)
        result.append(selected)
    return [_with_copies(c, groups[c.identity]) for c in result]


def _with_copies(winner, group):
    return replace(winner.hit, copies=tuple(c.hit.item for c in group if c is not winner))


def _diversify(candidates: list[_Candidate]) -> None:
    """Reserve a place for each distinct discussion before filling from repeats."""
    first = {}
    for candidate in candidates:
        first.setdefault(candidate.pattern, candidate.hit.item)
    if len(first) == len(candidates):
        return
    leaders = set(first.values())
    if any(c.opening for c in candidates):
        # A repeated opening can have a different answer. Space the results
        # apart within the same relevance tier, never merge their receipts.
        candidates.sort(key=lambda c: (c.strength, c.hit.item in leaders), reverse=True)
    else:
        candidates.sort(
            key=lambda c: (c.strength, c.affinity, c.state, c.hit.item in leaders), reverse=True
        )


def _ranked(groups, options):
    """Within a relevance tier retain the provider's fused (or dated) order."""
    result = []
    for group in groups.values():
        # Prefer a verifiable turn among equally relevant copies. Never borrow
        # the segment, offset or role from a different item.
        winner = max(group, key=lambda c: (c.strength, c.affinity, c.priority, c.located))
        result.append(winner)
    if options.rerank and any(c.support or c.affinity for c in result):
        result.sort(
            key=lambda c: (c.strength, c.affinity, c.state, c.support, c.priority), reverse=True
        )
    else:
        result.sort(key=lambda c: (c.strength, c.priority), reverse=True)
    if options.rerank and options.deduplicate:
        _diversify(result)
    return [_with_copies(c, groups[c.identity]) for c in result]


_MAX_PARTS = 8
_MAX_WINDOW = 480


def _continuity(source: Source, matches) -> tuple[str, int]:
    """Count independently worded turns supporting the topic, not session length."""
    turns = {}
    for _, index, _ in matches:
        turn = source.turns[index]
        if turn and turn.id not in turns:
            text = " ".join(source.parts[index][:128].casefold().split())
            turns[turn.id] = re.sub(r"\d+", "#", text)[:32]
            if len(turns) >= _MAX_PARTS:
                break
    opening = next(iter(turns.values()), "")
    return opening if len(opening) >= 12 else "", max(0, len(set(turns.values())) - 1)


def _identity(source: Source, index: int):
    if source.independent:
        return None
    if not source.raw:
        return evidence_key([source.parts[index]]) if index in source.quotes else None
    if source.turns and source.turns[index]:
        body = tuple(
            (turn.role, turn.offset, text)
            for text, turn in zip(source.parts, source.turns)
            if turn
        )
        if len({t.id for t in source.turns if t}) > 1:
            # An identical prompt can have different replies, even replies that omit the cue.
            return body
        return evidence_key(text for _, _, text in body)
    return evidence_key(source.parts[source.title_count :])


def _nearby(source: Source, head: int) -> list[int]:
    """Stay in this dialogue, near the match, without pulling in a fresh topic."""
    anchor = source.turns[head]
    if not anchor:
        return []
    positions = []
    for i in range(head + 1, min(head + 5, len(source.parts))):
        turn = source.turns[i]
        if not turn or turn.role == anchor.role:
            break
        positions.append(i)
    return positions


def _bounds(text: str, remaining: int, span: tuple[int, int] | None) -> tuple[int, int]:
    size = min(_MAX_WINDOW, len(text), remaining)
    start = 0
    if span:
        left, right = span
        start = min(len(text) - size, max(0, left - max(0, size - (right - left)) // 2))
    return start, start + size


def _paired_ranges(hit: Hit, source: Source, query: PassageQuery, remaining: int, total: int):
    head, reply = hit.parts
    left, right = source.parts[head], source.parts[reply]
    needed = [cue.search(right) for cue in query.cues if not cue.search(left)]
    if not needed or any(m is None for m in needed):
        return ()
    focus = min(m.start() for m in needed), max(m.end() for m in needed)
    required = focus[1] - focus[0]
    first = hit.span[1] - hit.span[0]
    remaining = min(total, max(remaining, required + first))
    if required + first > remaining or required > _MAX_WINDOW:
        return ()
    left_size = min(remaining - required, max(remaining // 2, first, remaining - len(right)))
    part = _bounds(left, left_size, hit.span)
    other = _bounds(right, remaining - (part[1] - part[0]), focus)
    return ((head, *part), (reply, *other))


def _budget(
    hits: list[Hit],
    entries: Mapping[str, _Entry],
    total: int,
    query: PassageQuery,
    *,
    share: bool = False,
) -> list[Hit]:
    """Cut on evidence boundaries, centering a clipped passage on its exact cue."""
    result = []
    for position, hit in enumerate(hits):
        if total <= 0:
            break
        remaining = total
        if share:
            # Unused characters roll forward. Never split a mandatory anchor.
            required = hit.span[1] - hit.span[0] if hit.span else 1
            remaining = min(total, max(required, total // (len(hits) - position)))
        if hit.part is None:
            # Vector chunk coordinates can use a different partition from lexical parts.
            source = entries[hit.item].source
            chunk = hit.vector.get("chunk")
            lengths = source.vector_lengths
            count = len(lengths) if lengths else len(source.parts)
            if type(chunk) is not int or not 0 <= chunk < count:
                continue
            size = lengths[chunk] if lengths else len(source.parts[chunk])
            end = min(remaining, _MAX_WINDOW, size)
            if end:
                result.append(replace(hit, ranges=((chunk, 0, end),)))
                total -= end
            continue
        source = entries[hit.item].source
        if hit.paired:
            pair = _paired_ranges(hit, source, query, remaining, total)
            if pair:
                result.append(replace(hit, ranges=pair))
                total -= sum(end - start for _, start, end in pair)
            continue
        ranges = []
        for i in hit.parts:
            span = hit.span if i == hit.part else None
            if remaining < 1 or (span and remaining < min(span[1] - span[0], _MAX_WINDOW)):
                break
            size = remaining
            if share and span and len(hit.parts) > 1:
                # Reserve only useful space for the supporting turn. A repeated
                # keyword alone should never displace the primary evidence.
                reply = source.parts[hit.parts[1]]
                if not query.phrase.fullmatch(reply.strip()):
                    size = max(remaining // 2, span[1] - span[0], remaining - len(reply))
            start, end = _bounds(source.parts[i], size, span)
            ranges.append((i, start, end))
            remaining -= end - start
            total -= end - start
        if ranges:
            result.append(replace(hit, parts=tuple(r[0] for r in ranges), ranges=tuple(ranges)))
    return result


class Selection:
    """A transient request. No query, permission or evidence decision survives it."""

    def __init__(
        self, query: str, limit: int, policy: EvidencePolicy, trace: dict[str, Any] | None
    ):
        self.policy = policy
        self.task = ContextIntent.parse(query.strip(), policy.context_type, policy.intent)
        self.query = PassageQuery(self.task.query)
        self.limit = limit
        self.trace = trace
        self.pool: dict[str, _Candidate] = {}
        q = self.query.question
        if q and policy.revision != "auto":
            q.current = policy.revision == "current"
            q.history = policy.revision == "history"
        if trace is not None:
            trace.update(
                limit=limit,
                pool={},
                probes=[],
                isQuestion=bool(q),
                terms=list(q.terms) if q else list(self.query.words),
                multiple=bool(q and q.multiple),
                current=bool(q and q.current),
                history=bool(q and q.history),
                context_type=self.task.context_type,
                intent=self.task.intent,
            )
        self.needle = ""
        if self.query.near:
            self.needle = self.query.term[0]
        elif not q and self.query.words:
            word = max(self.query.words, key=len)
            if word.isascii():
                self.needle = word.casefold()

    def probe(self, body: str) -> bool:
        return not self.needle or self.needle in body

    def _exchange(self, source: Source):
        """Accept a split cue only in an immediate, fully cited question/reply pair."""
        cues = self.query.cues
        if len(cues) < 2:
            return
        for i, turn in enumerate(source.turns[:-1]):
            other = source.turns[i + 1]
            if (
                not turn
                or not other
                or turn.id == other.id
                or turn.role == other.role
                or turn.role == "assistant"
                or other.role == "user"
                or other.offset >= _MAX_WINDOW
            ):
                continue
            left, right = source.parts[i : i + 2]
            found = [cue.search(left) for cue in cues]
            if not any(found) or all(found):
                continue
            reply = [cue.search(right) for cue, match in zip(cues, found) if not match]
            if not all(reply) or other.offset + max(m.end() for m in reply) > _MAX_WINDOW:
                continue
            start = min(m.start() for m in found if m)
            end = max(m.end() for m in found if m)
            if end - start <= MAX_TOPIC_SPAN:
                yield ((1.5, 1, 0, True, self.task.focus(right), 0, -i), i, (1.5, start, end))

    def _match(self, key: str, source: Source, at: str) -> _Candidate | None:
        query = self.query
        q = query.question
        matches = []
        for i, text in enumerate(source.parts):
            span = query.locate(text, source.title)
            if not span:
                continue
            state = _revision(query, source.title, text, span)
            if q and q.current and state < 0:
                continue
            located = bool(source.turns and source.turns[i])
            context = 0
            if self.policy.rerank and located and not q and not state:
                context = min(120, len(text) - (span[2] - span[1]))
            tie = i if state > 0 and located and not (q and q.history) else -i
            rank = (
                span[0],
                int(i >= source.title_count),
                state,
                located,
                self.task.focus(text) if len(source.parts) > 1 else 0,
                context,
                tie,
            )
            matches.append((rank, i, span))
        # A heading cannot suppress the conversation that supports it.
        split = False
        if self.task.intent == "continue" and not q and source.raw and source.turns:
            located_matches = [m for m in matches if source.turns[m[1]]]
            if located_matches:
                matches = located_matches
            elif exchange := list(self._exchange(source)):
                matches, split = exchange, True
        if not matches:
            return None
        rank, head, span = max(matches)
        strength, _, revision, located, *_ = rank
        title = source.title
        priority = revision
        if title and query.locate(title):
            priority += 1 + int(title.casefold() == query.term.casefold())
        text = source.parts[head]
        excerpt = excerpt_of(text, query.term, span)
        state = _state(title, excerpt) if q else revision
        forward = bool(
            q
            and (
                _FORWARD.search(title)
                or _FORWARD.search(text[:12])
                or _ARCHIVE.search(title)
                or _ARCHIVE.search(text[:12])
            )
        )
        additional = []
        if (located and (not q or q.multiple)) or not source.raw:
            cutoff = strength * (0.6 if q else 1)
            additional = [i for score, i, _ in matches if score[0] >= cutoff and i != head]
        if located and self.task.intent in ("continue", "review", "research"):
            neighbors = _nearby(source, head)
            if q and q.current:
                neighbors = [i for i in neighbors if _state(title, source.parts[i]) >= 0]
            if split:
                additional = [head + 1]
            else:
                additional.extend(neighbors)
                # Once the topic has a verbatim, non-path anchor, exact directory
                # references can support the same work. A path alone never qualifies.
                if self.task.intent == "continue" and query.component:
                    additional.extend(
                        i
                        for i, part in enumerate(source.parts)
                        if i != head and source.turns[i] and query.component.search(part)
                    )
                additional.sort(key=lambda i: self.task.focus(source.parts[i]), reverse=True)
        turns = {}
        parts = []
        for i in (head, *additional):
            if located:
                link = source.turns[i]
                if not link or link.id in turns:
                    continue
                turns[link.id] = link.role
            parts.append(i)
            if len(parts) == _MAX_PARTS:
                break
        roles = len(set(turns.values()))
        support = 0
        if len(turns) > 1 and self.policy.rerank:
            support = min(len(turns), 3) - 1 + int(roles > 1)
        evidence = "\n".join(source.parts[i][:_MAX_WINDOW] for i in parts)
        affinity = self.task.score(
            evidence,
            title=title,
            context_types=source.context_types,
            raw=source.raw,
            quote=head in source.quotes,
            turns=len(turns),
            roles=roles,
        )
        if affinity < 0:
            return None
        # A continuation needs all cues, which may occur in another order or
        # across a verified exchange. An exact repetition gets no phrase bonus.
        opening = ""
        if self.policy.rerank and self.task.intent == "continue" and not q and strength >= 1.5:
            strength = 3
            if located:
                opening, continuity = _continuity(source, matches)
                if self.task.looks_back(evidence):
                    # Repeated mentions of the requested history in a lookup
                    # report should not simulate progress on the work itself.
                    affinity = min(affinity, 2)
                elif affinity:
                    affinity += continuity
        key_parts = _identity(source, head) if self.policy.deduplicate else None
        hit = Hit(key, head, parts=tuple(parts), span=span[1:], paired=split)
        return _Candidate(
            strength,
            priority,
            key_parts,
            hit,
            excerpt,
            located,
            affinity,
            title,
            source.channel,
            at,
            state,
            forward,
            support,
            opening,
        )

    def text(self, sources: Iterable[tuple[str, Source, str]]) -> list[Hit]:
        start = monotonic()

        def candidates():
            for key, source, at in sources:
                if candidate := self._match(key, source, at):
                    yield candidate

        def rank(c):
            if not self.policy.rerank:
                return (c.strength, c.at)
            return (c.strength, c.affinity, c.state, c.support, c.priority, c.located)

        depth = max(60, self.limit * 3)
        # Reserve a path for distinct evidence before enforcing the candidate
        # ceiling. Keep only a bounded number of copies for provenance.
        representatives = {}
        if self.policy.deduplicate:
            # Group in one scan so a later, better copy can replace a weaker one.
            copies = {}

            def trim():
                if self.task.intent == "continue" and self.policy.rerank:
                    retained = sorted(representatives.values(), key=rank, reverse=True)
                    _diversify(retained)
                    retained = retained[:depth]
                else:
                    retained = nlargest(depth, representatives.values(), key=rank)
                representatives.clear()
                representatives.update((c.identity, c) for c in retained)
                for key in list(copies):
                    if key not in representatives:
                        del copies[key]

            for c in candidates():
                if len(representatives) >= 2 * depth:
                    trim()
                previous = representatives.get(c.identity)
                if previous is None:
                    representatives[c.identity] = c
                    continue
                if rank(c) > rank(previous):
                    representatives[c.identity], c = c, previous
                group = copies.setdefault(c.identity, [])
                if len(group) < depth:
                    group.append(c)
            trim()
            top = list(representatives.values())
            extra = [c for winner in top for c in copies.get(winner.identity, ())]
            top.extend(extra[:depth])
        else:
            top = nlargest(depth, candidates(), key=rank)
        self.pool = {c.hit.item: c for c in top}
        if self.trace is not None:
            self.trace["probes"].append(
                dict(origin="text", count=len(top), ms=round((monotonic() - start) * 1000, 2))
            )
        return [c.hit for c in top]

    def finish(
        self,
        hits: list[Hit],
        entries: Mapping[str, _Entry],
        scope: Mapping[str, str],
        *,
        reorder: Callable[[list[Hit]], list[Hit]] | None = None,
    ) -> list[Hit]:
        groups = {}
        semantic = []
        q = self.query.question
        for hit in hits:
            if hit.item not in self.pool:
                entry = entries.get(hit.item)
                # A vector score alone cannot establish a mixed-script identifier.
                if (
                    self.query.mixed
                    or (q and (q.codes or q.current or q.history))
                    or (isinstance(q, QuestionTerms) and q.quantity)
                ):
                    continue
                if not entry or entry.revision != scope.get(hit.item):
                    continue
                source = entry.source
                if (
                    self.task.score(
                        "",
                        title=source.title,
                        context_types=source.context_types,
                        raw=source.raw,
                        quote=False,
                        turns=int(any(source.turns)),
                        roles=0,
                    )
                    < 0
                ):
                    continue
                semantic.append(hit)
                continue
            c = self.pool[hit.item]._replace(hit=hit)
            groups.setdefault(c.identity, []).append(c)
            if self.trace is not None:
                self.trace["pool"][hit.item] = dict(
                    strength=c.strength,
                    priority=c.priority,
                    state=c.state,
                    origin="hybrid" if hit.vector else "text",
                    reason="copy",
                    excerpt=c.excerpt,
                )
        if q:
            selected = _question_results(
                self.query,
                groups,
                len(hits) if reorder is not None else self.limit,
                self.policy,
                self.trace,
            )
        else:
            ranked = _ranked(groups, self.policy)
            selected = ranked if reorder is not None else ranked[: self.limit]
            if self.trace is not None:
                for hit in ranked:
                    self.trace["pool"][hit.item]["reason"] = "limit"
        candidates = selected + semantic
        if reorder is not None:
            candidates = reorder(candidates)
        selected = _budget(
            candidates[: self.limit],
            entries,
            self.policy.max_chars,
            self.query,
            share=self.task.intent == "continue",
        )
        if self.trace is not None:
            for i, hit in enumerate(selected, 1):
                row = self.trace["pool"].setdefault(
                    hit.item, dict(strength=0, priority=0, state=0, origin="hybrid", excerpt="")
                )
                row.update(rank=i, reason="returned")
                for item in hit.copies:
                    self.trace["pool"][item].update(reason="copy", representative=hit.item)
        return selected
