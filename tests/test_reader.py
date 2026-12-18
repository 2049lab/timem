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


def test_spare_capacity_keeps_the_end_of_a_long_reply():
    response = "Study the board. " * 90 + "Two springs are required."
    turns = [
        (START, "user", "How do we fix the hinge?"),
        (START + timedelta(seconds=3), "assistant", response),
    ]
    inputs = [("workshop", turns)]
    (compact,) = contexts(inputs, ["hinge"], budget=190)
    (complete,) = contexts(inputs, ["hinge"], budget=2000)
    assert compact[0].positions == complete[0].positions == ((0, 0), (0, 1))
    assert len(compact[0].text) <= 190
    assert complete[0].text.endswith(response)


@pytest.mark.parametrize("value", [True, 1.5, -1, 63])
def test_reader_requires_a_readable_budget(value):
    with pytest.raises(ValueError, match="budget"):
        list(contexts([], ["amber"], budget=value))


def test_reader_limit_changes_the_hits_without_crossing_session_boundaries():
    sessions = [
        ("desk", [(START + timedelta(days=i), "Rae", f"Verdant clue {i}")]) for i in range(4)
    ]
    (small,) = contexts(sessions, ["Verdant"], limit=1)
    (large,) = contexts(sessions, ["Verdant"], limit=4)
    assert len(small) == 1 and len(large) == 4
    assert small[0] in large


def test_adapter_formats_the_same_passages_as_an_application(tmp_path):
    from timem import Memory, Stream

    session = [
        (START, "user", "Which parcel is mine?"),
        (START + timedelta(seconds=2), "assistant", "The amber box."),
        (START + timedelta(minutes=1), "user", "I moved it to the attic."),
    ]
    query = "Where is the amber parcel?"
    (rendered,) = contexts([("desk", session)], [query], budget=240)
    with Memory(tmp_path / "journal.db", streams=[Stream("desk", "chat")]) as m:
        m.add(
            messages=[{"role": w, "content": t} for _, w, t in session[:2]],
            stream="desk",
            at=START,
            end=session[1][0],
        )
        m.add("user: I moved it to the attic.", stream="desk", at=session[2][0])
        story = m.recall(query, budget=240)
        assert [(p.at, p.text) for p in story.passages] == [(p.at, p.text) for p in rendered]
        assert len(story.passages) == 2
        assert story.passages[0].locators == ("$.messages[0].content", "$.messages[1].content")
