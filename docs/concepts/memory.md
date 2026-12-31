---
description: See how one app release spans several streams and episodes, then trace a failed test to the exact line of a transcript.
---

# From sources to memories

A **stream** groups records by where they come from. A **memory** connects records about the same subject across streams and over time.

In the diagram, chat, tests, releases and notes each have a stream. The six records form three episodes and two memories.

- **First day (A, C, D).** A chat message announces the start of the release. A test fails, so the release is put on hold.
- **Next day (E, F).** The test passes and the app is ready to release. This is a second episode in the same release history.
- **Separate task (B).** The note about updating documentation belongs to its own memory, even though it arrived on the first day.

[Run the full example](streams.md) to see which records each release check used.

| Object | Interface | Meaning |
| --- | --- | --- |
| `Stream` | `Memory(streams=...)` | A named input with a format, processor and read policy. |
| `Event` | `get(ref)` | One version of a source, with its time and original data. |
| `Segment` | `search()` | A searchable piece of one source. |
| `Episode` | `timeline()` | Related segments from one occurrence. |
| `Story` | `memories()` | One history with its latest supported state. |

## How a source produces multiple segments {#choose-what-can-be-corrected}

The brackets in the diagram show segment numbers. Each record there has just one segment, numbered `0`. A recording can contain several utterances. Each can be searchable even when the whole recording is corrected as one **source**.

Give each source a stable ID within its user's stream. `add()` returns a `Ref(user, stream, source, version)`. Retrying the same input returns the current reference. Pass that reference to `update()` to correct it. A new test run gets its own source.

## Inspect the evidence

Here the first test comes from a 20-second transcript and the retest from a text log. The [installed package](../start/quickstart.md) needs no audio file or model for this example.

```python
from timem import Memory, Stream

with Memory(streams=[Stream("tests", "text")]) as m:
    recording = m.add(
        stream="audio", source="release-check.wav",
        at="2026-05-07T09:00:00Z", end="2026-05-07T09:00:20Z",
        data={"chunks": [
            {"start": 0, "end": 10, "text": "Running the payment test."},
            {"start": 10, "end": 20, "text": "The payment test failed."},
        ]},
    )
    retest = m.add("The payment test now passes.", stream="tests",
                   source="retest.log", at="2026-05-08T09:00:00Z")

    history, = m.memories("payment test")
    first, second = history.episodes
    assert history.sources == (recording, retest)
    assert history.current == second
    assert [s.part for s in first.segments] == [0, 1]

    failure, = m.search("failed")
    assert failure.ref == recording and failure.part == 1
    assert failure.locator == "$.chunks[1] @ 10s–20s"
    assert m.get(failure.ref).data["chunks"][1]["text"] == failure.text
```

The failure is in the second utterance. Its `part` is `1` because numbering starts at zero. A `Link` pairs that number with the source revision. The `locator` points to the second transcript entry, 10–20 seconds into the recording.

## How grouping works

The shared phrase “payment test” connects the two sources. The overnight gap starts a second episode. By default, related observations within two hours usually stay together. Text matches can miss connections or join unrelated records.

`Memory` is the database handle. Each `Story` from `memories()` represents one history. Its `current` is the latest supported episode, or `None` if none qualifies. Pending, uncertain and reference episodes cannot replace it.

## What to keep for a citation

A segment's `ref` identifies its direct source. Its `basis` can cite earlier segments read by the processor. Grouping alone creates no citation.

[Late arrivals and corrections](time.md) can change episode IDs. Reprocessing can change segment numbers even if the direct source revision stays the same. To [verify an excerpt](retrieval.md), keep the `Link` (including its `Ref`), locators and snapshot time.
