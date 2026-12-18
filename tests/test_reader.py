"""The reader example takes only dated turns and questions."""

import runpy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

contexts = runpy.run_path(str(Path(__file__).parents[1] / "benchmarks" / "reader.py"))[
    "contexts"
]
START = datetime(2025, 3, 20, 15, tzinfo=timezone.utc)


def test_reopen_an_exchange_with_an_adjacent_turn_but_keep_other_streams_separate():
    a = [(START, "Mae", "Lunch at the park.")]
    b = [
        (START, "user", "Where do we meet?"),
        (START + timedelta(seconds=1), "assistant", "Under the willow."),
        (START + timedelta(minutes=2), "user", "Bring the blue umbrella."),
        (START + timedelta(minutes=12), "user", "An unrelated flight."),
    ]
    hits, miss = list(contexts([("first", a), ("other", b)], ["willow", "nectarine"]))
    assert miss == []
    assert [h.positions for h in hits] == [((1, 0), (1, 1)), ((1, 2),)]
    assert "user: Where do we meet?" in hits[0].text
    assert "assistant: Under the willow." in hits[0].text
    assert "umbrella" in hits[1].text


def test_readers_do_not_share_state_and_can_have_no_history():
    sessions = [("first", [(START, "Lin", "Cobalt pin")])]
    assert list(contexts([], ["Cobalt", "pin"])) == [[], []]
    assert list(contexts(sessions, ["Cobalt"]))[0]
    assert list(contexts([("first", [(START, "Sam", "Bronze medal")])], ["Cobalt"])) == [[]]
    with pytest.raises(ValueError):
        list(contexts([("first", [(START, "", "Something")])], ["test"]))


def test_reader_keeps_bounded_verbatim_evidence_and_order():
    rows = [
        (START + timedelta(seconds=i), f"Actor {i}", f"Spool {i} marker. " + "Sample. " * 240)
        for i in range(80)
    ]
    hits = list(contexts([("first", rows)], ["spool"]))[0]
    assert 1 <= len(hits) <= 45
    assert sum(len(h.text) for h in hits) <= 12600
    assert [h.at for h in hits] == sorted(h.at for h in hits)
    for hit in hits:
        ((session, j),) = hit.positions
        assert session == 0 and hit.text.startswith(f"Actor {j}:")


def test_time_alone_does_not_expand_a_hit_into_the_next_session():
    sessions = [
        ("desk", [(START, "Fin", "Orchid seeds")]),
        ("desk", [(START + timedelta(seconds=3), "Fin", "Cedar box")]),
    ]
    hits = list(contexts(sessions, ["orchid"]))[0]
    assert [hit.positions for hit in hits] == [((0, 0),)]


def test_an_empty_turn_keeps_its_position_without_inventing_a_transcript():
    rows = [
        (START, "user", ""),
        (START + timedelta(seconds=1), "assistant", "Amber lantern"),
    ]
    hits = list(contexts([("desk", rows)], ["amber"]))[0]
    assert [hit.positions for hit in hits] == [((0, 0), (0, 1))]
    assert hits[0].text == "user: · assistant: Amber lantern"
