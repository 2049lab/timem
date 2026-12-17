from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from timem import Context, Event, Finding, Hint, Link, Memory, Point, Ref, Stream
from timem.processors import messages

T = datetime(2025, 2, 4, tzinfo=timezone.utc)
H = timedelta(hours=1)


def test_message_shortcuts_share_identity_and_keep_extra_source_fields():
    original = {"role": "user", "content": "Check the glaze."}
    extra = {"channel": "studio"}
    with Memory() as m:
        ref = m.add(original, source="one", data=extra)
        assert ref.stream == "chat"
        assert m.add(messages=[original], source="one", data=extra) == ref
        assert m.get(ref).data == {**extra, "messages": [original]}
        assert extra == {"channel": "studio"}
        revised = m.update(ref, messages=["Let it dry."])
        assert m.get(revised).data == {**extra, "messages": ["Let it dry."]}
        assert not m.search("glaze")
        final = m.update(revised, text="Ready.")
        assert m.get(final).data == extra
        assert not m.search("dry")
        with pytest.raises(ValueError):
            m.add("two", messages=[original])
        with pytest.raises(ValueError):
            m.add([original], data={"messages": [original]})
        with pytest.raises(ValueError):
            m.update(final, messages=[original], text="two")


def test_single_message_and_untagged_exchanges_keep_turn_positions():
    first = {"role": "user", "content": "Is the kiln ready?"}
    turns = [
        first,
        {"role": "assistant", "content": "Still cooling."},
        {"role": "user", "content": "Where is the clay?"},
        {"role": "assistant", "content": "In the studio."},
    ]
    assert messages(first) == [first]
    with Memory() as m:
        ref = m.add(stream="inbox", data={"messages": messages(turns)})
        (previous,) = m.search("kiln")
        (current,) = m.search("clay")
        assert previous.ref == current.ref == ref and previous.part != current.part
        assert previous.points[-1].text == "assistant: Still cooling."
        assert current.points[0] == Point(
            "trigger", "user: Where is the clay?", "$.messages[2].content"
        )
        assert m.get(ref).data["messages"] == turns
        m.update(ref, topic="ceramics")
        assert len(m.search(topic="ceramics")[0].points) == 4


def test_assistant_reply_can_follow_a_tagged_user_turn():
    turns = [
        {"role": "user", "topic": "kiln", "text": "Warm yet?"},
        {"role": "assistant", "content": "Almost."},
        {"role": "user", "content": "Any clay left?"},
        {"role": "assistant", "content": "Two bags."},
    ]
    with Memory() as m:
        m.add(stream="chat", data={"messages": turns})
        assert m.search("almost")[0].topic == "kiln"
        assert m.search("bags")[0].topic is None


@pytest.mark.parametrize("bad", [[], None, "hello", {"mistyped": 1}, ["ok", 7]])
def test_invalid_message_inputs(bad):
    with pytest.raises((ValueError, TypeError)):
        messages(bad)
    if bad is not None:
        with Memory() as m, pytest.raises((ValueError, TypeError)):
            m.add(messages=bad)


def test_mixed_content_preserves_unknown_parts_without_echoing_opaque_data():
    content = [
        {"type": "input_text", "text": "Inspect this tile."},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,opaque"}},
        {"type": "output_text", "text": "Look near the rim."},
        {"type": "audio", "data": "opaque"},
        "Thanks.",
        {"type": "unrecognized", "text": "opaque"},
    ]
    with Memory() as m:
        ref = m.add(
            stream="ai", data={"messages": messages({"role": "user", "content": content})}
        )
        assert m.get(ref).data["messages"][0]["content"] == content
        assert not m.search("opaque")
        (ready,) = m.search("rim")
        assert [p.locator for p in ready.points] == [
            "$.messages[0].content[0].text",
            "$.messages[0].content[2].text",
            "$.messages[0].content[4]",
        ]
        assert {s.locator for s in m.search() if s.status == "pending"} == {
            "$.messages[0].content[1]",
            "$.messages[0].content[3]",
            "$.messages[0].content[5]",
        }


def _reader(rows, limit=3):
    item = Event(Ref("reader", "checks", "current", 1), T + H, T + H, T + H, "", None, None, {})
    policy = Stream("checks", read=("notes",), lookback=H, limit=limit)
    return Context(item, policy, lambda *args: rows(*args), recall=rows)


def test_ranked_and_recent_reads_share_requirements_and_budget():
    requests = []

    def rows(*args):
        requests.append(args)
        for i in range(5):
            link = Link(Ref("reader", "notes", str(i), 1), 0)
            yield Hint(link, T, T, None, "clay", "ready"), {"notes"}, T

    ctx = _reader(rows)
    recent = ctx.history("notes", limit=1)
    ranked = ctx.recall("clay", streams="*", within=H, limit=20, effort="high")
    assert len(recent) == 1 and len(ranked) == 2
    assert ctx.history("notes") == ctx.recall("clay") == ()
    assert requests == [(("notes",), T, 1, None), ("clay", ("checks", "notes"), T, 2, "high")]
    with pytest.raises(PermissionError):
        ctx.recall("clay", streams="private")
    with pytest.raises(ValueError):
        ctx.recall("clay", within=2 * H)
    with pytest.raises(ValueError):
        ctx.recall("clay", effort="unknown")
    with pytest.raises(ValueError):
        ctx.recall("   ")
    ctx.history()
    ctx.recall("clay")
    with pytest.raises(RuntimeError, match="8"):
        ctx.recall("clay")


def test_ranked_hints_must_respect_scope_including_indirect_dependencies():
    link = Link(Ref("reader", "notes", "earlier", 1), 0)
    h = Hint(link, T, T, None, "clay", "ready")
    for row in [
        (replace(h, link=Link(replace(link.ref, user="other"), 0)), {"notes"}, T),
        (replace(h, link=Link(replace(link.ref, stream="checks"), 0)), {"checks"}, T),
        (replace(h, end=T + H), {"notes"}, T),
        (h, {"notes", "private"}, T),
        (h, {"notes"}, T - H),
    ]:
        ctx = _reader(lambda *args, hit=row: [hit])
        with pytest.raises(PermissionError):
            ctx.recall("clay", streams="notes")


def test_citations_select_visible_evidence_but_all_reads_remain_dependencies():
    def interpret(event, ctx):
        new, old = ctx.history("notes")
        return [
            Finding("all"),
            Finding("earlier", citations=(old.link, old.link)),
            Finding(f"uncited {new.text}", citations=()),
        ]

    def limited(event, ctx):
        return Finding("visible" if ctx.history("report") else "hidden")

    streams = [
        Stream("report", processor=interpret, read=("notes",)),
        Stream("limited", processor=limited, read=("report",)),
    ]
    with Memory(streams=streams) as m:
        first = m.add("first", at=T)
        second = m.add("second", at=T + H)
        m.add(stream="report", at=T + 2 * H)
        selected = {s.text: s for s in m.search(stream="report")}
        assert [link.ref for link in selected["all"].basis] == [second, first]
        assert [s.ref for s in m.trace(selected["earlier"])[1:]] == [first]
        assert selected["uncited second"].basis == ()
        m.add(stream="limited", at=T + 3 * H)
        assert m.search(stream="limited")[0].text == "hidden"
        m.update(second, text="changed")
        assert m.search("uncited changed")[0].basis == ()


def test_unread_link_rejected_even_if_source_exists():
    def guess(event, ctx):
        return Finding("guess", citations=(Link(other, 0),))

    with Memory(streams=[Stream("report", processor=guess, read=("notes",))]) as m:
        other = m.add("first", at=T)
        with pytest.raises(ValueError, match="citations"):
            m.add(stream="report", at=T + H)
        assert not m.search(stream="report")


def test_ranked_context_tracks_empty_reads_and_respects_event_and_observation_times():
    def choose(event, ctx):
        hits = ctx.recall("glaze", streams="notes", limit=1)
        return Finding(hits[0].text if hits else "missing")

    with Memory(streams=[Stream("report", processor=choose, read=("notes",))]) as m:
        m.add("glaze from the future", at=T + 3 * H, observed_at=T + 3 * H)
        m.add(stream="report", at=T + 2 * H, observed_at=T + 2 * H)
        assert m.search(stream="report")[0].text == "missing"
        report = m.add("glaze is ready", at=T, observed_at=T + 4 * H)
        result = m.search(stream="report")[0]
        assert m.trace(result)[1].ref == report
        assert m.search(stream="report", as_of=T + 3 * H)[0].text == "missing"
        m.delete(report, observed_at=T + 5 * H)
        assert m.search(stream="report")[0].text == "missing"
