"""Reusable retrieval over prepared evidence. See docs/integrations.md.

A passage is located by source, revision and position, never by matching display text.
The host owns permission checks. Only its current subset participates in ranking.
"""

from __future__ import annotations

import heapq
import logging
import math
import re
from collections import Counter, OrderedDict
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, replace
from hashlib import sha256
from numbers import Real
from time import monotonic
from typing import TYPE_CHECKING, Any, Callable, Iterable, Mapping, Sequence

from .model import Time, stamp
from .retrieval import RankedCandidate, RetrievalPipeline, _lexical, _reciprocal, _terms, tokens

if TYPE_CHECKING:
    from .evidence import EvidencePolicy
    from .vectors import VectorCollection

_CODE = re.compile(r"[a-z0-9_]+(?:[.-][a-z0-9_]+)*")
_TAG = re.compile(r"[#＃@][\w-]+(?:\.[\w-]+)*")
_WRAPPED_ID = re.compile(rf"[^\w#＃@/\\]*({_TAG.pattern}|{_CODE.pattern})[^\w#＃@/\\]*")
_LINK = re.compile(
    r"(?<![a-z0-9_.-])(?:[a-z]+://|[a-z0-9.+_-]+@|(?:[a-z0-9-]+\.)+[a-z]{2,})"
    r"""[^\s<>"'，。！？]*"""
)
_DATE = re.compile(r"(?:19|20)\d{2}(?:[-./]\d{1,2}(?:[-./]\d{1,2})?)?")
_WINDOW = 48
_RAW_WINDOW = 8
_EVIDENCE = 3
_COLD_TIMEOUT = 3.5
_TIMEOUT = 0.8
_MAX_TERMS = 100_000  # Bound retained term counts across prepared passages.
_BLOCK_SIZE = 128
_SHORT_TEXT = 256
_Key = tuple[tuple[str, bool, str], str, int]
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Turn:
    """Identity of an original utterance. Windows of one turn share its ID."""

    id: str
    role: str
    offset: int = 0


@dataclass(frozen=True)
class Source:
    """Dated passages in citation order, with an optional stable tie breaker."""

    at: Time
    parts: tuple[str, ...]
    order: str = ""
    raw: bool = False
    title: str = ""
    title_count: int = 0
    turns: tuple[Turn | None, ...] = ()
    independent: bool = False
    channel: str = ""
    quotes: frozenset[int] = frozenset()
    context_types: frozenset[str] = frozenset()
    vector_lengths: tuple[int, ...] = ()
    stages: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.stages, tuple) or any(
            not isinstance(s, str) for s in self.stages
        ):
            raise ValueError("Expected a tuple of stage names")
        if any(type(n) is not int or n <= 0 for n in self.vector_lengths):
            raise ValueError("Invalid vector chunk size")
        if self.turns and len(self.turns) != len(self.parts):
            raise ValueError("Expected one locator per passage")
        if not 0 <= self.title_count <= len(self.parts) or any(
            not 0 <= i < len(self.parts) for i in self.quotes
        ):
            raise ValueError("Invalid passage position")
        if any(t is not None and (not t.id or t.offset < 0) for t in self.turns):
            raise ValueError("Invalid turn locator")


@dataclass(frozen=True)
class Hit:
    """The text and vector routes can identify different positions in one source."""

    item: str
    part: int | None
    vector: Mapping[str, Any] | None = None
    parts: tuple[int, ...] = ()
    span: tuple[int, int] | None = None
    copies: tuple[str, ...] = ()
    ranges: tuple[tuple[int, int, int], ...] = ()
    paired: bool = False


@dataclass(frozen=True)
class _Entry:
    revision: str
    order: tuple[str, bool, str]
    parts: tuple[str, ...] | None
    body: str
    source: Source

    @classmethod
    def prepare(cls, source: Source, revision: str, item: str) -> _Entry:
        parts = tuple(part.casefold() for part in source.parts)
        body = "\0".join(parts)
        # Long originals need only one copy. Preserve embedded separators verbatim.
        packed = source.raw and parts and not any("\0" in p for p in parts)
        order = (stamp(source.at), not source.raw, source.order or item)
        return cls(revision, order, None if packed else parts, body, source)

    @property
    def short(self) -> bool:
        return self.parts is None and len(self.body) <= _SHORT_TEXT

    def passages(self) -> Sequence[str]:
        return self.parts if self.parts is not None else self.body.split("\0")

    def literal(self, term: str, token: re.Pattern[str] | None) -> tuple[int, ...]:
        found = []
        if _contains(self.body, term):
            parts = self.passages()
            for i in reversed(range(len(parts))):
                text = parts[i]
                if term in text and (
                    token is None
                    or any(
                        m[0] == term or m[0].rstrip(".,;:!?") == term
                        for m in token.finditer(text)
                    )
                ):
                    found.append(i)
                    if len(found) == _EVIDENCE:
                        break
        return tuple(found)


@dataclass(frozen=True)
class _Block:
    """A negative probe can skip short entries, never establish a match."""

    items: list[str]
    separate: list[str]
    text: str

    @classmethod
    def pack(cls, items: list[str], entries: dict[str, _Entry]) -> _Block:
        short, separate = [], []
        for item in items:
            body = entries[item].body
            if entries[item].short:
                short.append(body)
            else:
                separate.append(item)
        return cls(items, separate, "\0".join(short))


def _token(term: str) -> re.Pattern[str] | None:
    if _TAG.fullmatch(term):
        return _TAG
    if _LINK.fullmatch(term):
        return _LINK
    if (
        _CODE.fullmatch(term)
        and not _DATE.fullmatch(term)
        and ("_" in term or any(c.isdigit() for c in term))
    ):
        return _CODE
    return None


def _search_term(query: str) -> str:
    term = query.strip().casefold()
    wrapped = _WRAPPED_ID.fullmatch(term)
    if wrapped and _token(wrapped[1]) is not None:
        return wrapped[1]
    return term


def semantic_query(term: str) -> bool:
    """Use hybrid retrieval for acronyms, dates and mixed questions."""
    return (
        2 <= len(term) <= 160
        and _token(_search_term(term)) is None
        and not term.startswith(("#", "＃", "@", '"', "“", "'", "‘"))
        and "://" not in term
        and sum(c.isalnum() for c in term) >= 2
        and (bool(tokens(term)) or (term.isascii() and term.isalpha() and term.isupper()))
    )


def _contains(text: str, term: str) -> bool:
    # On long multilingual strings, single-character searches can rule out a
    # phrase or skip an impossible prefix before checking the full substring.
    if len(text) < 512 or len(term) < 2 or text.isascii():
        return term in text
    first = text.find(term[0])
    if first < 0:
        return False
    offset = len(term) - 1
    last = text.find(term[-1], first + offset)
    return last >= 0 and text.find(term, last - offset) >= 0


def _coverage(text: str, terms: tuple[str, ...], minimum: int) -> int:
    found = 0
    for i, term in enumerate(terms):
        if _contains(text, term):
            found += 1
        elif found + len(terms) - i <= minimum:
            return 0
    return found


def _vector_hits(
    vectors: VectorCollection, term: str, scope: Mapping[str, str], limit: int, deadline: float
) -> list[dict[str, Any]]:
    if monotonic() >= deadline:
        return []
    try:
        rows = vectors.query(term, allowed=scope, limit=max(12, limit))
        return rows if monotonic() <= deadline else []
    except PermissionError:
        raise
    except (OSError, RuntimeError, ValueError) as error:
        _LOG.warning("%s", type(error).__name__)
        return []


class PassageIndex:
    """Keep one revision per source. Sync and search serially within one owner."""

    def __init__(self) -> None:
        self._entries: dict[str, _Entry] = {}
        self._rank: dict[str, int] = {}
        self._blocks: list[_Block] = []
        self._packed: dict[str, str] = {}
        self._revisions: dict[str, str] = {}
        self._query = b""
        self._literal: dict[str, tuple[int, ...]] = {}
        self._overlap: dict[str, tuple[int, int]] = {}
        self._counts: OrderedDict[tuple[str, int], Counter[str]] = OrderedDict()
        self._size = 0
        self._closed = False
        self._pool: ThreadPoolExecutor | None = None
        self._inflight: Future[list[dict[str, Any]]] | None = None
        self._cold = True

    def sync(self, revisions: Mapping[str, str], load: Callable[[str], Source]) -> None:
        """Atomically replace the visible set. Load only changed revisions."""
        if self._closed:
            raise RuntimeError("Passage index is closed")
        current = {}
        # Snapshot order breaks ties when two sources supply the same date and order.
        reorder = list(self._entries) != list(revisions)
        invalid = self._entries.keys() - revisions.keys() if reorder else set()
        for item, revision in revisions.items():
            entry = self._entries.get(item)
            if entry is None or entry.revision != revision:
                updated = _Entry.prepare(load(item), revision, item)
                if entry is not None:
                    invalid.add(item)
                    reorder = reorder or entry.order != updated.order
                entry = updated
            current[item] = entry
        if invalid:
            for item in invalid:
                self._literal.pop(item, None)
                self._overlap.pop(item, None)
            for key in list(self._counts):
                if key[0] in invalid:
                    self._size -= len(self._counts.pop(key)) + 1
        if reorder:
            ordered = sorted(current, key=lambda item: current[item].order, reverse=True)
            self._rank = {item: rank for rank, item in enumerate(ordered)}
            self._blocks = (
                [
                    _Block.pack(ordered[i : i + _BLOCK_SIZE], current)
                    for i in range(0, len(ordered), _BLOCK_SIZE)
                ]
                if len(ordered) >= _BLOCK_SIZE
                else []
            )
            self._revisions = dict(revisions)
            self._packed = {
                key: entry.revision for key, entry in current.items() if entry.short
            }
        elif invalid:
            for item in invalid:
                self._revisions[item] = current[item].revision
                if current[item].short:
                    self._packed[item] = current[item].revision
                else:
                    self._packed.pop(item, None)
            if self._blocks:
                for i in {self._rank[k] // _BLOCK_SIZE for k in invalid}:
                    self._blocks[i] = _Block.pack(self._blocks[i].items, current)
        self._entries = current

    def close(self) -> None:
        if self._inflight is not None:
            self._inflight.cancel()
            self._inflight = None
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None
        self._entries.clear()
        self._rank.clear()
        self._blocks.clear()
        self._revisions.clear()
        self._packed.clear()
        self._literal.clear()
        self._overlap.clear()
        self._query = b""
        self._counts.clear()
        self._size = 0
        self._closed = True

    def _words(self, item: str, part: int, text: str) -> Counter[str]:
        # Index terms lazily. A literal lookup never needs the full token inventory.
        key = (item, part)
        counts = self._counts.get(key)
        if counts is not None:
            self._counts.move_to_end(key)
            return counts
        counts = Counter(_terms(text))
        if len(counts) < _MAX_TERMS:
            self._counts[key] = counts
            self._size += len(counts) + 1
            while self._size > _MAX_TERMS:
                self._size -= len(self._counts.popitem(last=False)[1]) + 1
        return counts

    def _matches(
        self,
        item: str,
        entry: _Entry,
        parts: Sequence[str],
        terms: tuple[str, ...],
        minimum: int,
    ) -> Iterable[tuple[int, Counter[str]]]:
        if entry.parts is not None:
            for part, text in enumerate(parts):
                if any(t in text for t in terms):
                    counts = self._words(item, part, text)
                    if any(t in counts for t in terms):
                        yield part, counts
            return

        # Long originals can have hundreds of similar windows. Check all positions
        # cheaply, then tokenize the strongest ones until enough really match.
        ranked = [
            (n, i) for i, text in enumerate(parts) if (n := _coverage(text, terms, minimum))
        ]
        matched = 0
        for _, part in sorted(ranked, reverse=True):
            counts = self._words(item, part, parts[part])
            if sum(t in counts for t in terms) >= minimum:
                yield part, counts
                matched += 1
                if matched == _RAW_WINDOW:
                    break

    def _visible(
        self, allowed: Mapping[str, str], probe: Callable[[str], int]
    ) -> Iterable[str]:
        items: Iterable[str] = self._rank
        if len(allowed) * 4 < len(self._rank):
            items = sorted((i for i in allowed if i in self._rank), key=self._rank.__getitem__)
        # Short originals can share a probe only if all their revisions are visible.
        # Every candidate, including separately stored readings, gets a direct check.
        elif (
            self._blocks
            and self._packed
            and type(allowed) is dict
            and (self._revisions == allowed or self._packed.items() <= allowed.items())
        ):
            items = (
                item
                for block in self._blocks
                for item in (
                    block.items if block.text and probe(block.text) else block.separate
                )
            )
        for item in items:
            if allowed.get(item) == self._entries[item].revision:
                yield item

    def search(
        self, query: str, *, allowed: Mapping[str, str], limit: int = 10, exact: bool = False
    ) -> list[Hit]:
        """Prefer literal matches in the newest evidence. Never fill a page with duplicates."""
        if self._closed:
            raise RuntimeError("Passage index is closed")
        term = _search_term(query)
        if not term or not allowed or limit <= 0:
            return []
        token = _token(term)
        literal_only = exact or token is not None or not semantic_query(term)
        # Reuse only per-source text probes, never permissions, rankings or query text.
        digest = sha256(term.encode("utf-8", "surrogatepass")).digest()
        if digest != self._query:
            self._literal.clear()
            self._overlap.clear()
            self._query = digest
        direct = []
        for item in self._visible(allowed, lambda text: _contains(text, term)):
            entry = self._entries[item]
            if item not in self._literal:
                self._literal[item] = entry.literal(term, token)
            parts = self._literal[item]
            if parts:
                direct.append(Hit(item, parts[0], parts=parts))
                if len(direct) == limit:
                    return direct
        if direct or literal_only:
            return direct
        return self._related(term, allowed, limit)

    def _shortlist(
        self,
        allowed: Mapping[str, str],
        terms: tuple[str, ...],
        minimum: int,
        window: int,
    ) -> Iterable[tuple[str, _Entry]]:
        candidates: list[tuple[int, int, str, _Entry]] = []
        required = minimum
        unchecked = len(terms) + 1, 0
        miss = minimum, 0

        # The cutoff rises as the shortlist fills. Probe each block at that cutoff.
        eligible = self._visible(allowed, lambda text: _coverage(text, terms, required))
        for position, item in enumerate(eligible):
            entry = self._entries[item]
            # A failed probe only rules out that cutoff. A different authorized
            # subset (or a larger page) can admit the same source on fewer cues.
            cutoff, count = self._overlap.get(item, unchecked)
            if not count and cutoff > required:
                count = _coverage(entry.body, terms, required)
                self._overlap[item] = (required, count) if count else miss
            if count < required:
                continue
            candidate = count, -position, item, entry
            if len(candidates) < window:
                heapq.heappush(candidates, candidate)
            else:
                heapq.heapreplace(candidates, candidate)
            if len(candidates) == window:
                # Earlier sources win ties, so a later one must beat the weakest.
                required = candidates[0][0] + 1
                miss = required, 0
                if required > len(terms):
                    break
        for _, _, item, entry in sorted(candidates, reverse=True):
            yield item, entry

    def _related(self, query: str, allowed: Mapping[str, str], limit: int) -> list[Hit]:
        terms = tokens(query)[:24]
        if len(terms) < 2:
            return []
        minimum = max(2, (len(terms) + 1) // 2)
        words: dict[_Key, Counter[str]] = {}
        frequency: Counter[str] = Counter()
        size = 0
        for item, entry in self._shortlist(allowed, terms, minimum, max(_WINDOW, limit)):
            parts = entry.passages()
            size += len(parts)
            for part, counts in self._matches(item, entry, parts, terms, minimum):
                words[entry.order, item, part] = counts
                frequency.update(t for t in terms if t in counts)
        if not words:
            return []
        _, scores = _lexical(terms, words, words, frequency, size)
        hits: dict[str, list[int]] = {}
        for key in sorted(scores, key=lambda k: (scores[k], k), reverse=True):
            _, item, part = key
            if item not in hits and len(hits) == limit:
                continue
            if (
                len(hits.get(item, ())) < _EVIDENCE
                and sum(t in words[key] for t in terms) >= minimum
            ):
                hits.setdefault(item, []).append(part)
        return [Hit(item, p[0], parts=tuple(p)) for item, p in hits.items()]

    def _valid_chunk(self, item: str, revision: str, chunk: Any) -> bool:
        entry = self._entries.get(item)
        if entry is None or entry.revision != revision:
            return False
        source = entry.source
        chunks = source.vector_lengths or source.parts
        return type(chunk) is int and 0 <= chunk < len(chunks) and bool(chunks[chunk])

    def recall(
        self,
        query: str,
        *,
        allowed: Mapping[str, str],
        versions: Mapping[str, int],
        vectors: VectorCollection | None = None,
        executor: Executor | None = None,
        limit: int = 10,
        minimum: float = -1.0,
        margin: float = 2.0,
        exact: bool = False,
        timeout: float | None = None,
        groups: Mapping[str, str] | None = None,
        policy: EvidencePolicy | None = None,
        trace: dict[str, Any] | None = None,
        pipeline: RetrievalPipeline | None = None,
    ) -> list[Hit]:
        """Fuse evidence and optional vector hits, retaining one result per source.

        Pass only current, authorized fingerprints. The vector route can include
        sources without prepared text. Optional groups associate each original and
        reading for ranking only. Calibration belongs to the selected encoder.
        Configure retrieval before evidence truncation via docs/retrieval-pipeline.md.
        """
        if self._closed:
            raise RuntimeError("Passage index is closed")
        selection = None
        if trace is not None:
            trace.clear()
        if pipeline is None:
            pipeline = RetrievalPipeline()
        if not isinstance(pipeline, RetrievalPipeline):
            raise TypeError("Expected a RetrievalPipeline")
        if pipeline.candidates is not None or pipeline.reorders:
            if exact:
                raise ValueError("Custom strategies require evidence retrieval")
            if policy is None:
                from .evidence import EvidencePolicy

                policy = EvidencePolicy()
        if policy is not None and not exact:
            from .evidence import Selection

            selection = Selection(query, limit, policy, trace)
        term = selection.query.term if selection else query.strip()
        if not term or not allowed or limit <= 0:
            return []
        if (
            type(allowed) is dict
            and type(versions) is dict
            and allowed.keys() <= versions.keys()
        ):
            scope = allowed.copy()
        else:
            scope = {i: r for i, r in allowed.items() if i in versions}
        candidate_ranks = {}
        if pipeline.candidates is not None:
            visible = {
                item: revision
                for item, revision in scope.items()
                if self._revisions.get(item) == revision and item in self._entries
            }
            if not visible:
                return []
            shortlist = pipeline.shortlist(term, visible)
            if not shortlist:
                return []
            scope = {item: scope[item] for item in shortlist}
            candidate_ranks = {item: i for i, item in enumerate(shortlist, 1)}
        groups = groups or {}
        depth = limit * 2 if groups else limit

        task = None
        rows = []
        vector_scope = scope
        if timeout is None:
            timeout = _COLD_TIMEOUT if self._cold else _TIMEOUT
        if (
            vectors is not None
            and pipeline.recall == "hybrid"
            and scope
            and not exact
            and semantic_query(term)
            and timeout > 0
            and (self._inflight is None or self._inflight.done())
        ):
            # Excluded views must not fill the backend's bounded page. The
            # unfiltered, current snapshot needs no per-source Python scan.
            if selection and (
                selection.task.context_type != "auto" or scope != self._revisions
            ):
                vector_scope = {
                    item: revision
                    for item, revision in scope.items()
                    if selection.accepts_vector(self._entries.get(item), revision)
                }
            if vector_scope:
                if executor is None:
                    if self._pool is None:
                        self._pool = ThreadPoolExecutor(1, thread_name_prefix="timem-query")
                    executor = self._pool
                deadline = monotonic() + timeout
                # A backend may mutate or retain its input after a timeout. Keep
                # the authorization snapshot used for validation private.
                task = executor.submit(
                    _vector_hits, vectors, term, vector_scope.copy(), depth, deadline
                )
                self._inflight = task
                self._cold = False
        if selection:
            text = selection.text(
                (key, self._entries[key].source, self._entries[key].order[0])
                for key in self._visible(scope, selection.probe)
                if selection.probe(self._entries[key].body)
            )
        else:
            text = self.search(term, allowed=scope, limit=max(10, depth), exact=exact)
        if task is not None:
            try:
                rows = task.result(timeout=max(0, deadline - monotonic()))
            except FutureTimeout:
                # Keep one slot occupied until the slow call exits. Never enqueue a backlog.
                _LOG.warning("TimeoutError")
            finally:
                if task.done():
                    self._inflight = None
        # Rank unique sources in each route before fusing. Only a matching view
        # may supply a vector location for the selected text evidence.
        hits: dict[str, Hit] = {}
        scores: dict[str, float] = {}
        text_ranks = {}
        for hit in text:
            key = groups.get(hit.item, hit.item)
            if key not in hits:
                hits[key] = hit
                scores[key] = _reciprocal(len(hits))
                if pipeline.reorders:
                    text_ranks[key] = len(hits)
        vector_ranks: dict[str, int] = {}
        for raw in rows:
            row = dict(raw)
            item, value = row.get("item"), row.get("score")
            if type(item) is not str or item not in vector_scope:
                continue
            if isinstance(value, bool) or not isinstance(value, Real):
                continue
            score = float(value)
            key = groups.get(item, item)
            if (
                key in vector_ranks
                or (selection and selection.requires_text and key not in hits)
                or type(row.get("version")) is not int
                or row["version"] != versions[item]
                or (
                    selection
                    and not self._valid_chunk(item, vector_scope[item], row.get("chunk"))
                )
                or not math.isfinite(score)
                or score < minimum
            ):
                continue
            minimum = max(minimum, score - margin)
            vector_ranks[key] = len(vector_ranks) + 1
            if key not in hits:
                hits[key] = Hit(item, None, row)
            elif hits[key].item == item:
                hits[key] = replace(hits[key], vector=row)
            scores[key] = scores.get(key, 0.0) + _reciprocal(len(vector_ranks))
        ordered = [hits[i] for i in sorted(scores, key=scores.__getitem__, reverse=True)]
        if selection is None:
            return ordered[:limit]
        if not pipeline.reorders:
            return selection.finish(ordered, self._entries, scope)

        fusion_ranks = {hit.item: i for i, hit in enumerate(ordered, 1)}

        def reorder(eligible: list[Hit]) -> list[Hit]:
            # Resolve only original, post-filter hits. A callback cannot supply
            # a citation, revive a filtered view or alter any evidence range.
            by_id = {hit.item: hit for hit in eligible}
            records = []
            for item in by_id:
                group = groups.get(item, item)
                records.append(
                    RankedCandidate(
                        item,
                        self._entries[item].order[0],
                        candidate_ranks.get(item),
                        text_ranks.get(group),
                        vector_ranks.get(group),
                        fusion_ranks[item],
                        self._entries[item].source.stages,
                    )
                )
            return [by_id[item] for item in pipeline.order(term, records)]

        return selection.finish(ordered, self._entries, scope, reorder=reorder)
