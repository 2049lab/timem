"""Independent clues can continue an untagged story across distant episodes."""

from datetime import datetime, timedelta, timezone

import pytest

from timem import Memory

T = datetime(2024, 1, 1, tzinfo=timezone.utc)
WEEK = timedelta(weeks=1)
PACKED = "Parcel Z17 contains a brass compass."
SENT = "Parcel Z17 ships to Juniper."
RECEIVED = "Juniper received the compass."


def threads(memory, **scope):
    return {story.sources for story in memory.memories(**scope)}


def test_late_dispatch_joins_then_a_correction_splits_the_receipt():
    with Memory() as m:
        box = m.add(PACKED, at=T, observed_at=T)
        receipt = m.add(RECEIVED, stream="chat", at=T + 2 * WEEK, observed_at=T + 2 * WEEK)
        separate = m.memories()
        assert {s.sources for s in separate} == {(box,), (receipt,)}
        sent = m.add(SENT, stream="activity", at=T + WEEK, observed_at=T + 3 * WEEK)
        (joined,) = m.memories()
        assert joined.sources == (box, sent, receipt)
        assert [e.phase for e in joined.episodes] == ["started", "continued", "continued"]
        fixed = m.update(sent, text="Parcel Z17 ships to Maple.", observed_at=T + 4 * WEEK)
        assert threads(m) == {(box, fixed), (receipt,)}
        assert m.memories(as_of=T + 2 * WEEK) == separate
        assert m.memories(as_of=T + 3 * WEEK) == [joined]


def test_deleting_one_of_two_required_clues_reopens_the_receipt():
    with Memory() as m:
        box = m.add(PACKED, at=T, observed_at=T)
        sent = m.add(SENT, at=T + WEEK, observed_at=T + WEEK)
        receipt = m.add(RECEIVED, at=T + 2 * WEEK, observed_at=T + 2 * WEEK)
        m.delete(box, observed_at=T + 3 * WEEK)
        assert threads(m) == {(sent,), (receipt,)}
        assert threads(m, as_of=T + 2 * WEEK) == {(box, sent, receipt)}


def test_matching_source_ids_do_not_share_clues_between_users():
    with Memory() as m:
        red = m.add(PACKED, source="box", at=T, user_id="red")
        blue = m.add(PACKED, source="box", at=T, user_id="blue")
        sent = m.add(SENT, source="sent", at=T + WEEK, user_id="blue")
        a = m.add(RECEIVED, source="receipt", at=T + 2 * WEEK, user_id="red")
        b = m.add(RECEIVED, source="receipt", at=T + 2 * WEEK, user_id="blue")
        assert threads(m, user_id="red") == {(red,), (a,)}
        assert threads(m, user_id="blue") == {(blue, sent, b)}


@pytest.mark.parametrize("noise", [0, 3])
def test_two_plausible_parcels_stay_ambiguous_even_when_a_cue_is_common(noise):
    with Memory() as m:
        a = m.add(PACKED, at=T)
        b = m.add(SENT, at=T + WEEK)
        c = m.add("Parcel Q18 contains a steel compass.", at=T + 2 * WEEK)
        d = m.add("Parcel Q18 ships to Juniper.", at=T + 3 * WEEK)
        for i in range(noise):
            m.add(f"Box R{10 + i} stores an orange compass.", at=T + (4 + i) * WEEK)
        receipt = m.add(RECEIVED, at=T + 7 * WEEK)
        assert {(a, b), (c, d), (receipt,)} <= threads(m)


def test_a_full_sample_allows_inference_but_overflow_requires_a_direct_match():
    with Memory() as m:
        boxes = [
            m.add(f"Box R{10 + i} stores an orange compass.", at=T + i * WEEK) for i in range(4)
        ]
        packed = m.add(PACKED, at=T + 4 * WEEK)
        sent = m.add(SENT, at=T + 5 * WEEK)
        receipt = m.add(RECEIVED, at=T + 6 * WEEK)
        assert {(packed, sent), (receipt,)} <= threads(m)
        named = m.update(receipt, text="Juniper received the compass in parcel Z17.")
        assert (packed, sent, named) in threads(m)
        m.delete(boxes[0])
        unnamed = m.update(named, text=RECEIVED)
        assert (packed, sent, unnamed) in threads(m)


def test_two_segments_of_one_recording_are_not_independent_sources():
    turns = [
        {"start": 0, "end": 5, "text": PACKED},
        {"start": 10, "end": 12, "text": SENT},
    ]
    with Memory() as m:
        tape = m.add(
            stream="audio", at=T, end=T + timedelta(seconds=15), data={"chunks": turns}
        )
        assert len(m.search(stream="audio")) == 2
        receipt = m.add(RECEIVED, at=T + WEEK)
        assert threads(m) == {(tape,), (receipt,)}


def test_tentative_destination_cannot_confirm_a_receipt():
    with Memory() as m:
        box = m.add(PACKED, at=T)
        draft = m.add("Maybe parcel Z17 ships to Juniper.", at=T + WEEK)
        receipt = m.add(RECEIVED, at=T + 2 * WEEK)
        assert threads(m) == {(box, draft), (receipt,)}
        sent = m.update(draft, text=SENT)
        assert threads(m) == {(box, sent, receipt)}


def test_a_conflicting_tracking_code_overrides_the_two_indirect_clues():
    with Memory() as m:
        box = m.add(PACKED, at=T)
        sent = m.add(SENT, at=T + WEEK)
        receipt = m.add(RECEIVED, at=T + 2 * WEEK)
        assert threads(m) == {(box, sent, receipt)}
        corrected = m.update(receipt, text="Juniper received the compass in parcel Q18.")
        assert threads(m) == {(box, sent), (corrected,)}
