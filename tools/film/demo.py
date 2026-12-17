"""All decisions, versions and links shown in the film come from this live run."""

from datetime import timedelta

from timem import Finding, Memory, Stream


def review(event, ctx):
    brief = ctx.history("crew", topic=event.topic, limit=1)
    if not brief or "wind test" not in brief[0].text:
        return Finding("Ask the crew")
    reports = ctx.history("bench", within=timedelta(hours=2), topic=event.topic, limit=1)
    if not reports:
        return Finding("Wait")
    return Finding("Rehearse" if reports[0].text == "Passed" else "Retest")


def stamp(hour):
    return f"2024-04-03T{hour}:00Z"


def run():
    streams = [
        Stream("crew", "chat"),
        Stream("bench", "activity"),
        Stream("review", processor=review, read=("crew", "bench"), limit=2),
    ]
    with Memory(streams=streams) as m:
        chat = m.add(
            stream="crew",
            source="thread",
            topic="walk",
            at=stamp("09:00"),
            observed_at=stamp("09:00"),
            data={"messages": ["We need a wind test."]},
        )
        m.add(
            "Ready?",
            stream="review",
            source="gate",
            topic="walk",
            at=stamp("12:00"),
            observed_at=stamp("12:00"),
        )
        report = m.add(
            "Passed",
            stream="bench",
            source="test",
            topic="walk",
            at=stamp("11:30"),
            observed_at=stamp("14:00"),
        )
        corrected = m.update(report, text="Failed", observed_at=stamp("15:00"))
        frames = []
        for clock in ["13:00", "14:00", "15:00"]:
            cutoff = stamp(clock)
            result = m.search(stream="review", as_of=cutoff)[0]
            chain = m.trace(result, as_of=cutoff)
            frames.append(chain)
        assert [chain[0].text for chain in frames] == ["Wait", "Rehearse", "Retest"]
        assert [s.ref for s in frames[0][1:]] == [chat]
        assert [s.ref for s in frames[1][1:]] == [chat, report]
        assert [s.ref for s in frames[2][1:]] == [chat, corrected]
        return frames


if __name__ == "__main__":
    for trace in run():
        print(trace[0].text, [s.link for s in trace[1:]])
