"""Ready passages have a stable identity across queries and incremental updates."""

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from timem.passages import PassageIndex, Source

AT = "2025-02-01T12:00:00Z"


def test_only_changed_passages_are_loaded_and_revoked_evidence_leaves():
    index = PassageIndex()
    rev = {"a": "1", "b": "1"}
    read = Mock(side_effect=lambda key: Source(AT, ("harbor", "原话 " + key)))
    index.sync(rev, read)
    index.sync(rev, read)
    assert read.call_count == 2
    assert index.search("原话 a", allowed=rev)[0].part == 1
    assert index.search("harbor", allowed={"a": "1"})[0].item == "a"
    assert not index.search("原话 a", allowed={"a": "2"})
    assert not index.search("harbor", allowed={})
    assert not index.search(" ", allowed=rev)
    assert read.call_count == 2
    new = {"a": "2"}
    read.side_effect = lambda key: Source(AT, ("train",))
    index.sync(new, read)
    assert read.call_count == 3
    assert not index.search("harbor", allowed=rev)
    assert not index.search("原话", allowed={**rev, **new})
    assert index.search("train", allowed=new)[0].part == 0
    index.close()
    with pytest.raises(RuntimeError):
        index.search("train", allowed=new)


def test_identifier_boundaries_filter_before_limit_and_resolve_the_right_passage():
    index = PassageIndex()
    rev = {str(i): "1" for i in range(90)}
    rev["target"] = "1"

    def read(key):
        parts = ("XF47K F47K2 F47K-1 X.F47K Q_F47K",)
        return Source(AT, parts + (("请确认F47K。",) if key == "target" else ()))

    index.sync(rev, read)
    (hit,) = index.search("f47k", allowed=rev, limit=1)
    assert (hit.item, hit.part) == ("target", 1)
    assert not index.search("F47K-12", allowed=rev)


def test_cues_share_a_passage_and_only_authorized_sources_affect_rank():
    rev = {"one": "a", "split": "a", "hidden": "b"}
    docs = {
        "one": ("蓝色方案，明天确认配色",),
        "split": ("蓝色", "色方", "方案", "确认", "配色"),
        "hidden": ("蓝色方案 是什么时候确认配色的",),
    }
    index = PassageIndex()
    index.sync(rev, lambda key: Source(AT, docs[key]))
    hits = index.search("蓝色方案 是什么时候确认配色的", allowed={"one": "a", "split": "a"})
    assert [h.item for h in hits] == ["one"]


def test_hybrid_fusion_keeps_both_locations_and_ignores_stale_vectors():
    rev = {"a": "new", "b": "1", "raw": "3"}
    index = PassageIndex()
    index.sync({"a": "new", "b": "1"}, lambda key: Source(AT, ("harbor", "P12")))
    store = Mock()
    store.query.return_value = [
        dict(item=k, version=v, chunk=4, segment="x", score=s)
        for k, v, s in [("hidden", 2, 1), ("b", 1, 1), ("a", 2, 0.81), ("raw", 2, 0.79)]
    ]
    with ThreadPoolExecutor(1) as pool:

        def recall(q):
            return index.recall(
                q,
                allowed=rev,
                versions=dict.fromkeys(rev, 2),
                vectors=store,
                executor=pool,
                minimum=0.56,
                margin=0.05,
            )

        assert not recall("  ")
        assert len(recall("P12")) == 2
        store.query.assert_not_called()
        hits = recall("harbor")
        assert [h.item for h in hits] == ["a", "b", "raw"]
        assert hits[0].part == 0 and hits[0].vector["chunk"] == 4
        assert hits[1].vector is None and hits[2].part is None
        store.query.assert_called_once()


def test_related_queries_reuse_prepared_terms_until_the_source_changes(monkeypatch):
    from timem import passages

    parse = Mock(wraps=passages._terms)
    monkeypatch.setattr(passages, "_terms", parse)
    index = PassageIndex()
    scope = {"a": "1", "b": "1"}

    def read(key):
        return Source(AT, ("blue harbor front",))

    index.sync(scope, read)
    assert len(index.search("harbor blue", allowed=scope)) == 2
    assert parse.call_count == 2
    assert len(index.search("front blue", allowed=scope)) == 2
    assert parse.call_count == 2
    scope["b"] = "2"
    index.sync(scope, read)
    assert len(index.search("front blue", allowed=scope)) == 2
    assert parse.call_count == 3


@pytest.mark.parametrize("background", [False, True])
@pytest.mark.parametrize("error", [OSError, TimeoutError, RuntimeError, ValueError])
def test_vector_failure_returns_only_current_text_and_logs_only_error_type(
    background, error, caplog
):
    index = PassageIndex()
    rev = dict.fromkeys(["visible", "hidden", "stale", "unversioned"], "1")
    index.sync(rev, lambda key: Source(AT, ("harbor",)))
    store = Mock()
    store.query.side_effect = error("secret credentials")
    with ThreadPoolExecutor(1) as pool:
        hits = index.recall(
            "harbor",
            allowed={"visible": "1", "stale": "2", "unversioned": "1"},
            versions={"visible": 1, "hidden": 1, "stale": 2},
            vectors=store,
            executor=pool if background else None,
        )
    assert [(h.item, h.part, h.vector) for h in hits] == [("visible", 0, None)]
    assert caplog.messages == [error.__name__]
    assert caplog.records[0].exc_info is None


@pytest.mark.parametrize("background", [False, True])
def test_vector_permission_and_text_errors_propagate(background, monkeypatch):
    index = PassageIndex()
    scope = {"a": "1"}
    index.sync(scope, lambda key: Source(AT, ("harbor",)))
    store = Mock()
    with ThreadPoolExecutor(1) as pool:

        def recall():
            return index.recall(
                "harbor",
                allowed=scope,
                versions={"a": 1},
                vectors=store,
                executor=pool if background else None,
            )

        store.query.side_effect = PermissionError("denied")
        with pytest.raises(PermissionError):
            recall()
        store.query.side_effect = None
        store.query.return_value = []
        monkeypatch.setattr(index, "search", Mock(side_effect=RuntimeError("text failure")))
        with pytest.raises(RuntimeError, match="text failure"):
            recall()


def test_repeated_search_rechecks_scope_and_only_scans_new_or_changed_text(monkeypatch):
    from timem import passages

    coverage = Mock(wraps=passages._coverage)
    monkeypatch.setattr(passages, "_coverage", coverage)
    index = PassageIndex()
    rev = dict.fromkeys(["a", "b", "c"], "1")

    def read(key):
        return Source(AT, ("blue harbor",))

    index.sync(rev, read)
    query = "harbor blue"
    assert [h.item for h in index.search(query, allowed={"a": "1", "b": "1"})] == ["b", "a"]
    assert coverage.call_count == 2
    assert [h.item for h in index.search(query, allowed={"b": "1", "c": "1"})] == ["c", "b"]
    assert coverage.call_count == 3
    index.sync({"a": "2", "b": "1"}, lambda key: Source(AT, ("green",)))
    assert [h.item for h in index.search(query, allowed={"a": "2", "b": "1"})] == ["b"]
    assert coverage.call_count == 4
    index.sync(rev, lambda key: Source(AT, ("harbor blue",)))
    assert [h.item for h in index.search(query, allowed=rev)] == ["c", "a"]
    assert [h.item for h in index.search(query, allowed={"b": "1"})] == ["b"]


def test_sparse_scope_preserves_snapshot_ties_without_probing_every_source():
    class Scope(dict):
        probes = 0

        def get(self, key, default=None):
            self.probes += 1
            return super().get(key, default)

    index = PassageIndex()
    rev = {str(i): "1" for i in range(200)}
    index.sync(rev, lambda key: Source(AT, ("harbor",), order="tie"))
    allowed = Scope({"173": "1", "120": "old", "99": "1", "unknown": "1"})
    assert [h.item for h in index.search("harbor", allowed=allowed)] == ["99", "173"]
    assert allowed.probes <= len(allowed)
    index.sync(dict(reversed(rev.items())), lambda key: pytest.fail("unexpected reload"))
    assert [h.item for h in index.search("harbor", allowed=allowed)] == ["173", "99"]
    rev["99"] = allowed["99"] = "2"
    index.sync(
        dict(reversed(rev.items())), lambda key: Source(AT, ("harbor",), order="updated")
    )
    assert [h.item for h in index.search("harbor", allowed=allowed)] == ["99", "173"]


@pytest.mark.parametrize(
    "query",
    [
        "AI",
        "IT",
        "RAG",
        "2025",
        "2025-06-30",
        "2025/6/30",
        "2025年6月",
        "Q3 launch",
        "v2 的变更",
    ],
)
def test_dates_acronyms_and_mixed_queries_default_to_hybrid(query):
    index = PassageIndex()
    store = Mock()
    store.query.return_value = [dict(item="raw", version=1, chunk=0, score=0.8)]
    rev = {"raw": "one"}
    try:
        (hit,) = index.recall(query, allowed=rev, versions={"raw": 1}, vectors=store)
        assert hit.part is None and hit.parts == ()
        store.query.assert_called_once()
    finally:
        index.close()


@pytest.mark.parametrize(
    "query",
    ["F47K", "AB-123", "PR_77", "345678", "https://example.org/path", "#blue", "＃蓝色"],
)
def test_exact_identifiers_links_and_tags_do_not_match_suffixes_or_call_vectors(query):
    index = PassageIndex()
    rev = {"one": "a"}
    index.sync(rev, lambda key: Source(AT, (query + "extra",)))
    store = Mock()
    assert not index.recall(query, allowed=rev, versions={"one": 1}, vectors=store)
    store.query.assert_not_called()


def test_explicit_exact_avoids_lexical_and_vector_expansion():
    index = PassageIndex()
    rev = {"one": "a"}
    index.sync(rev, lambda key: Source(AT, ("blue harbor",)))
    store = Mock()
    assert not index.recall(
        "harbor blue", allowed=rev, versions={"one": 1}, vectors=store, exact=True
    )
    store.query.assert_not_called()
    assert index.search("harbor blue", allowed=rev)


def test_multiple_passages_remain_ranked_scoped_and_bounded_after_fusion():
    store = Mock()
    store.query.return_value = [dict(item="a", version=1, chunk=7, score=0.8)]
    index = PassageIndex()
    parts = ("blue harbor", "blue harbor", "unrelated", "blue harbor", "blue harbor", "blue")
    index.sync({"a": "1", "hidden": "1"}, lambda k: Source(AT, parts))
    try:
        for query in ("blue harbor", "harbor blue"):
            (hit,) = index.recall(
                query,
                allowed={"a": "1", "hidden": "expired"},
                versions={"a": 1, "hidden": 1},
                vectors=store,
                limit=1,
            )
            assert hit.parts == (4, 3, 1) and hit.part == 4
            assert hit.vector["chunk"] == 7
    finally:
        index.close()


@pytest.mark.parametrize("external", [False, True])
def test_slow_encoder_cannot_block_next_request_or_queue_more_searches(external, caplog):
    from threading import Event

    started, resume, finished = Event(), Event(), Event()

    def delayed(*args, **kwargs):
        started.set()
        assert resume.wait(3)
        finished.set()
        return [dict(item="raw", version=1, chunk=0, score=0.8)]

    index = PassageIndex()
    rev = {"a": "one", "b": "two", "raw": "three"}
    index.sync({"a": "one", "b": "two"}, lambda k: Source(AT, ("harbor " + k,)))
    store = Mock()
    store.query.side_effect = delayed
    with ThreadPoolExecutor(1) as pool:

        def recall(query, allowed):
            return index.recall(
                query,
                allowed=allowed,
                versions=dict.fromkeys(rev, 1),
                vectors=store,
                executor=pool if external else None,
                timeout=0.08,
            )

        try:
            (hit,) = recall("harbor a", rev)
            assert started.is_set() and hit.item == "a" and hit.vector is None
            for _ in range(3):
                (hit,) = recall("harbor", {"b": "two"})
                assert hit.item == "b" and hit.vector is None
            assert store.query.call_count == 1
            assert caplog.messages == ["TimeoutError"]
        finally:
            resume.set()
            index.close()
        assert finished.wait(1)


def test_packed_raw_originals_keep_positions_and_prefer_prepared_text_on_ties():
    rev = {"z": "1", "a": "1"}
    index = PassageIndex()
    raw = ["blue harbor"] * 128
    raw[44] = "F47K"
    index.sync(
        rev, lambda k: Source(AT, tuple(raw) if k == "z" else ("blue harbor",), raw=k == "z")
    )
    assert [h.item for h in index.search("blue harbor", allowed=rev)] == ["a", "z"]
    assert index.search("F47K", allowed=rev)[0].parts == (44,)
    assert not index.search("F47K", allowed={"a": "1"})
    (hit,) = index.search("harbor blue", allowed={"z": "1"})
    assert hit.parts == (127, 126, 125)
    index.sync({"z": "2"}, lambda k: Source(AT, ("with\0separator", "F47K"), raw=True))
    assert index.search("F47K", allowed={"z": "2"})[0].parts == (1,)


def test_raw_candidates_skip_false_substring_matches_and_never_cross_passages():
    index = PassageIndex()
    rev = {"a": "1"}
    parts = ("blue harbor", "blue", "harbor") + ("blueberry harborside",) * 120
    index.sync(rev, lambda k: Source(AT, parts, raw=True))
    (hit,) = index.search("harbor blue", allowed=rev)
    assert hit.parts == (0,)


def test_cold_start_grace_and_late_vector_results(monkeypatch):
    from timem import passages

    clock = [0.0]
    monkeypatch.setattr(passages, "monotonic", lambda: clock[0])
    rev = {"a": "one", "raw": "two"}
    index = PassageIndex()
    index.sync({"a": "one"}, lambda k: Source(AT, ("harbor",)))
    store = Mock()

    def query(*args, **kwargs):
        clock[0] += 1.5
        return [dict(item="raw", version=1, chunk=0, score=0.9)]

    store.query.side_effect = query

    def recall(**options):
        return [
            h.item
            for h in index.recall(
                "harbor", allowed=rev, versions=dict.fromkeys(rev, 1), vectors=store, **options
            )
        ]

    try:
        assert recall() == ["a", "raw"]
        assert recall() == ["a"]
        assert recall(timeout=2) == ["a", "raw"]
    finally:
        index.close()


@pytest.mark.parametrize("term", ["example.org/path", "#blue", "https://example.org/path"])
def test_links_and_tags_accept_punctuation_without_expanding_the_scope(term):
    index = PassageIndex()
    scope = {"a": "1"}
    index.sync(scope, lambda k: Source(AT, ("See " + term + ".", "See " + term + "more")))
    store = Mock()
    (hit,) = index.recall(term, allowed=scope, versions={"a": 1}, vectors=store)
    assert hit.parts == (0,)
    store.query.assert_not_called()


def test_expired_queued_vector_work_is_skipped_and_new_requests_recover():
    from threading import Event

    resume = Event()
    index = PassageIndex()
    scope = {"text": "one", "raw": "two"}
    index.sync({"text": "one"}, lambda key: Source(AT, ("harbor",)))
    store = Mock()
    store.query.return_value = [dict(item="raw", version=1, chunk=3, score=0.9)]
    with ThreadPoolExecutor(1) as pool:
        pool.submit(resume.wait, 3)
        options = dict(
            allowed=scope, versions=dict.fromkeys(scope, 1), vectors=store, executor=pool
        )
        try:
            for _ in range(3):
                (hit,) = index.recall("harbor", timeout=0.02, **options)
                assert hit.item == "text"
        finally:
            resume.set()
        pool.submit(lambda: None).result(timeout=1)
        store.query.assert_not_called()
        (hit,) = index.recall("pier", **options)
        assert hit.item == "raw" and hit.vector["chunk"] == 3
        store.query.assert_called_once()
    index.close()


def test_narrow_scope_rechecks_scores_below_the_previous_shortlist_cutoff():
    rev = {f"z{i:02}": "1" for i in range(60)}
    rev["a"] = "1"
    index = PassageIndex()
    index.sync(
        rev,
        lambda k: Source(AT, ("harbor blue" if k == "a" else "harbor blue silver",), raw=True),
    )
    query = "blue harbor silver dock"
    hits = index.search(query, allowed=rev, limit=50)
    assert [h.item for h in hits] == [f"z{i:02}" for i in range(59, 9, -1)]
    (hit,) = index.search(query, allowed={"a": "1"})
    assert hit.item == "a"
    assert index.search(query, allowed=rev, limit=50) == hits


@pytest.mark.parametrize("query", ["ABBA", "中", "蓝色海岸", "🌊潮汐🌊", "STRASSE", "F47K"])
def test_long_original_prefilter_preserves_exact_hits_and_positions(query):
    index = PassageIndex()
    rev = {"a": "1"}
    needle = "Straße" if query == "STRASSE" else query
    distractors = "前缀" + (query[:1] + " " + query[-1:] + " ") * 1024
    index.sync(rev, lambda k: Source(AT, (distractors + needle, distractors, needle), raw=True))
    (hit,) = index.search(query, allowed=rev)
    assert hit.parts == ((2, 1, 0) if query == "中" else (2, 0))


def test_fusion_collapses_views_before_assigning_text_and_vector_ranks():
    index = PassageIndex()
    scope = dict.fromkeys(["r", "a", "b", "c"], "1")
    order = {"r": "4", "a": "3", "b": "2", "c": "1"}
    index.sync(scope, lambda k: Source(AT, ("harbor",), order=order[k]))
    store = Mock()
    store.query.return_value = [
        dict(item=k, version=1, score=0.8, chunk=4) for k in ("c", "b", "a", "r")
    ]
    try:
        hits = index.recall(
            "harbor",
            allowed=scope,
            versions=dict.fromkeys(scope, 1),
            vectors=store,
            groups={"r": "a"},
        )
        # Unique ranks (1,3), (2,2), (3,1). Duplicate views must not add votes or gaps.
        assert [hit.item for hit in hits] == ["r", "c", "b"]
        assert hits[0].vector is None and hits[0].parts == (0,)
        assert hits[1].vector["item"] == "c"
        (raw,) = index.recall(
            "harbor", allowed={"r": "1"}, versions={"r": 1}, vectors=store, groups={"r": "a"}
        )
        assert raw.item == "r" and raw.vector["item"] == "r"
    finally:
        index.close()


def test_many_short_sources_restrict_versioned_candidates_before_rank_and_warm_reads():
    index = PassageIndex()
    scope = {f"doc-{i:04}": "v" for i in range(800)}
    index.sync(scope, lambda k: Source(AT, ("harbor blue",), raw=True))
    versions = dict.fromkeys(scope, 2**52)
    for term in ("harbor", "blue harbor", "blue harbor missing"):
        first = index.recall(term, allowed=scope, versions=versions, limit=3)
        assert [hit.item for hit in first] == list(scope)[-3:][::-1]
        only = {"doc-0000": 2**52}
        (restricted,) = index.recall(term, allowed=scope, versions=only)
        assert (restricted.item, restricted.part) == ("doc-0000", 0)
        assert not index.recall(term, allowed=scope, versions={})
        assert index.recall(term, allowed=scope, versions=versions, limit=3) == first


def test_full_snapshot_skips_negative_short_text_blocks_but_never_probes_hidden_text(
    monkeypatch,
):
    from timem import passages

    probe = Mock(wraps=passages._contains)
    monkeypatch.setattr(passages, "_contains", probe)
    index = PassageIndex()
    scope = {f"doc-{i:04}": "v" for i in range(2048)}
    hidden = "doc-1022"
    long = "doc-0001"
    index.sync(
        scope,
        lambda key: Source(AT, (("x" * 512, "A47K") if key == long else (key,)), raw=True),
    )
    (hit,) = index.search("A47K", allowed={**scope, "vector-only": "other"})
    assert (hit.item, hit.parts) == (long, (1,))
    assert probe.call_count < len(scope) // 4
    for subset in ({**scope, hidden: "expired"}, {"doc-1234": "v"}):
        probe.reset_mock()
        assert not index.search(hidden, allowed=subset, exact=True)
        assert all(hidden not in call.args[0] for call in probe.call_args_list)


def test_short_text_blocks_preserve_boundaries_rank_order_updates_and_withdrawals():
    index = PassageIndex()
    scope = {f"doc-{i:04}": "one" for i in range(640)}
    texts = {
        "doc-0639": ("ticket",),
        "doc-0638": ("bridge",),
        "doc-0210": ("Straße B92", "blue", "harbor"),
        "doc-0042": ("blue harbor B92",),
        "doc-0000": ("🛶" * 350, "B92"),
    }

    def source(key):
        return Source(AT, texts.get(key, ("ferry",)), raw=True)

    index.sync(scope, source)
    assert not index.search("ticket\0bridge", allowed=scope)
    assert not index.search("ticket bridge", allowed=scope)
    assert index.search("STRASSE", allowed=scope)[0].item == "doc-0210"
    assert [h.item for h in index.search("harbor blue", allowed=scope)] == ["doc-0042"]
    assert [h.item for h in index.search("B92", allowed=scope)] == [
        "doc-0210",
        "doc-0042",
        "doc-0000",
    ]
    scope["doc-0638"] = "two"
    texts["doc-0638"] = ("B92",)
    index.sync(scope, source)
    assert index.search("B92", allowed=scope, limit=1)[0].item == "doc-0638"
    del scope["doc-0638"]
    scope["doc-0000"] = "three"
    texts["doc-0000"] = ("X12",)
    index.sync(scope, source)
    assert [h.item for h in index.search("B92", allowed=scope)] == ["doc-0210", "doc-0042"]
    assert index.search("X12", allowed=scope)[0].part == 0


def test_raw_only_blocks_exclude_unapproved_readings_and_long_originals(monkeypatch):
    from timem import passages

    raw = {f"doc-{i:04}": "v" for i in range(2048)}
    index = PassageIndex()
    index.sync(
        {**raw, "review": "v", "long": "v"},
        lambda k: Source(
            AT,
            (
                ("private harbor blue " * 24,)
                if k == "long"
                else ("private harbor blue",)
                if k == "review"
                else (k,)
            ),
            raw=k != "review",
        ),
    )
    probe = Mock(wraps=passages._contains)
    monkeypatch.setattr(passages, "_contains", probe)
    assert not index.search("blue harbor", allowed=raw)
    assert probe.call_count < len(raw) // 4
    assert all("private" not in call.args[0] for call in probe.call_args_list)


@pytest.mark.parametrize(
    "query", ["F47K?", "（F47K）", "“F47K”", "F47K。", " [f47k] ", "(#blue)", "@alpha？"]
)
def test_punctuation_preserves_standalone_identifier_boundaries(query):
    index = PassageIndex()
    index.sync(
        {"a": "1"},
        lambda key: Source(AT, ("F47K #blue @alpha", "F47K-2 XF47K #blue2 @alphabet")),
    )
    store = Mock()
    store.query.return_value = []
    (hit,) = index.recall(query, allowed={"a": "1"}, versions={"a": 1}, vectors=store)
    assert hit.parts == (0,)
    store.query.assert_not_called()


@pytest.mark.parametrize("query", ["the", "how to", "？啊？", "什么", "a!", "1?"])
def test_weak_queries_keep_literal_evidence_without_vector_expansion(query):
    index = PassageIndex()
    index.sync({"a": "1"}, lambda key: Source(AT, (query,)))
    store = Mock()
    store.query.return_value = [dict(item="b", version=1, score=1.0, chunk=0)]
    scope = {"a": "1", "b": "1"}
    hits = index.recall(query, allowed=scope, versions=dict.fromkeys(scope, 1), vectors=store)
    assert [h.item for h in hits] == ["a"]
    store.query.assert_not_called()
