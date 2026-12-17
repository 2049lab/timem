"""Invented turns only. No network, local model or corpus needed."""

import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

from timem import Memory

suite = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "dialogue.py"))
)


def test_no_future_link_can_merge_two_conversations():
    edges = [(998, 1000), (998, 1002), (1001, 1001), (1000, 1003), (1001, 1003)]
    prefix = {1000, 1001, 1002}
    actual = suite.components(prefix, edges)
    assert {1000, 1002} in actual
    assert {1001} in actual
    assert suite.components(prefix | {1003}, edges) == [prefix | {1003}]


def test_score_counts_pairs_instead_of_direct_edges():
    scores = suite.score([{1, 2, 3}, {4}], [{1, 2, 4}, {3}])
    assert (scores["hits"], scores["extra"], scores["f1"]) == (1, 2, 0.333333)
    assert suite.score([{1, 2}], [{1}, {2}])["precision"] is None


def test_prefixes_use_only_authored_turns_and_keep_gold_out_of_the_index():
    lines = ["[07:50] <Older> context"] * 1000 + [
        "[08:01] <Cobalt> Open?",
        "=== a status update",
        "[08:01] <Ochre> Cobalt, yes.",
        "[08:03] <Cobalt> Good.",
        "[08:04] <Cobalt> This should never enter the index.",
    ]
    turns = list(suite.turns(lines))
    assert turns[0].speaker in turns[1].text
    assert "Cobalt" not in turns[1].text
    assert turns[0].at < turns[1].at
    assert [t.line for t in turns] == [1000, 1002, 1003, 1004]

    with Memory() as memory:
        report = suite.evaluate(memory, turns, [(1000, 1002), (1002, 1003)], (2, 3))
        segments = memory.search()
        assert len(segments) == 3
        for s in segments:
            event = memory.get(s.ref)
            assert not event.topic and not event.data and event.observed_at == event.at
            assert event.ref.stream == "chat" and len(event.ref.source) == 16
    assert report[2]["gold_pairs"] == 1
    assert report[3]["gold_pairs"] == 3
    assert report[3]["gap"]["groups"] == 2

    with pytest.raises(ValueError, match="incomplete"), Memory() as memory:
        suite.evaluate(memory, turns[:2], [], (2, 3))


def test_remaining_turns_start_with_empty_memory_and_no_shared_earlier_parent():
    lines = [""] * 1000 + [
        "[09:00] <Green> context",
        "[09:01] <Orange> one",
        "[09:02] <Blue> two",
        "[09:03] <Pink> three",
    ]
    rows, edges = suite.remaining_turns(
        suite.turns(lines), [(1000, 1001), (1002, 1000), (1002, 1003)], 1
    )
    with Memory() as memory:
        report = suite.evaluate(memory, rows, edges, (3,))
        assert len(memory.search()) == 3
        assert not memory.search("context")
    assert report[3]["gold_groups"] == 2
    assert report[3]["gold_pairs"] == 1
    with pytest.raises(ValueError, match="empty"):
        suite.remaining_turns(rows, edges, 3)
