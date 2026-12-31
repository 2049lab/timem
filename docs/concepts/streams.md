---
description: Use a TiMem stream processor to review two builds, constrain its inputs and trace each result to the evidence it used.
---

# Streams and dependencies {#streams-and-dependencies}

Two RX17 builds belong to one [memory](memory.md). The first review cites a build failure and a chat message. The next day’s review cites only the new CI result. **Grouping** connects the two runs. **Citations** show what each review used.

## Run both builds {#run}

Install [timem-core 0.9.0](../start/install.md), save this as `rx17.py` and run `python rx17.py` in a writable directory. All times are UTC. The script uses an in-memory journal and writes a private HTML snapshot to `rx17.html`.

```python
from datetime import timedelta
from pathlib import Path

from timem import Finding, Memory, Stream

inputs = ("chat", "ci")


def review(event, ctx):
    recent = [h for h in ctx.history(inputs) if h.text.startswith(event.text + " ")]
    ci = next((h for h in recent if h.link.ref.stream == "ci"), None)
    success = ci and ci.text == f"{event.text} build now passes"
    verdict = "Ready" if success else "Hold"
    return Finding(f"{event.text} {verdict}", citations=tuple(h.link for h in recent))


gate = Stream("review", processor=review, read=inputs, lookback=timedelta(minutes=10))
with Memory(streams=[Stream("ci"), gate]) as m:
    def add(when, stream, text):
        at = f"2026-05-{when}:00Z"
        return m.add(text, stream=stream, source=at, at=at, observed_at=at)

    chat = add("07T09:00", "chat", ["RX17 build started"])
    add("07T09:02", "notes", "Publish the SDK docs")
    failed = add("07T09:04", "ci", "RX17 build failed")
    hold = add("07T09:05", "review", "RX17")
    passed = add("08T09:04", "ci", "RX17 build now passes")
    ready = add("08T09:05", "review", "RX17")

    history, = m.memories("RX17")
    assert [e.phase for e in history.episodes] == ["started", "changed"]
    assert history.sources == (chat, failed, hold, passed, ready)
    assert m.get(hold).text == "RX17"
    assert len(m.memories()) == 2 and len(m.timeline()) == 3
    assert m.recall("RX17", start="2026-05-08T00:00:00Z").sources == (passed, ready)

    for episode, expected in zip(history.episodes, [(hold, failed, chat), (ready, passed)]):
        result = episode.segments[-1]
        trace = m.trace(result)
        assert tuple(s.ref for s in trace) == expected
        cited = ", ".join(s.ref.stream for s in trace[1:])
        print(result.at.date(), episode.phase, result.text, "<-", cited)

    Path("rx17.html").write_text(m.visualize(), encoding="utf-8")
```

```text
2026-05-07 started RX17 Hold <- ci, chat
2026-05-08 changed RX17 Ready <- ci
```

## What the review can read {#review-context}

Each `add` writes an **event** to a named stream. The built-in `chat` and `notes` streams handle messages and plain text. `Stream("ci")` gives build logs a separate text stream. An event on `review` supplies just the build ID. Its [processor](../processors.md) derives a verdict when TiMem processes that event.

The processor receives a **context** for this invocation. `read` allows it to consult `chat` and `ci` across streams. `lookback` sets a ten-minute window. At 09:05, `ctx.history(inputs)` returns eligible records from 08:55 onward, newest first. A record must have ended strictly before 09:05. The 09:02 reminder falls inside the window, but `notes` is outside the read policy.

The example keeps records for the requested build, checks the newest matching CI line and returns a `Finding`. Only an explicit pass yields `Ready`. The processor cites the matching records by their links. [`trace`](../reference/types.md#trace-and-locate) starts with the review itself, so the printed list skips the first entry.

A **dependency** comes from the processor’s query. TiMem tracks the window even when a lookup returns nothing. A late or corrected CI record in that window can trigger another review. The original event still contains `RX17`, while the derived segment can change. `citations` selects which of the segments read by the processor appear as evidence.

## How the two runs stay connected {#grouping}

TiMem groups the two runs by the shared RX17 identifier and their timing, without a `topic` label. The day-long gap opens another [episode](memory.md#how-grouping-works). The word `now` in the second CI line is a change cue. The review rule decides whether the build passed. The `changed` phase alone cannot establish that.

The journal contains two memories and three episodes. The documentation reminder forms its own memory. `memories("RX17")` shows both builds. To retrieve the second day’s records alone, pass [`start`](time.md#filter-the-visible-intervals) to `recall`. The review’s ten-minute window applies only to its processor.

## Inspect the timeline {#timeline}

Open `rx17.html` locally. [`m.visualize()`](../reference/reading.md#visualize) returns the HTML string, and `Path.write_text` saves it. Each of the four streams has its own lane. Select **RX17 Ready**. The evidence list contains one CI report. The previous day’s records appear separately under the shared history.

The snapshot contains readable text. Later corrections or deletions in the journal do not change an exported file.
