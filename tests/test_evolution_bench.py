"""Check the answer key, version-sensitive metrics and snapshot isolation separately."""

import runpy
from pathlib import Path
from types import SimpleNamespace

from timem import Memory

suite = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "evolution.py"))
)


def test_fixed_journal_and_exhaustive_gold():
    assert (
        suite.fingerprint()
        == suite.SHA256
        == "4efd505c70b663fc07e557f0fc05e1f1e57ec1981107bc138ea01d1b1e848755"
    )
    assert len(suite.ROWS) == len({suite.ref(n).source for n in suite.ROWS}) == 56
    assert len(suite.CASES) == 29
    assert sum(len(suite.refs(c.expected)) for c in suite.CASES) == 36
    for n, (_, _, value) in suite.ROWS.items():
        payload = suite.payload(suite.ref(n), value)
        assert set(payload) <= {"uri", "messages", "data", "text"}
        assert set(payload.get("data", {})) <= {"caption", "transcript", "name", "samples"}
    for case in suite.CASES:
        assert case.day in suite.DAYS
        assert suite.refs(case.expected) <= suite.visible(case.day).keys()
    all_keys = [
        key for story in suite.GROUPS for occurrence in story for key in suite.refs(occurrence)
    ]
    expected = set().union(*(suite.visible(day) for day in suite.DAYS))
    assert set(all_keys) == expected
    assert len(all_keys) == len(expected)
    assert suite.refs("24 25 28 39") <= suite.visible(6).keys()
    assert suite.refs("24@2 28 39@2") <= suite.visible(7).keys()
    assert not suite.refs("24 25 28 39") & suite.visible(8).keys()


def test_stale_refs_false_links_and_duplicates_cost_points():
    old, new = suite.ref(24), suite.ref(24, 2)
    scores = suite.score([({new}, {old}), ({new}, {new}), (set(), {old})])
    assert (scores["hits"], scores["extra"], scores["targets"]) == (1, 2, 2)
    assert scores["f1"] == 0.4
    assert suite.score([(set(), set())])["precision"] is None

    groups = [suite.refs("35 36 37"), suite.refs("35"), suite.refs("24 39@2")]
    report = suite.grouping({7: groups})
    assert report["different_people_pairs"] == 2
    assert report["duplicate_memberships"] == 1
    assert report["sources"]["extra"] == 1
    assert report["pairs"]["hits"] == 1
    assert report["pairs"]["extra"] == 3
    # Same-day pairs do not count as evidence that a memory continued.
    assert suite.pairs([suite.refs("35 36 37")], suite.visible(7), True) == set()


def test_snapshot_agrees_with_prefix_replay_and_survives_reopen(tmp_path):
    path = tmp_path / "journal.db"
    with Memory(path) as memory:
        suite.ingest(memory)
        for n in suite.ROWS:
            for event in memory.versions(suite.ref(n)):
                assert event.topic is None
                if not event.deleted:
                    assert event.at == suite.when(suite.ROWS[n][0])

    with Memory(path) as memory:
        for day in suite.DAYS:
            scope = {"as_of": suite.cutoff(day), "limit": 100}
            timeline = memory.timeline(**scope)
            segments = [s for ep in timeline for s in ep.segments]
            assert {s.ref: s.at for s in segments} == suite.visible(day)
            unknown = suite.refs("12 40 56") & suite.visible(day).keys()
            assert {s.ref for s in segments if s.status == "pending"} == unknown
            with Memory() as prefix:
                suite.ingest(prefix, through=day)
                assert timeline == prefix.timeline(limit=100)
                assert memory.memories(**scope) == prefix.memories(limit=100)

        report = suite.evaluate(memory)
        assert report["episodes"]["pairs"]["targets"] == 128
        assert report["episodes"]["sources"]["hits"] == 237
        assert report["evidence"]["invalid_sources"] == 0
        assert report["cross_day"]["pairs"]["targets"] == 512
        assert report["cross_day"]["sources"]["hits"] == 237
        assert report["cross_day"]["sources"]["extra"] == 0
