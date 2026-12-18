"""A recording's internal clock locates evidence without changing source visibility."""

from datetime import datetime, timedelta, timezone

import pytest

from timem import Finding, Memory, Stream

T = datetime(2025, 1, 1, tzinfo=timezone.utc)
S = timedelta(seconds=1)
URI = "camera.mp4"
TURNS = [
    {"start": 0, "end": 10, "text": "cobalt"},
    {"start": 110, "end": 120, "text": "hazelnut"},
]


def group(episodes, word):
    (episode,) = [ep for ep in episodes if any(s.text == word for s in ep.segments)]
    return {s.text for s in episode.segments}


@pytest.mark.parametrize("field", ["chunks", "subtitles", "segments"])
def test_second_level_search_and_half_open_pairing(field):
    with Memory() as m:
        ref = m.add(stream="video", uri=URI, at=T, end=T + 180 * S, data={field: TURNS})
        m.add("otter", stream="image", uri=URI, at=T + 115 * S)
        m.add("dolphin", stream="image", uri=URI, at=T + 120 * S)
        window = {"start": T + 114 * S, "end": T + 116 * S}
        (spoken,) = m.search(stream="video", **window)
        assert spoken.ref == ref and spoken.text == "hazelnut"
        assert (spoken.at, spoken.end) == (T, T + 180 * S)
        assert spoken.interval == (T + 110 * S, T + 120 * S)
        assert not m.search("cobalt", **window)
        assert not m.recall("cobalt", **window).sources
        (episode,) = m.timeline(**window)
        assert (episode.at, episode.end) == spoken.interval
        assert group(m.timeline(), "hazelnut") == {"hazelnut", "otter"}
        for word in ("hazelnut", "otter"):
            assert group(m.recall(word, limit=2).episodes, word) == {"hazelnut", "otter"}
        assert ref not in m.recall("dolphin", limit=2).sources


def test_frame_caption_can_match_an_independent_custom_interval():
    def process(event, context):
        return Finding("orchard", span=(0, 1))

    with Memory(streams=[Stream("mic", "audio", processor=process)]) as m:
        m.add(stream="mic", uri=URI, at=T, end=T + 60 * S)
        m.add(
            stream="video",
            uri=URI,
            at=T,
            end=T + 60 * S,
            data={"frames": [{"seconds": 0.5, "caption": "prism"}]},
        )
        (voice,) = m.search("orchard")
        (picture,) = m.search("prism")
        assert voice.interval == (T, T + S)
        assert picture.interval == (T + S / 2, T + S / 2)
        assert group(m.timeline(), "prism") == {"prism", "orchard"}
        assert group(m.recall("prism", limit=2).episodes, "prism") == {"prism", "orchard"}


def test_missing_duration_preserves_the_locator_without_guessing_absolute_time():
    with Memory() as m:
        ref = m.add(stream="audio", uri=URI, at=T, data={"chunks": TURNS})
        (part,) = m.search("hazelnut")
        assert part.interval == (T, T)
        assert part.locator == "$.chunks[1] @ 110s–120s"
        assert not m.search("hazelnut", start=T + 110 * S)
        m.add("cedar", stream="video", uri=URI, at=T, end=T + S)
        assert ref not in m.recall("cedar", limit=2).sources


def test_middle_frame_is_selected_before_any_candidate_limit():
    with Memory() as m:
        track = m.add("lantern", stream="audio", uri=URI, at=T, end=T + 100 * S)
        for i in range(1, 17):
            m.add(f"tile {i}", stream="image", uri=URI, at=T + i * S)
        middle = m.add("kite", stream="image", uri=URI, at=T + 50 * S)
        assert set(m.recall("lantern", limit=2).sources) == {track, middle}
        assert m.recall("lantern", limit=1).sources == (track,)


def test_overlapping_intervals_choose_earliest_finish_even_when_midpoint_is_farther():
    with Memory() as m:
        first = m.add("lichen", stream="audio", uri=URI, at=T, end=T + 90 * S)
        m.add("topaz", stream="audio", uri=URI, at=T + 80 * S, end=T + 91 * S)
        photo = m.add("spruce", stream="image", uri=URI, at=T + 85 * S)
        assert group(m.timeline(), "spruce") == {"lichen", "spruce"}
        assert set(m.recall("spruce", limit=2).sources) == {first, photo}
        assert photo not in m.recall("topaz", limit=2).sources


def test_companions_stay_in_the_visible_user_stream_topic_and_recording():
    with Memory() as m:
        shot = m.add("violin", stream="image", uri=URI, at=T)
        for scope in (
            {"user_id": "other"},
            {"topic": "elsewhere"},
            {"uri": "other.mp4"},
            {"stream": "image"},
        ):
            options = {"uri": URI, "stream": "audio", **scope}
            m.add("mango", at=T, end=T + S, **options)
        assert m.recall("violin").sources == (shot,)
        voice = m.add("cedar", stream="audio", uri=URI, at=T, end=T + S)
        assert set(m.recall("violin", limit=2).sources) == {shot, voice}
        assert m.recall("violin", stream="image").sources == (shot,)


def test_parent_visibility_revisions_and_deletion_are_replayed_at_each_cutoff():
    with Memory() as m:
        photo = m.add(
            "violet", stream="image", uri=URI, at=T + 115 * S, observed_at=T + 115 * S
        )
        original = m.add(
            stream="audio",
            uri=URI,
            at=T,
            end=T + 180 * S,
            observed_at=T,
            data={"chunks": TURNS},
        )
        revised = m.update(original, data={"chunks": [TURNS[0]]}, observed_at=T + 200 * S)
        m.delete(photo, observed_at=T + 220 * S)
        assert not m.recall("hazelnut", as_of=T + 130 * S).sources
        for second, expected in (
            (130, {photo}),
            (190, {original, photo}),
            (210, {photo}),
            (230, set()),
        ):
            assert set(m.recall("violet", limit=2, as_of=T + second * S).sources) == expected
        assert m.search("cobalt")[0].ref == revised
        assert group(m.timeline(as_of=T + 190 * S), "violet") == {"hazelnut", "violet"}


def test_continuous_tracks_can_supply_context_without_a_permanent_join():
    with Memory() as m:
        a = m.add("crocus", stream="video", uri=URI, at=T, end=T + 20 * S)
        b = m.add("pruning", stream="audio", uri=URI, at=T + 2 * S, end=T + 12 * S)
        m.add("watering", stream="audio", uri=URI, at=T + 12 * S, end=T + 22 * S)
        assert set(m.recall("crocus", limit=2).sources) == {a, b}
        assert m.memories("crocus")[0].sources == (a,)
        assert m.recall("crocus", stream="video").sources == (a,)
