"""Pair two manual sleep log entries across midnight, including out-of-order delivery."""

from datetime import timedelta

from timem import Context, Event, Finding, Memory, Stream


def sleep_log(event: Event, ctx: Context) -> Finding:
    if event.text == "bedtime":
        return Finding(event.text)
    previous = ctx.history(limit=1)
    if event.text != "awake" or not previous or previous[0].text != "bedtime":
        return Finding("unmatched log entry", status="pending")
    span = event.at - previous[0].at
    return Finding(f"logged time in bed: {span // timedelta(minutes=1)} min")


def main():
    night = timedelta(hours=16)
    spec = Stream("sleep", processor=sleep_log, lookback=night, limit=1)
    with Memory(streams=[spec]) as m:
        m.add(
            "awake",
            stream="sleep",
            topic="rest",
            source="morning",
            at="2024-05-02T07:20:00+08:00",
        )
        assert m.search()[0].status == "pending"
        bed = m.add(
            "bedtime",
            stream="sleep",
            topic="rest",
            source="evening",
            at="2024-05-01T23:40:00+08:00",
        )
        (episode,) = m.timeline(gap=night)
        assert episode.end - episode.at == timedelta(minutes=460)
        assert m.trace(episode.segments[-1])[1].ref == bed
        print(episode.summary)
        m.update(bed, at="2024-05-01T23:55:00+08:00")
        assert "445 min" in m.recall("rest", gap=night).overview


if __name__ == "__main__":
    main()
