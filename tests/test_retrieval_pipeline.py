"""Exercise pipeline boundaries with synthetic, scoped passages."""

from unittest.mock import Mock

import pytest

from timem.evidence import EvidencePolicy
from timem.passages import Hit, PassageIndex, Source
from timem.retrieval import RetrievalPipeline


@pytest.fixture
def reader():
    docs = {
        "old": "Orchard has two gates. " + "s" * 600,
        "new": "Orchard now has a fence. " + "t" * 600,
        "other": "Seaside operations.",
        "hidden": "Orchard private map.",
        "stale": "Orchard draft.",
        "missing": "Orchard materials.",
    }
    index = PassageIndex()
    index.sync(
        dict.fromkeys(docs, "v1"),
        lambda k: Source("2025-01-0" + str(list(docs).index(k) + 1) + "T00:00:00Z", (docs[k],)),
    )
    allowed = {"old": "v1", "new": "v1", "other": "v1", "stale": "v2", "missing": "v1"}
    versions = dict.fromkeys(allowed.keys() - {"missing"}, 1)

    def read(**kwargs):
        args = dict(
            allowed=allowed, versions=versions, limit=1, policy=EvidencePolicy(max_chars=256)
        )
        return index.recall("Orchard", **{**args, **kwargs})

    try:
        yield read
    finally:
        index.close()


def vector(item, chunk=0, version=1):
    return dict(item=item, chunk=chunk, score=0.99, version=version)


def test_defaults_and_disabled_route(reader):
    vectors = Mock()
    vectors.query.return_value = [vector("old")]
    expected = reader(vectors=vectors)
    assert expected == reader(vectors=vectors, pipeline=RetrievalPipeline.from_config({}))
    assert expected[0].item == "old"
    vectors.reset_mock()
    plan = RetrievalPipeline.from_json('{"recall":"text","ranking":"recent"}')
    assert reader(vectors=vectors, pipeline=plan)[0].item == "new"
    vectors.query.assert_not_called()


def test_reorder_before_page_and_character_budget(reader):
    seen = []

    def candidates(term, visible):
        assert term.lower() == "orchard"
        assert visible == {"old": "v1", "new": "v1", "other": "v1"}
        with pytest.raises(TypeError):
            visible["hidden"] = "v1"
        return ["other", "old", "new"]

    def ranker(term, rows):
        seen.extend(rows)
        return [r.item for r in sorted(rows, key=lambda r: r.candidate_rank)]

    trace = {}
    plan = RetrievalPipeline(candidates=candidates, ranker=ranker)
    (hit,) = reader(pipeline=plan, trace=trace)
    assert [r.item for r in seen] == ["new", "old"]
    assert hit.item == "old" and hit.ranges == ((0, 0, 256),)
    assert trace["pool"]["old"]["rank"] == 1


@pytest.mark.parametrize("key", ["stale", "missing", "hidden", "outside", Hit("old", 3)])
@pytest.mark.parametrize("stage", ["candidates", "ranker"])
def test_injected_values_are_rejected(reader, stage, key):
    plan = RetrievalPipeline(**{stage: lambda term, rows: [key]})
    with pytest.raises(ValueError):
        reader(pipeline=plan)


@pytest.mark.parametrize("ids", [["old", "old"], ["old"], "old", {"old": "v1"}])
def test_ranker_returns_permutation_only(reader, ids):
    with pytest.raises(ValueError):
        reader(pipeline=RetrievalPipeline(ranker=lambda term, rows: ids))


@pytest.mark.parametrize(
    "bad",
    [
        "null",
        "[]",
        '{"ranking":null}',
        '{"ranking":"os.system"}',
        '{"recall":false}',
        '{"recall":"text","recall":"hybrid"}',
        '{"ranker":"recent"}',
        '{"max_chars":100000}',
    ],
)
def test_named_configuration_is_closed(bad):
    with pytest.raises(ValueError):
        RetrievalPipeline.from_json(bad)


def test_candidate_route_limits_vector_scope_and_requires_real_anchor(reader):
    vectors = Mock()
    vectors.query.return_value = [
        vector("old"),
        vector("other", -1),
        vector("other", 1),
        vector("other", True),
        vector("other", version=2),
        vector("other", version=True),
    ]
    plan = RetrievalPipeline(candidates=lambda term, visible: ["other"])
    assert not reader(vectors=vectors, pipeline=plan)
    assert vectors.query.call_args.kwargs["allowed"] == {"other": "v1"}
    vectors.query.return_value = [vector("other")]
    (hit,) = reader(vectors=vectors, pipeline=plan)
    assert hit.item == "other" and hit.ranges == ((0, 0, len("Seaside operations.")),)


def test_empty_shortlist_skips_backend(reader):
    vectors = Mock()
    assert not reader(vectors=vectors, pipeline=RetrievalPipeline(candidates=lambda *_: []))
    vectors.query.assert_not_called()


def test_empty_context_scope_skips_backend_without_affecting_the_next_request(reader):
    backend = Mock()
    backend.query.return_value = [vector("old")]
    assert not reader(vectors=backend, policy=EvidencePolicy(context_type="original"))
    backend.query.assert_not_called()
    assert reader(vectors=backend)[0].item == "old"
    assert backend.query.call_args.kwargs["allowed"] == dict.fromkeys(
        ("old", "new", "other"), "v1"
    )


def test_fusion_and_custom_ranking_precede_the_question_limit():
    docs = {
        "pickup": Source(
            "2025-04-04T09:00:00Z", ("Willow workshop pickup is at the red gate.",)
        ),
        "lunch": Source("2025-04-02T09:00:00Z", ("Willow workshop lunch starts at noon.",)),
    }
    scope = dict.fromkeys(docs, "v1")
    vectors = Mock()
    vectors.query.return_value = [vector("lunch")]
    index = PassageIndex()
    index.sync(scope, docs.__getitem__)

    def first(plan):
        (hit,) = index.recall(
            "Where is the Willow workshop pickup and when is lunch?",
            allowed=scope,
            versions=dict.fromkeys(docs, 1),
            limit=1,
            policy=EvidencePolicy(),
            vectors=vectors,
            pipeline=plan,
        )
        return hit.item

    def rank(term, rows):
        assert [(r.item, r.text_rank, r.vector_rank, r.fusion_rank) for r in rows] == [
            ("lunch", 2, 1, 1),
            ("pickup", 1, None, 2),
        ]
        return [r.item for r in reversed(rows)]

    try:
        assert first(None) == "pickup"
        assert first(RetrievalPipeline(ranking="fusion")) == "lunch"
        assert first(RetrievalPipeline(ranking="fusion", ranker=rank)) == "pickup"
        assert first(RetrievalPipeline(ranking="recent")) == "pickup"
    finally:
        index.close()


def test_backend_does_not_share_a_mutable_scope_with_ranking(reader):
    def query(term, *, allowed, limit):
        allowed["hidden"] = "v1"
        return [vector("hidden")]

    backend = Mock()
    backend.query.side_effect = query
    plan = RetrievalPipeline(candidates=lambda *_: ["other"])
    assert not reader(vectors=backend, pipeline=plan, versions={"hidden": 1, "other": 1})


def test_bad_chunk_cannot_vote_for_an_otherwise_valid_text_hit(reader):
    backend = Mock()
    backend.query.return_value = [vector("old", 1)]
    plan = RetrievalPipeline(ranking="fusion")
    assert reader(vectors=backend, pipeline=plan)[0].item == "new"


def test_callback_failure_does_not_widen_the_search_or_affect_the_next_read(reader):
    def unavailable(*args):
        raise TimeoutError

    with pytest.raises(TimeoutError):
        reader(pipeline=RetrievalPipeline(candidates=unavailable))
    assert reader()[0].item == "new"


def test_custom_order_uses_evidence_by_default_and_preserves_exact_lookup(reader):
    plan = RetrievalPipeline(ranker=lambda term, rows: [r.item for r in reversed(rows)])
    with pytest.raises(ValueError):
        reader(exact=True, pipeline=plan)
    assert reader(exact=True)[0].item == "new"
    (hit,) = reader(pipeline=plan, policy=None)
    assert hit.item == "old" and hit.ranges


@pytest.mark.parametrize("options", [{"groups": {"reading": "raw"}}, {"margin": 0.05}])
def test_filtered_vector_cannot_claim_a_group_or_set_the_score_margin(options):
    at = "2025-01-01T00:00:00Z"
    docs = {
        "reading": Source(at, ("Groves need regular care.",)),
        "raw": Source(
            at, ("Water new trees twice daily.",), raw=True, vector_lengths=(12, 200)
        ),
        "other": Source(at, ("Pick fruit before frost. " + "🌳" * 80,), raw=True),
        "omitted": Source(at, ("Inspect the soil.",), raw=True),
    }
    scope = dict.fromkeys(docs, "v1")
    backend = Mock()
    # Even a backend returning an excluded view cannot affect the eligible ranks.
    backend.query.return_value = [
        vector("reading"),
        vector("omitted"),
        dict(vector("raw", chunk=1), score=0.70),
        dict(vector("other"), score=0.68),
    ]
    seen = []

    def rank(term, rows):
        seen.extend((r.item, r.vector_rank, r.fusion_rank) for r in rows)
        return [r.item for r in rows]

    index = PassageIndex()
    try:
        index.sync(scope, docs.__getitem__)
        hits = index.recall(
            "Orchard",
            allowed=scope,
            versions=dict.fromkeys(docs, 1),
            vectors=backend,
            policy=EvidencePolicy(context_type="original", max_chars=256),
            pipeline=RetrievalPipeline(
                candidates=lambda term, visible: ["reading", "raw", "other"],
                ranking="fusion",
                ranker=rank,
            ),
            **options,
        )
        assert seen == [("raw", 1, 1), ("other", 2, 2)]
        assert [(h.item, h.ranges) for h in hits] == [
            ("raw", ((1, 0, 200),)),
            ("other", ((0, 0, 56),)),
        ]
        assert backend.query.call_args.kwargs["allowed"] == {"raw": "v1", "other": "v1"}
    finally:
        index.close()


def test_context_filter_precedes_the_vector_backend_limit():
    at = "2025-01-01T00:00:00Z"
    docs = {str(i): Source(at, ("A plain note.",)) for i in range(12)}
    docs["thread"] = Source(at, ("Plant trees in May.",), context_types=frozenset({"session"}))
    scope = dict.fromkeys(docs, "v1")

    def query(term, *, allowed, limit):
        return [vector(key) for key in list(allowed)[:limit]]

    index = PassageIndex()
    try:
        index.sync(scope, docs.__getitem__)
        hits = index.recall(
            "Resume our discussion about Orchard",
            allowed=scope,
            versions=dict.fromkeys(docs, 1),
            vectors=Mock(query=query),
            policy=EvidencePolicy(),
            limit=1,
        )
        assert [h.item for h in hits] == ["thread"]
    finally:
        index.close()


def test_mixed_topic_requires_a_text_anchor_before_a_vector_can_set_the_margin():
    at = "2025-01-01T00:00:00Z"
    docs = {
        "unrelated": Source(at, ("草原 SUV",)),
        "view": Source(at, ("紫外线防护",)),
        "text": Source(at, ("草原 UV 防护",)),
    }
    scope = dict.fromkeys(docs, "v1")
    backend = Mock()
    backend.query.return_value = [vector("unrelated"), dict(vector("view"), score=0.7)]
    seen = []

    def rank(term, rows):
        seen.extend(rows)
        return [r.item for r in rows]

    index = PassageIndex()
    try:
        index.sync(scope, docs.__getitem__)
        (hit,) = index.recall(
            "草原 UV",
            allowed=scope,
            versions=dict.fromkeys(docs, 1),
            vectors=backend,
            margin=0.05,
            groups={"view": "text"},
            pipeline=RetrievalPipeline(ranker=rank),
        )
        assert [(r.item, r.text_rank, r.vector_rank) for r in seen] == [("text", 1, 1)]
        assert hit.item == "text" and hit.vector is None and hit.span == (0, 5)
    finally:
        index.close()
