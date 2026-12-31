---
description: TiMem is a local Python memory library. It connects events across streams over time and lets you trace a decision back to its sources.
---

# TiMem overview

## Parallel streams

**Follow a row to read a stream. Follow a curve to see a citation.** Chat, build logs and notes each arrive in their own `Stream`. When a request arrives in the `review` stream, an application-defined processor reads earlier segments from other streams and records a decision with citations.

A through F mark six events. The caption next to each letter describes the resulting segment. A review looks back ten minutes in `chat` and `ci`. On May 7 it cites the start message and the failed build. On May 8 it cites only the passing build. The nearby note falls outside its read policy. Select a date to inspect the evidence. [Run the four streams](concepts/streams.md)

## Memory model

Switch the diagram to **Memory model** to see the same records organized by subject. A processor can produce several segments from one `Event`. In this run each event produces exactly one `Segment`.

TiMem separates **one occurrence** from **one ongoing subject**. The start message, build result and review form an `Episode`. The next day’s rerun forms a second episode. Both belong to one RX17 history, returned as a `Story`. The documentation reminder stays separate.

Grouping alone creates no citation. Use `memories()` to follow the history and `trace()` to check which segments a result cites. [Memory model](concepts/memory.md) · [Design principles](concepts/design.md)

## Read a memory

TiMem runs locally on SQLite with no model or API key. `Memory` opens a journal. `memories()` returns histories as `Story` objects. Each history exposes its episodes and its latest supported state.

```sh
python -m pip install timem-core==0.9.0
```

```python
from timem import Memory

with Memory() as m:
    m.add("RX17 build failed.", at="2026-05-07T09:00:00Z")
    m.add("RX17 build now passes.", at="2026-05-08T09:00:00Z")

    history, = m.memories("RX17")
    assert len(history.episodes) == 2
    first = history.episodes[0].segments[0]
    assert m.get(first.ref).text == "RX17 build failed."
    print(history.current.summary)
```

```text
RX17 build now passes.
```

The [Quickstart](start/quickstart.md) connects a recording to a log that shares no distinctive words with it. The link comes from a screenshot caption.

## Core capabilities

| Problem | How TiMem handles it |
| --- | --- |
| Evidence spans several sources | [Align transcripts, frames and sensor readings](sequences.md) by time and keep their original coordinates. |
| A long history no longer fits in context | [Keep selected references in the overview](retention.md) and retrieve older details on demand. |
| The query only mentions a new identifier | [Follow clues across records](features.md) to find the older evidence. |
| Different questions require different priorities | [Rank decisions before suggestions](retrieval-pipeline.md) without changing the stored history. |
| New evidence changes a previous conclusion | [Replay affected observations](concepts/time.md) and inspect the evidence available at an earlier cutoff. |

Grouping can miss or misconnect records. [Evaluation](evaluation/index.md) measures those errors separately from retrieval quality. For integration details, see the [Python API](reference/index.md).
