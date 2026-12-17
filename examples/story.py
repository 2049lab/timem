"""From a project overview to a late test report and an exact chat turn."""

from datetime import timedelta

from timem import Context, Event, Finding, Memory, Stream

PROJECT = "lantern-walk"


def review(event: Event, ctx: Context) -> Finding:
    # The test result is only meaningful with the requirement from the design discussion.
    brief = ctx.history("crew", topic=event.topic, within=timedelta(days=3), limit=4)
    if not any("wind test" in h.text for h in brief):
        return Finding("No wind requirement found. Ask the crew.")
    checks = ctx.history("bench", topic=event.topic, within=timedelta(hours=2), limit=1)
    if not checks:
        return Finding("Hold for the wind test.")
    if checks[0].text == "wind test passed":
        return Finding("Wind requirement met. Schedule a rehearsal.")
    return Finding("Hold for another wind test.")


def main():
    streams = [
        Stream("crew", "chat", rules=(("It toppled", "feedback"),)),
        Stream("sketches", "document"),
        Stream("helper", "ai"),
        Stream("bench", "activity"),
        Stream(
            "review",
            "event",
            processor=review,
            read=("crew", "bench"),
            lookback=timedelta(days=3),
            limit=5,
        ),
    ]
    with Memory(streams=streams) as m:
        discussion = m.add(
            stream="crew",
            source="thread-7",
            topic=PROJECT,
            at="2024-04-01T09:00:00Z",
            end="2024-04-01T09:20:00Z",
            observed_at="2024-04-01T09:21:00Z",
            data={
                "messages": [
                    {"speaker": "A", "text": "Can we keep the path lit in a breeze?"},
                    {"speaker": "B", "text": "Built a tall paper lantern."},
                    {"speaker": "A", "text": "It toppled in a gust."},
                    {"speaker": "B", "text": "Instead use a wide base."},
                    {"speaker": "B", "text": "Bring tea.", "topic": "picnic"},
                    {"speaker": "A", "text": "Who can run the wind test?"},
                ]
            },
        )
        m.add(
            stream="helper",
            source="session-1",
            topic=PROJECT,
            at="2024-04-01T09:25:00Z",
            observed_at="2024-04-01T09:29:00Z",
            data={
                "messages": [
                    {"role": "user", "content": "Compare base shapes.", "stage": "trigger"},
                    {
                        "role": "assistant",
                        "content": "Try a low, wide ring.",
                        "stage": "proposal",
                    },
                ]
            },
        )
        drawing = m.add(
            stream="sketches",
            source="plan",
            topic=PROJECT,
            at="2024-04-01T09:30:00Z",
            observed_at="2024-04-01T09:31:00Z",
            data={"sections": ["Wide ring, version one."]},
        )
        m.update(
            drawing,
            data={"sections": ["Wide ring, doubled rim."]},
            observed_at="2024-04-02T12:00:00Z",
        )
        m.add(
            "Rehearsal check",
            stream="review",
            source="gate",
            topic=PROJECT,
            at="2024-04-03T12:00:00Z",
            observed_at="2024-04-03T12:00:00Z",
        )
        # The report happened before review but arrived two hours later.
        bench = m.add(
            stream="bench",
            source="test-4",
            topic=PROJECT,
            at="2024-04-03T11:30:00Z",
            observed_at="2024-04-03T14:00:00Z",
            data={"name": "wind test passed"},
        )

        before = m.recall(PROJECT, as_of="2024-04-03T13:00:00Z")
        assert "Hold for" in before.overview and bench not in before.sources
        story = m.recall(PROJECT)
        assert len(story.episodes) == 2 and len(m.timeline()) == 3
        print(story.overview)
        print("Earlier review:", before.episodes[-1].summary)
        decision = story.episodes[-1].segments[-1]
        evidence = m.trace(decision)
        assert {s.ref for s in evidence} == {discussion, bench, decision.ref}
        print("Review used:", [s.ref.source for s in evidence[1:]])
        chat = next(s for s in evidence if s.ref == discussion)
        assert [p.stage for p in chat.points] == [
            "trigger",
            "action",
            "feedback",
            "turn",
            "open",
        ]
        for point in chat.points:
            print(point.stage, point.text, "→", point.locator)
        assert m.get(chat.ref).data["messages"][2]["text"] == "It toppled in a gust."
        print("Drawing revisions:", [e.data["sections"] for e in m.versions(drawing)])

        # A correction invalidates the dependent decision without editing the review input.
        m.update(bench, data={"name": "wind test failed"}, observed_at="2024-04-03T15:00:00Z")
        assert m.search(stream="review")[0].text == "Hold for another wind test."
        print("After correction:", m.search(stream="review")[0].text)


if __name__ == "__main__":
    main()
