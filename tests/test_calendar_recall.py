"""Recall can use the UTC event clock even when nobody wrote the date."""

from datetime import datetime, timedelta, timezone

from timem import Memory

T = datetime(2024, 3, 7, 12, tzinfo=timezone.utc)
DAY = timedelta(days=1)


def test_iso_day_uses_utc_across_a_leap_day_boundary():
    with Memory() as m:
        late = m.add("Shutters closed", at="2024-03-01T00:30:00+02:00")
        early = m.add("Bakery opened", at="2024-03-01T00:00:00Z")
        assert m.recall("2024-02-29").sources == (late,)
        assert m.recall("2024-03-01").sources == (early,)
        assert not m.recall("2024-02-30").sources


def test_chinese_question_finds_a_day_without_any_shared_words():
    with Memory() as m:
        m.add("写完初稿", at=T - DAY)
        target = m.add("寄出样书", at=T)
        m.add("收到回信", at=T + DAY)
        assert m.recall("2024年3月7日发生了什么？").sources == (target,)


def test_english_month_and_both_day_orders():
    with Memory() as m:
        first = m.add("Pack the tent", at=T)
        second = m.add("Reach the summit", at=T + DAY)
        m.add("Return the map", at=T + 31 * DAY)
        assert set(m.recall("March 2024").sources) == {first, second}
        assert m.recall("March 7, 2024").sources == (first,)
        assert m.recall("8 March 2024").sources == (second,)


def test_same_day_keyword_beats_both_earlier_and_later_noise():
    with Memory() as m:
        m.add("Finished lunch", at=T - timedelta(hours=1))
        target = m.add("Cobalt project approved", at=T)
        m.add("Bought flowers", at=T + timedelta(hours=1))
        assert m.recall("Cobalt project on 2024-03-07", limit=1).sources == (target,)


def test_calendar_candidates_obey_the_complete_read_scope():
    scope = dict(user_id="fern", stream="notes", topic="garden")
    with Memory() as m:
        target = m.add("Pruned roses", at=T, **scope)
        for change in ({"user_id": "oak"}, {"stream": "chat"}, {"topic": "errands"}):
            m.add("Bought gloves", at=T, **(scope | change))
        m.add("Spread compost", at=T - timedelta(hours=1), **scope)
        m.add("Watered herbs", at=T + timedelta(hours=1), **scope)
        assert m.recall("2024-03-07", start=T, end=T, **scope).sources == (target,)


def test_late_observation_date_correction_and_deletion_replay_independently():
    with Memory() as m:
        first = m.add("Parcel left", at=T, observed_at=T + 2 * DAY)
        moved = m.update(first, at=T + DAY, observed_at=T + 3 * DAY)
        m.delete(moved, observed_at=T + 4 * DAY)
        for days, before, after in (
            (1, (), ()),
            (2, (first,), ()),
            (3, (), (moved,)),
            (4, (), ()),
        ):
            cutoff = T + days * DAY
            assert m.recall("2024-03-07", as_of=cutoff).sources == before
            assert m.recall("2024-03-08", as_of=cutoff).sources == after
