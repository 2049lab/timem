---
description: Follow an input from a versioned source to a searchable segment, an episode and a memory, then check the original evidence.
---

# From sources to memories

A **stream** organizes inputs. A **history** organizes events by subject. One stream can cover many subjects and a single subject can span many streams.

| Object | Interface | Meaning |
| --- | --- | --- |
| `Stream` | `Memory(streams=...)` | A named input with a format, processor and read policy. |
| `Event` | `get(ref)` | One version of a source in a stream, including its time and original data. |
| `Segment` | `search()` | A searchable unit with one direct source. |
| `Episode` | `timeline()` | Related segments of a single occurrence, possibly across streams. |
| `Story` | `memories()` | An evolving history with the latest supported state. |

In the diagram A through F label six events in time order. Brackets give the segment number. A, C and D come from three streams and form one episode. E and F describe the next day’s rerun. B belongs to a different subject. [Run the example](streams.md) to compare streams, episodes and stored histories.

## How a source produces multiple segments {#choose-what-can-be-corrected}

A recording can contain multiple utterances. Here the built-in `audio` stream reads an existing transcript, and `notes` handles plain text. A **source** identifies one input within a user's stream. Give it a stable ID if you need to retry or correct it.

`add()` returns a `Ref(user, stream, source, version)` for a specific revision. An identical retry with the same source returns the current reference. To correct the report, pass the current reference to `update()`. For another run, use a new source even if the result repeats.

## Inspect the evidence

Run this with [timem-core 0.9.0](../start/quickstart.md). The transcript comes from the caller, so the example needs no audio file or model.

```python
from timem import Memory

with Memory() as m:
    audio = m.add(
        stream="audio", source="run-17",
        at="2025-01-07T09:00:00Z", end="2025-01-07T09:00:20Z",
        data={"chunks": [
            {"start": 0, "end": 10, "text": "RX17 build check started."},
            {"start": 10, "end": 20, "text": "RX17 build check passed."},
        ]},
    )
    note = m.add("RX17 build check failed.", source="run-18",
                 at="2025-01-08T09:00:00Z")

    history, = m.memories("RX17")
    first, second = history.episodes
    assert [s.part for s in first.segments] == [0, 1]
    assert history.sources == (audio, note)
    assert history.current == second

    result = first.segments[1]
    assert result.ref == audio
    assert m.get(result.ref).data["chunks"][1]["text"] == result.text
```

The processor turns each timed entry into a searchable **segment**. Both segments point to the same revision. Their zero-based `part` numbers distinguish them. The second segment's `locator` is `$.chunks[1] @ 10s–20s`. A `Link` combines the revision and part number. The locator describes where to look inside the source. Here the part number matches the chunk index because this processor produced one segment per entry.

## How grouping works

An **episode** groups related observations of one occurrence. By default, related observations within two hours usually stay together. A later run can open a new episode in the same **memory**. Here, the shared identifier and wording connect the runs across streams. These rules can miss a connection or group unrelated inputs.

`Memory` is the database handle. Each `Story` from `memories()` represents one history. Its `current` points to the latest supported episode in the result, or `None` if there is none. Pending, uncertain and reference episodes cannot replace it.

## What to keep for a citation

A segment has one direct `ref`. Its `basis` can also cite earlier segments read by the processor. Sharing an episode or matching the same words creates no citation.

[Late arrivals and corrections](time.md) can split or merge episodes and change their IDs. Keep the source `Ref` for the exact revision. To [verify a particular excerpt](retrieval.md), also keep its `Link`, locators and the read cutoff. Reprocessing can change the segment numbering even when the source revision stays the same.
