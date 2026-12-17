"""A durable memory evolves with its evidence, independently of the questions asked."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from timem import Memory, Recognizer, Stream, to_json

T = datetime(2024, 5, 1, tzinfo=timezone.utc)
D = timedelta(days=1)
M = timedelta(minutes=1)


def reading(value, **extra):
    return {"name": "tempo", "value": value, "unit": "bpm", "subject": "duet", **extra}


def test_new_performance_vs_corrected_measurement_and_uncertain_claim(tmp_path):
    path = tmp_path / "music.db"
    with Memory(path) as m:
        lesson = m.add(stream="sensor", at=T, observed_at=T, data=reading(60))
        later = m.add(
            stream="audio", at=T + D, observed_at=T + D, data={"observations": [reading(96)]}
        )
        guess = m.add(
            stream="activity",
            at=T + 2 * D,
            observed_at=T + 2 * D,
            data=reading(84, status="uncertain"),
        )
        assert m._db.execute(
            "SELECT COUNT(DISTINCT memory),COUNT(DISTINCT episode) FROM steps"
        ).fetchone()[:] == (1, 3)
        edited = m.update(later, data={"observations": [reading(69)]}, observed_at=T + 3 * D)
    with Memory(path) as m:
        (old,) = m.memories(as_of=T + 2 * D)
        (now,) = m.memories()
        assert old.id == now.id
        assert old.sources == (lesson, later, guess)
        assert now.sources == (lesson, edited, guess)
        assert "96" in old.current.summary and "69" in now.current.summary
        assert "96" not in now.overview
        assert "[uncertain]" in now.overview
        assert now.current.segments[0].locator == "$.observations[0].value"
        assert [ep.phase for ep in now.episodes] == ["started", "changed", "uncertain"]
        assert json.loads(to_json(now))["current_id"] == now.current.id
        m.delete(edited, observed_at=T + 4 * D)
        assert m.memories()[0].current.segments[0].ref == lesson
        assert m.memories(as_of=T + 3 * D) == [now]
        m.delete(lesson, observed_at=T + 5 * D)
        assert m.memories()[0].current is None


@pytest.mark.parametrize("topic", [None, "show"])
def test_uncertain_measurement_does_not_commit_a_new_value(topic):
    with Memory() as m:
        for i, (value, status) in enumerate([(60, "ready"), (88, "uncertain"), (60, "ready")]):
            m.add(
                stream="sensor",
                data=reading(value, status=status),
                topic=topic,
                at=T + i * M,
                observed_at=T + i * M,
            )
        (story,) = m.memories()
        assert [ep.phase for ep in story.episodes] == ["started", "uncertain", "continued"]
        assert story.current == story.episodes[-1]
        assert m.memories(as_of=T + M)[0].current == story.episodes[0]


def test_measurement_identity_uses_subject_and_unit_even_with_a_shared_topic():
    with Memory() as m:
        for i, meta in enumerate(({}, {"subject": "solo"}, {"unit": "Hz"}, {})):
            m.add(stream="event", data=reading(60 + i, **meta), at=T + i * M, topic="show")
        assert sorted(len(s.episodes) for s in m.memories()) == [1, 1, 2]
        assert len(m.timeline()) == 4


def test_extractor_needs_no_caller_labels_and_cannot_leak_across_snapshots(tmp_path):
    calls = []

    def read(text):
        calls.append(text)
        return [reading(int(text.split()[0]))]

    streams = [Stream("log", want=("observations",))]
    path = tmp_path / "music.db"
    with Memory(
        path, streams=streams, recognizers={"observations": Recognizer("1", read, ("text",))}
    ) as m:
        a = m.add("60 beats per minute", stream="log", at=T, observed_at=T)
        b = m.add("84 beats per minute", stream="log", at=T + D, observed_at=T + D)
        m.add(
            "private", user_id="other", stream="log", at=T, data={"observations": [reading(80)]}
        )
        assert calls == ["60 beats per minute", "84 beats per minute"]
    with Memory(path, streams=streams) as m:
        assert m.memories("duet")[0].sources == (a, b)
        assert m.memories("duet", as_of=T)[0].sources == (a,)
        assert m.memories("duet", user_id="other")[0].sources[0].user == "other"
        assert not m.search("private")
        assert not m.get(a).data.get("text")


def test_a_filtered_question_never_reopens_an_excluded_episode():
    with Memory() as m:
        start = m.add("Opened crate PX42 in the loft.", stream="chat", at=T, observed_at=T)
        end = m.add("Moved crate PX42 to the kitchen.", at=T + D, observed_at=T + D)
        assert m.recall("loft").sources == (start, end)
        assert m.recall("loft", limit=1).sources == (start,)
        for filters in ({"stream": "chat"}, {"end": T}, {"as_of": T}):
            result = m.recall("loft", **filters)
            assert result.sources == (start,)
            assert "kitchen" not in to_json(result)
        assert m.recall("kitchen", start=T + D).sources == (end,)


def test_pending_and_unknown_observations():
    with Memory() as m:
        m.add(stream="image", uri="media:missing", at=T)
        assert m.memories()[0].current is None
        for invalid in ({"name": "size"}, {"value": 0}, reading([])):
            with pytest.raises(ValueError):
                m.add(data={"observations": [invalid]})
        assert len(m.timeline()) == 1


def test_last_completed_reading_wins_even_if_its_recording_began_earlier():
    with Memory() as m:
        m.add(stream="sensor", at=T + M, data=reading(70))
        interval = m.add(stream="sensor", at=T, end=T + 2 * M, data=reading(75))
        assert m.memories()[0].current.segments[0].ref == interval
