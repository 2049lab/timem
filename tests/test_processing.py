from datetime import datetime, timedelta, timezone

import pytest

from timem import Finding, Memory, Point, Stream

T = datetime(2021, 6, 3, tzinfo=timezone.utc)
H = timedelta(hours=1)


def test_dialogue_is_split_and_all_turns_are_searchable():
    messages = [
        {"role": "user", "content": "Why is it dark?"},
        {"role": "assistant", "content": "Tried a spare fuse."},
        {"text": "Tried another bulb."},
        {"text": "还是不亮。"},
        {"text": "Instead check the switch."},
        {"text": "Bring paper", "topic": "drawing"},
        {"text": "Coffee?", "stage": "unknown", "topic": "drawing"},
        {"text": "Who has tools?"},
    ]
    with Memory(streams=[Stream("workshop", "ai", rules=(("还是", "feedback"),))]) as m:
        ref = m.add(stream="workshop", topic="light", data={"messages": messages})
        assert len(m.timeline()) == 2
        (segment,) = m.search("FUSE")
        assert "fuse" not in segment.text and m.search("还是不亮") == [segment]
        assert [p.stage for p in segment.points] == [
            "trigger",
            "action",
            "action",
            "feedback",
            "turn",
            "open",
        ]
        assert segment.points[1] == Point(
            "action", "assistant: Tried a spare fuse.", "$.messages[1].content"
        )
        assert segment.points[-1].locator == "$.messages[7].text"
        (other,) = m.search(topic="drawing")
        assert other.ref == ref and other.link != segment.link
        assert [p.stage for p in other.points] == ["unknown", "unknown"]
        assert not m.search("paper", topic="light")


@pytest.mark.parametrize(
    "kind,data,expected,locator",
    [
        (
            "sensor",
            {"samples": [-1, 3, 4], "unit": "m"},
            "n=3 min=-1 mean=2 max=4 m",
            "$.samples",
        ),
        ("audio", {"transcript": "hello"}, "hello", "$.transcript"),
        ("image", {"caption": "snow"}, "snow", "$.caption"),
        ("video", {"caption": "first frame"}, "first frame", "$.caption"),
        (
            "document",
            {"sections": ["Introduction", "Finale"]},
            "section: Introduction · section: Finale",
            "$.sections",
        ),
        ("activity", {"name": "jogging"}, "jogging", "$.name"),
        ("event", {"name": "start"}, "start", "$.name"),
    ],
)
def test_builtins(kind, data, expected, locator):
    with Memory() as m:
        ref = m.add(stream=kind, data=data)
        (s,) = m.search()
        assert (s.ref, s.text, s.status, s.locator) == (ref, expected, "ready", locator)


@pytest.mark.parametrize("kind", ["audio", "transcript", "video"])
def test_timecodes(kind):
    with Memory() as m:
        m.add(stream=kind, data={"chunks": [{"speaker": "B", "text": "Go.", "seconds": 12.5}]})
        assert m.search()[0].points[0] == Point("unknown", "B: Go.", "$.chunks[0].text @ 12.5s")


@pytest.mark.parametrize(
    "kind", ["audio", "video", "image", "opaque", "sensor", "document", "chat"]
)
def test_without_recognizer_keep_a_locatable_pending_segment(kind):
    with Memory() as m:
        r = m.add(stream=kind, uri="file:clip.bin", topic="walk", at=T)
        (s,) = m.search()
        assert s.ref == r and s.status == "pending" and s.at == T
        assert m.get(s.ref).uri == "file:clip.bin"
        assert "[pending]" in m.recall("walk").overview


def test_processor_can_compose_with_default_or_return_no_findings():
    def enrich(e, c):
        if e.uri:
            return []
        yield from c.default()
        yield Finding(c.guide, topic="second")

    with Memory(streams=[Stream("n", processor=enrich, guide="ask for evidence")]) as m:
        m.add("one", stream="n", topic="first")
        assert m.search("ask")[0].topic == "second"
        assert m.search("one")[0].topic == "first"
        m.add(stream="n", uri="file:sample")
        assert m.search()[0].status == "pending"


def test_episodes_join_by_topic_and_time_not_by_adjacency():
    with Memory() as m:
        r = m.add("a", topic="hike", at=T, end=T + 4 * H)
        m.add("b", topic="dinner", at=T + H)
        m.add("c", topic="hike", at=T + 2 * H)
        m.add("d", topic="hike", at=T + 5 * H)
        m.add("e", topic="hike", at=T + 10 * H)
        m.add("x", at=T)
        m.add("y", at=T)
        assert len(m.timeline(gap=H)) == 5
        story = m.recall(topic="hike", gap=H)
        assert [e.summary for e in story.episodes] == ["a / c / d", "e"]
        assert story.sources[0] == r and not story.truncated
        short = m.recall(topic="hike", limit=2)
        assert short.truncated and [e.summary for e in short.episodes] == ["d", "e"]
        assert len(m.timeline(topic="hike", gap=10 * H)) == 1
        with pytest.raises(ValueError):
            m.search(limit=0)
        with pytest.raises(ValueError):
            m.timeline(gap=-H)


def test_history_filters_topic_before_budget_and_tracks_topic_corrections():
    def interpret(e, c):
        match = c.history("notes", topic=e.topic, limit=1)
        return Finding(match[0].text if match else "unknown")

    with Memory(streams=[Stream("report", processor=interpret, read=("notes",))]) as m:
        m.add("start", topic="hike", at=T)
        later = m.add("stop", topic="lunch", at=T + H)
        m.add(stream="report", topic="hike", at=T + 2 * H)
        assert m.search(stream="report")[0].text == "start"
        updated = m.update(later, topic="hike")
        assert m.trace(m.search(stream="report")[0])[-1].ref == updated


def test_attachment_only_turn_keeps_its_position_and_pending_status():
    with Memory() as m:
        m.add(
            stream="chat",
            topic="map",
            data={"messages": ["Can you send a photo?", {"uri": "file:map.png"}, "Thanks."]},
        )
        media, dialogue = m.search(topic="map")
        assert media.status == "pending" and media.locator == "$.messages[1]"
        assert media.text == "file:map.png"
        assert dialogue.points[-1].locator == "$.messages[2]"
        assert m.get(media.ref).data["messages"][1]["uri"] == media.text
