"""Apply a retrieval pipeline to an existing journal snapshot."""

from __future__ import annotations

import json
import math
import sqlite3
from contextlib import contextmanager
from dataclasses import replace
from numbers import Real
from typing import Any, Iterator

from . import storage
from .model import Segment, stamp
from .retrieval import RankedCandidate, Reranker, RetrievalPipeline, _reciprocal, _Routes


@contextmanager
def _callback() -> Iterator[None]:
    token = storage.PROCESSING.set(True)
    try:
        yield
    finally:
        storage.PROCESSING.reset(token)


def _item(stream: str, source: str, part: int) -> str:
    # Keep arbitrary source names distinct across streams and multi-part records.
    return json.dumps([stream, source, part], ensure_ascii=False, separators=(",", ":"))


class Search:
    """One read. Keep callbacks, ranks and source IDs local to its snapshot."""

    def __init__(
        self,
        pipeline: RetrievalPipeline,
        ranking: str | None,
        reranker: Reranker | None,
    ) -> None:
        if not isinstance(pipeline, RetrievalPipeline):
            raise TypeError("Expected a RetrievalPipeline")
        if reranker is not None:
            if not callable(reranker):
                raise TypeError("reranker must be callable")
            if pipeline.ranker is not None:
                raise ValueError("Choose either pipeline.ranker or reranker")
        self.pipeline = pipeline if ranking is None else replace(pipeline, ranking=ranking)
        self.reranker = reranker
        self.reorder = self.pipeline.reorders or reranker is not None
        self.routes = (
            _Routes()
            if self.pipeline.ranking == "fusion" or self.pipeline.ranker is not None
            else None
        )
        self.positions: dict[str, int] = {}

    def restrict(
        self, db: sqlite3.Connection, query: str, where: str, params: list[Any]
    ) -> str:
        # Only an explicit provider needs the full map. SQL still applies the
        # original filters before text, similarity, neighbours or citations.
        sql = "SELECT s.rowid,s.stream,s.source,s.part,s.version FROM segments s WHERE "
        revisions, rowids = {}, {}
        order = " ORDER BY s.finish DESC,s.stream DESC,s.source DESC,s.part DESC"
        for rowid, stream, source, part, version in db.execute(sql + where + order, params):
            key = _item(stream, source, part)
            revisions[key] = str(version)
            rowids[key] = rowid
        if not revisions:
            return ""
        with _callback():
            keys = self.pipeline.shortlist(query, revisions)
        if not keys:
            return ""
        self.positions = {key: i for i, key in enumerate(keys, 1)}
        if len(keys) == len(revisions):
            return where
        params.append(json.dumps([rowids[key] for key in keys]))
        return where + " AND s.rowid IN (SELECT value FROM json_each(?))"

    def order(self, query: str, segments: list[Segment]) -> list[Segment]:
        if not segments:
            return []
        with _callback():
            if self.pipeline.reorders:
                rows = self._candidates(segments)
                by_id = {row.item: s for row, s in zip(rows, segments)}
                segments = [by_id[key] for key in self.pipeline.order(query, rows)]
            if self.reranker is not None:
                segments.sort(key=self._score, reverse=True)
        return segments

    def _candidates(self, segments: list[Segment]) -> list[RankedCandidate]:
        rows = []
        routes = self.routes
        for i, s in enumerate(segments, 1):
            address = s.ref.stream, s.ref.source, s.part
            key = _item(*address)
            text = routes.text.get(address) if routes and routes.text is not None else i
            vector = routes.semantic.get(address) if routes else None
            rows.append(
                RankedCandidate(
                    key,
                    stamp(s.end),
                    self.positions.get(key),
                    text,
                    vector,
                    i,
                    tuple(p.stage for p in s.points),
                )
            )
        if routes and routes.text is not None:

            def score(row: RankedCandidate) -> float:
                return sum(
                    _reciprocal(n) for n in (row.text_rank, row.vector_rank) if n is not None
                )

            fused = sorted(rows, key=score, reverse=True)
            ranks = {row.item: i for i, row in enumerate(fused, 1)}
            return [replace(row, fusion_rank=ranks[row.item]) for row in rows]
        return rows

    def _score(self, segment: Segment) -> float:
        assert self.reranker is not None
        score = self.reranker(segment)
        if not isinstance(score, Real) or not math.isfinite(score):
            raise ValueError("reranker must return a finite number")
        return score
