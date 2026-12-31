"""Exercise the journal through the public SDK, including historical reads."""

import json
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from timem import Conflict, Finding, Memory, Point, RetrievalPipeline, Stream
from timem.passages import PassageIndex, Source

T = datetime(2025, 1, 1, tzinfo=timezone.utc)
DAY = timedelta(days=1)
PROJECT = Stream("project", "chat", rules=(("拍板：", "decision"), ("建议：", "open")))
DECISIONS = RetrievalPipeline(ranking="recent", prefer_stages=("decision",))


def populate(m):
    return [
        m.add([text], stream="project", at=T + i * DAY, observed_at=T + i * DAY, source=str(i))
        for i, text in enumerate(
            (
                "拍板：Atlas 使用 SQLite。",
                "拍板：Atlas 改用 PostgreSQL。",
                "建议：Atlas 可以尝试 MySQL。",
            )
        )
    ]


def test_stage_preference_is_stable_before_limit_and_keeps_original_evidence():
    with Memory(streams=[PROJECT]) as m:
        initial, decision, proposal = populate(m)
        expected = m.search("Atlas")
        assert [s.ref for s in expected] == [proposal, decision, initial]
        assert m.search("Atlas", pipeline=RetrievalPipeline()) == expected
        assert m.search("Atlas", pipeline=DECISIONS) == [expected[1], expected[2], expected[0]]
        assert m.search(
            "Atlas",
            ranking="recent",
            reranker=lambda s: s.points[0].stage == "decision",
            limit=1,
        ) == [expected[1]]
        assert m.search("Atlas", pipeline=DECISIONS, limit=1, as_of=T)[0].ref == initial
        story = m.recall("Atlas", pipeline=DECISIONS, limit=1, budget=40)
        assert story.truncated and len(story.overview) <= 40
        assert story.sources == (decision,)
        assert story.passages[0].link == expected[1].link
        assert story.passages[0].locators == ("$.messages[0]",)
        assert m.get(decision).data["messages"] == [expected[1].points[0].text]
        assert not m.search("Orion", pipeline=DECISIONS)
        assert m.search("Atlas") == expected


def test_default_pipeline_is_per_handle_and_can_be_overridden_without_rebuilding(tmp_path):
    path = tmp_path / "journal.db"
    with Memory(path, streams=[PROJECT], pipeline=DECISIONS) as m:
        _, decision, proposal = populate(m)
        original = m.search("Atlas", limit=1)
        assert original[0].ref == decision
        assert m.search("Atlas", pipeline=RetrievalPipeline(), limit=1)[0].ref == proposal
        assert m.timeline(limit=1)[0].segments[0].ref == proposal
        assert m.search("Atlas", limit=1) == original
        with Memory(path, streams=[PROJECT]) as other:
            assert other.search("Atlas", limit=1)[0].ref == proposal
            assert m.search("Atlas", limit=1) == original
    with pytest.raises(Conflict):
        Memory.from_config({"streams": [{"name": "project", "kind": "chat"}]}, path)


def test_custom_processor_and_multiple_points_annotate_the_whole_segment():
    def process(event, ctx):
        return [
            Finding(
                event.text,
                points=(Point("old", event.text, "a"), Point("signed", event.text, "b")),
            ),
            Finding(event.text + " appendix"),
        ]

    pipeline = RetrievalPipeline(prefer_stages=("signed", "old"))
    with Memory(streams=[Stream("import", processor=process)]) as m:
        src = m.add("Atlas contract", stream="import", at=T)
        m.add("Atlas footnote", at=T + DAY)
        hits = m.search("Atlas", pipeline=pipeline)
        assert len(hits) == 3
        assert (hits[0].ref, hits[0].part) == (src, 0)
        assert [p.locator for p in hits[0].points] == ["a", "b"]
        assert hits[1].text == "Atlas footnote"
        assert m.search("Atlas extra", literal=True, pipeline=pipeline) == []
        assert m.search("Atlas extra", pipeline=pipeline, limit=1)[0] == hits[0]


def test_provider_only_sees_scoped_snapshot_including_previous_versions():
    seen = []

    def select(term, visible):
        assert term == "Atlas"
        with pytest.raises(TypeError):
            visible["fake"] = "1"
        seen.append([(json.loads(k), v) for k, v in visible.items()])
        return list(visible)

    pipeline = RetrievalPipeline(candidates=select)
    filters = dict(stream="project", user_id="owner", topic="release", start=T, end=T + DAY)
    with Memory(streams=[PROJECT]) as m:
        base = dict(stream="project", user_id="owner", topic="release", at=T, observed_at=T)
        source = 'a:1,"航班"'
        old = m.add(["拍板：Atlas old"], source=source, **base)
        for outside in (
            {"user_id": "other"},
            {"stream": "other"},
            {"topic": "other"},
            {"at": T - DAY},
            {"at": T + 2 * DAY},
            {"observed_at": T + 8 * DAY},
        ):
            m.add("Atlas hidden", **{**base, **outside})
        current = m.update(
            old, user_id="owner", messages=["建议：Atlas current"], observed_at=T + 2 * DAY
        )
        m.delete(current, user_id="owner", observed_at=T + 3 * DAY)
        assert m.recall("Atlas", **filters, pipeline=pipeline, as_of=T).sources == (old,)
        assert (
            m.search("Atlas", **filters, pipeline=pipeline, as_of=T + 2 * DAY)[0].ref == current
        )
        assert not m.search("Atlas", **filters, pipeline=pipeline, as_of=T + 3 * DAY)
        assert seen == [[(["project", source, 0], "1")], [(["project", source, 0], "2")]]


def test_candidate_filter_precedes_similarity_and_cannot_be_undone_by_recall():
    batches = []

    def similarity(query, texts):
        batches.append(texts)
        return [1 for _ in texts]

    def only_second(term, visible):
        return [k for k in visible if json.loads(k)[1] == "1"]

    with Memory(streams=[PROJECT], similarity=similarity) as m:
        _, decision, _ = populate(m)
        assert not m.recall(
            "Atlas", pipeline=RetrievalPipeline(candidates=lambda *_: [])
        ).sources
        assert not batches
        assert m.recall(
            "Atlas", pipeline=RetrievalPipeline(candidates=only_second)
        ).sources == (decision,)
        assert batches and all("PostgreSQL" in text for batch in batches for text in batch)
        batches.clear()
        assert m.recall("Atlas", pipeline=RetrievalPipeline(recall="text")).sources
        assert not batches


def test_ranker_receives_distinct_ids_for_parts_and_streams_and_checked_ranks():
    def provider(term, visible):
        assert len(visible) == 3
        return sorted(visible)

    def rank(term, rows):
        assert len({r.item for r in rows}) == 3
        assert {r.stages for r in rows} == {("open",), ("decision",), ()}
        assert {r.text_rank for r in rows} == {1, 2, 3}
        assert all(r.vector_rank is None for r in rows)
        return [r.item for r in sorted(rows, key=lambda r: r.candidate_rank, reverse=True)]

    plan = RetrievalPipeline(candidates=provider, ranker=rank)
    with Memory(streams=[PROJECT]) as m:
        m.add("Atlas", source="same")
        ref = m.add(
            messages=[
                {"role": "user", "text": "拍板：Atlas A"},
                {"role": "user", "text": "建议：Atlas B"},
            ],
            stream="project",
            source="same",
        )
        (winner,) = m.search("Atlas", limit=1, pipeline=plan)
        assert winner.ref == ref and winner.part == 1


def test_fusion_uses_independent_text_and_semantic_votes():
    seen = []

    def record(term, rows):
        seen.extend(rows)
        return [r.item for r in rows]

    with Memory(similarity=lambda q, texts: [1 if "green" in t else None for t in texts]) as m:
        green = m.add("Atlas green", at=T)
        m.add("Atlas brown", at=T + DAY)
        plan = RetrievalPipeline(ranking="fusion", ranker=record)
        assert m.recall("Atlas", pipeline=plan, limit=1).sources == (green,)
        assert [(r.text_rank, r.vector_rank, r.fusion_rank) for r in seen] == [
            (2, 1, 1),
            (1, None, 2),
        ]


@pytest.mark.parametrize("stage", ["candidates", "ranker", "reranker"])
def test_raising_and_reentrant_callbacks_leave_the_handle_usable(stage):
    with Memory() as m:
        m.add("Atlas report")
        expected = m.search("Atlas")

        def fail(*args):
            with pytest.raises(RuntimeError):
                m.add("bad")
            with pytest.raises(RuntimeError):
                m.close()
            raise LookupError("failed")

        def lazy(*args):
            yield fail()

        options = (
            {"reranker": fail}
            if stage == "reranker"
            else {"pipeline": RetrievalPipeline(**{stage: lazy})}
        )
        with pytest.raises(LookupError, match="failed"):
            m.search("Atlas", **options)
        assert m.search() == expected


@pytest.mark.parametrize("invalid", [None, "1", float("nan"), float("inf")])
def test_invalid_segment_score(invalid):
    with Memory() as m:
        m.add("Atlas")
        with pytest.raises(ValueError, match="finite"):
            m.search("Atlas", reranker=lambda s: invalid)


def test_passage_index_can_use_the_same_stage_preference():
    docs = {
        "decision": Source(T, ("Atlas plan",), stages=("decision",)),
        "note": Source(T + DAY, ("Atlas update",)),
    }
    scope = dict.fromkeys(docs, "one")
    with closing(PassageIndex()) as index:
        index.sync(scope, docs.__getitem__)
        (hit,) = index.recall(
            "Atlas",
            allowed=scope,
            versions=dict.fromkeys(scope, 1),
            pipeline=DECISIONS,
            limit=1,
        )
        assert hit.item == "decision"


def test_score_callback_is_bounded_and_cannot_promote_filtered_segments():
    seen = []

    def score(s):
        seen.append(s.ref)
        return int(s.ref.source == "10")

    with Memory() as m:
        for i in range(70):
            m.add("Atlas report", source=str(i), at=T + i * DAY, observed_at=T + i * DAY)
        m.add("Atlas outside", stream="elsewhere", at=T + 71 * DAY)
        (hit,) = m.search("Atlas", limit=1, stream="notes", reranker=score)
        assert hit.ref.source == "10"
        assert len(seen) == 64 and all(r.stream == "notes" for r in seen)
        assert m.search("Atlas", limit=1)[0].ref.stream == "elsewhere"


def test_callback_types_and_invalid_orders_fail_even_on_small_pages():
    with Memory() as m:
        first = m.add("Atlas report", source="first", at=T)
        m.add("Atlas update", source="second", at=T + DAY)
        assert m.recall("Atlas", limit=1, reranker=lambda s: s.ref == first).sources == (first,)
        bad = RetrievalPipeline(ranker=lambda q, rows: [rows[0].item])
        with pytest.raises(ValueError, match="one rank"):
            m.search("Atlas", pipeline=bad, limit=1)
        with pytest.raises(ValueError, match="either"):
            m.search("Atlas", pipeline=bad, reranker=lambda s: 0)
        with pytest.raises(TypeError, match="callable"):
            m.search("Atlas", reranker="recent")
        with pytest.raises(TypeError, match="RetrievalPipeline"):
            m.search("Atlas", pipeline={})
        with pytest.raises(ValueError, match="ranking"):
            m.search("Atlas", ranking="newest")
        with pytest.raises(ValueError, match="Unknown"):
            m.recall("Atlas", pipeline=RetrievalPipeline(candidates=lambda *_: ["unlisted"]))
