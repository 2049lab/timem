"""Behavioral checks using the public API, with no supplied topics unless stated."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from timem import Change, Finding, Memory, Stream, to_json

T = datetime(2024, 1, 2, tzinfo=timezone.utc)
H = timedelta(hours=1)
D = timedelta(days=1)


def test_one_handle_many_users_is_explicit_and_never_leaks_state(tmp_path):
    path = tmp_path / "shared.db"
    with Memory(path) as m:
        a = m.add(
            [{"role": "user", "content": "Adopted a cat called Atlas."}],
            user_id="a",
            source="1",
        )
        b = m.add(
            messages={"role": "user", "content": "Atlas is a mountain."},
            user_id="b",
            source="1",
        )
        assert not m.recall("Atlas").sources
        assert not m.timeline()
        assert m.recall("Atlas", user_id="a").sources == (a,)
        assert m.get(b, user_id="b").data["messages"][0]["role"] == "user"
        cat = m.search("What is my cat called?", user_id="a")[0]
        assert m.trace(cat, user_id="a") == [cat]
        assert not m.search("What is my cat called?", user_id="a", literal=True)
        assert m.timeline(user_id="b")[0].segments[0].ref == b
        with pytest.raises(PermissionError):
            m.trace(cat, user_id="b")
        with pytest.raises(PermissionError):
            m.get(b)
        with pytest.raises(PermissionError):
            m.delete(b, user_id="a")
        updated = m.update(a, user_id="a", messages=["Atlas likes apples."])
        assert m.get(updated, user_id="a").data["messages"] == ["Atlas likes apples."]
        text = m.update(updated, user_id="a", text="Atlas likes pears.")
        assert m.search("pears", user_id="a")[0].ref == text
        assert not m.search("apples", user_id="a")
        m.delete(text, user_id="a")
        assert len(m.versions(a, user_id="a")) == 4
        assert not m.recall("Atlas", user_id="a").sources
        assert (
            m.ingest([Change("notes", "n", 1, at=T, text="snow")], user_id="b")[0].user == "b"
        )
    with Memory(path, user="b") as m:
        assert m.recall("Atlas").sources == (b,)
        with pytest.raises(PermissionError):
            m.search(user_id="a")
        with pytest.raises(PermissionError):
            m.add("anything", user_id="default")
        with pytest.raises(ValueError):
            m.recall("anything", user_id="")


def test_cross_stream_reactivation_does_not_invent_causal_links():
    with Memory() as m:
        old = m.add("RX17 was refused because the ramp was too steep.", stream="document", at=T)
        bridge = m.add("Badge QX31 replaced RX17.", stream="chat", at=T + 25 * D)
        current = m.add("The Kestrel team applied with QX31.", at=T + 110 * D)
        m.add("Another team applied for lunch vouchers.", at=T + 111 * D)
        assert m.recall("Kestrel", effort="low").sources == (current,)
        assert m.recall("Kestrel").sources == (bridge, current)
        deep = m.recall("Kestrel", effort="high")
        assert deep.sources == (old, bridge, current)
        assert all(not s.basis for ep in deep.episodes for s in ep.segments)
        assert m.recall("Kestrel", effort="high", start=T + D).sources == (bridge, current)
        assert m.recall("Kestrel", effort="high", stream="notes").sources == (current,)
        assert not m.recall("unrelated comet eclipse").sources
        assert json.loads(to_json(deep))["overview"] == deep.overview
        m.delete(bridge)
        assert m.recall("Kestrel", effort="high").sources == (current,)


def test_late_bridge_and_revision_never_cross_the_snapshot():
    with Memory() as m:
        old = m.add("RX17 was refused.", at=T, observed_at=T)
        current = m.add("Kestrel requested QX31.", at=T + 2 * H, observed_at=T + 2 * H)
        bridge = m.add("QX31 replaced RX17.", at=T + H, observed_at=T + 3 * H)
        edited = m.update(bridge, text="QX31 replaced CL98.", observed_at=T + 4 * H)
        m.delete(edited, observed_at=T + 5 * H)

        def read(n):
            return m.recall("Kestrel", effort="high", as_of=T + n * H).sources

        assert read(1) == ()
        assert read(2) == (current,)
        assert read(3) == (old, bridge, current)
        assert read(4) == (edited, current)
        assert read(5) == (current,)


def test_first_motivation_survives_repeated_updates_and_bounded_preview():
    with Memory() as m:
        first = m.add("We started Kestrel because the ferry shut down.", at=T)
        for day in range(1, 121):
            last = m.add(f"Kestrel daily report {day}", at=T + day * D)
        for query in ("", "Kestrel"):
            story = m.recall(query, limit=6, budget=180)
            assert story.truncated
            assert len(story.sources) <= 6
            assert first in story.sources and last in story.sources
            assert "ferry" in story.overview and "120" in story.overview
            assert len(story.overview) <= 180
        assert m.recall("Kestrel", limit=1).sources == (last,)
        assert m.recall("Kestrel", end=T + 10 * D).sources[0] == first
        assert "120" not in m.recall("Kestrel", end=T + 10 * D).overview


def test_short_overview_reopens_a_matching_turn_and_retains_the_original():
    with Memory() as m:
        text = "Intro. " * 250 + "Found the Kestrel permit in the drawer."
        ref = m.add(["Initial note.", text, "Finished."])
        for n in [1, 5, 19, 32, 85, 240]:
            story = m.recall("Kestrel", budget=n)
            assert 0 < len(story.overview) <= n
            assert story.sources == (ref,)
            if n >= 85:
                assert "Kestrel" in story.overview
        assert m.get(ref).data["messages"][1] == text
        assert story.episodes[0].segments[0].points[1].locator == "$.messages[1]"


def test_no_manual_topic_for_chinese_and_mixed_identifiers():
    with Memory() as m:
        first = m.add("因为潮水上涨，海岸步道需要绕行。", at=T)
        m.add("去图书馆还书。", at=T + H / 3)
        second = m.add({"role": "user", "content": "海岸步道改为经由B72通行。"}, at=T + H)
        third = m.add("B72通行证已经发出。", at=T + 30 * D)
        episodes = m.timeline()
        assert len(episodes) == 3
        assert [s.ref for s in episodes[0].segments] == [first, second]
        assert m.recall("海岸步道为什么改了？").sources == (first, second, third)
        assert m.search("B72")[0].ref == third


def test_querying_a_processor_can_follow_explicit_citations_without_sharing_words():
    def decide(e, c):
        prior = c.recall("beacon", streams="notes")
        return Finding("Rehearse" if prior else "Wait")

    policy = Stream("review", processor=decide, read=("notes",))
    with Memory(streams=[policy]) as m:
        earlier = m.add("Beacon ready", at=T)
        result = m.add("Ready?", stream="review", at=T + H)
        assert m.recall("Rehearse").sources == (earlier, result)
        assert m.recall("Rehearse", stream="review").sources == (result,)
        assert m.recall("Rehearse", start=T + H).sources == (result,)
        m.delete(earlier)
        assert not m.recall("Rehearse").sources


@pytest.mark.parametrize(
    "kw",
    [{"effort": "infinite"}, {"effort": None}, {"budget": True}, {"budget": 0}, {"limit": 0}],
)
def test_invalid_recall_limits(kw):
    with Memory() as m, pytest.raises(ValueError):
        m.recall("parcel", **kw)


def test_single_character_and_empty_queries_are_distinct():
    with Memory() as m:
        ref = m.add("茶叶放在橱柜里。")
        m.add("小猫睡着了。")
        assert m.recall("茶").sources == (ref,)
        assert len(m.recall().sources) == 2
        assert not m.recall("   ").sources


@pytest.mark.parametrize("code", ["A1", "x82", "99b", "W3820"])
def test_short_identifiers_can_link_accounts_across_languages(code):
    with Memory() as m:
        intro = m.add(f"Wind tunnel booking {code}", at=T)
        receipt = m.add(f"已收到{code}的回执。", at=T + H)
        m.add("无关的编号，123。", at=T + H)
        assert m.recall("wind tunnel").sources == (intro, receipt)
