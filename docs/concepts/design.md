---
description: To say that something has changed, we first have to recognize it as the same thing over time. TiMem starts from that problem.
---

# Design philosophy {#design-principles}

A memory model shapes how we describe a changing world. TiMem asks three questions. What aspects of an experience can we observe? How does a subject persist through change? How should new evidence affect our understanding of the past?

## Every observation is partial {#partial-observations}

An audio clip has a duration, an image has a field of view, and one sentence can cover years. Each record has its own scale. Its beginning and end may bear little relation to the boundaries of the activity it describes.

TiMem preserves the input format, timestamps and provenance of each [stream](streams.md). Processors extract segments that can be searched independently. Each segment identifies an original version and, where available, a field, frame or time range within it.

Provenance still matters after observations are linked. Overlapping timestamps can align sound and images, but they cannot establish a causal relationship on their own.

## An episode and a history have different boundaries {#separate-an-episode-from-a-continuing-history}

**Which observations describe the same episode?** Several records can describe one occurrence. One record can also span several occurrences. TiMem uses timing, content, citations and other clues to group segments that describe a single episode (`Episode`).

**Which episodes belong to the same history?** Two occurrences with similar content can have distinct times and outcomes. Conversely, opposing states can be evidence of progress on the same subject. A memory (`Story`) links episodes so an application can retrieve both the sequence of changes and the latest state supported by evidence.

Either relationship can be wrong. A [memory](memory.md) represents an interpretation of the available evidence. Episodes can split or merge as that evidence changes.

## Changes in the world and changes in our knowledge {#let-new-evidence-overturn-a-conclusion}

Something that happened later and something we learned later call for different operations.

- **A state changed.** Add a new record to preserve the states at both points in time.
- **An earlier record was wrong.** Correct the same source, keeping the old version and the time the correction became known.
- **A record was missing.** Add it at its original event time and record when it arrived.

TiMem separates [event time from observation time](time.md). With the relevant versions and timestamps intact, you can revisit yesterday using today's evidence or set yesterday as the cutoff to see what was known then.

This also explains why TiMem tracks the time window a processor checked. Even when a query finds nothing, a late record in that window can [change the result](../architecture.md).

## One history can support many readings {#build-histories-on-write-and-select-evidence-on-read}

The same history can establish the current state, show how it evolved or help verify a claim. TiMem organizes episodes on write and [selects evidence on read](retrieval.md). A question can draw on multiple memories, and ranking can change with the question.

Appearing in the same search, belonging to the same memory and being linked by a citation are distinct relationships. Following citations shows which evidence a processor explicitly used in a result.

## Keep the overview short and the evidence accessible {#keep-the-overview-short-and-the-evidence-accessible}

Keeping only recent records can obscure the last important change. The [overview](../retention.md) retains references to the beginning, recent records and the latest confirmed state and change. It selects fewer references to older, repetitive details.

This limits the context sent to a model. The tradeoff is storage for the original records and their versions. Applications can search again when they need the details.
