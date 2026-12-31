---
description: A stream can read earlier records from other streams and produce a result of its own. The application sets the sources and time window and can record which inputs the result cites.
---

# Streams and dependencies {#streams-and-dependencies}

A `Stream` handles one kind of input. When you write an event, TiMem calls the stream’s [processor](../processors.md). It can extract text directly or combine it with earlier records to produce a new segment.

## Limit what a stream can read {#review-context}

Chat messages, test results and notes arrive independently. The release stream needs earlier test results when it receives a request to check the release. The application sets two limits.

- `read=("chat", "tests")` allows chat messages and test results. This excludes notes.
- `lookback=timedelta(minutes=10)` limits the search to ten minutes. For a check at 09:05, earlier records must have ended strictly before 09:05.

## Run all four streams {#run}

[Install TiMem](../start/install.md), save this as `release.py` and run `python release.py` in your terminal. The script uses an in-memory database. All times are UTC.

```python
from datetime import timedelta

from timem import Finding, Memory, Stream

inputs = ("chat", "tests")


def check_release(event, ctx):
    recent = [s for s in ctx.history(inputs) if s.text.startswith(event.text)]
    latest = next((s for s in recent if s.link.ref.stream == "tests"), None)
    ready = latest and latest.text.endswith("passed")
    status = "ready" if ready else "on hold"
    return Finding(f"{event.text} {status}", citations=tuple(s.link for s in recent))


release = Stream("release", processor=check_release, read=inputs, lookback=timedelta(minutes=10))
with Memory(streams=[Stream("tests"), release]) as m:
    def add(when, stream, text):
        return m.add(text, stream=stream, at=f"2026-05-{when}:00Z")

    add("07T09:00", "chat", ["App release started"])
    add("07T09:02", "notes", "Update the documentation")
    add("07T09:04", "tests", "App release tests failed")
    add("07T09:05", "release", "App release")
    add("08T09:04", "tests", "App release tests passed")
    add("08T09:05", "release", "App release")

    history, = m.memories("App release")
    assert len(history.episodes) == 2
    assert len(m.memories()) == 2 and len(m.timeline()) == 3
    for episode in history.episodes:
        result = episode.segments[-1]
        evidence = m.trace(result)[1:]
        print(result.at.date(), result.text, [s.ref.stream for s in evidence])

    day, = m.timeline(start="2026-05-08T00:00:00Z")
    assert [s.ref.stream for s in day.segments] == ["tests", "release"]
    assert day.segments[-1].basis == (day.segments[0].link,)
```

```text
2026-05-07 App release on hold ['tests', 'chat']
2026-05-08 App release ready ['tests']
```

`ctx.history()` returns records newest first. The application defines the release rule. Only an explicit pass in the most recent matching test makes the release ready.

The processor lists the segments it used in `Finding.citations`. [`trace()`](../reference/types.md#trace-and-locate) starts with the result itself, so the example prints the sources starting with the second item.

## Read scope, citations and grouping {#grouping}

| Relationship | Question | In the diagram |
| --- | --- | --- |
| Read scope | Which records could affect the result? | Chat messages and tests in the ten minutes before each check |
| Citations | Which inputs did the check use? | The first used chat and tests. The second used only tests. |
| Grouping | Which records concern the same subject? | Both checks belong to one release history. The documentation update stands alone. |

TiMem tracks the time range the processor queried. Even when a query returns nothing, a late test result can trigger another check. The original request stays the same while the derived segment can change.

The ten-minute window applies only to a single check. [Memory grouping](memory.md#how-grouping-works) can still connect the two days of records.

## Query episodes by time {#timeline}

Without filters, [`timeline()`](../reference/reading.md#timeline) returns three episodes in time order. Each release check belongs to a separate episode, and the documentation update forms a third.

With `start="2026-05-08T00:00:00Z"`, only the second day's episode remains. It contains two segments, the test result and the release check. The check's `basis` points only to that day's test. The time filter applies to this query alone. `memories("App release")` still returns both checks in one history.
