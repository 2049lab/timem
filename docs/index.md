---
description: TiMem is a multimodal, temporal memory framework for personal context. It connects partial observations into episodes and links episodes about the same subject into a history you can trace.
---

# TiMem overview

## Why TiMem? {#why-timem}

**The boundaries of a record rarely match the boundaries of what happened.**

A single experience has many aspects. Language can convey intent, an image preserves spatial relationships, and sound and movement unfold over time. Each observation captures only part of the experience. Their formats, time scales and levels of detail can differ even when they describe the same occurrence.

One conversation can cover several subjects. A single activity can stop, resume and evolve over months. Similarity and timing offer clues, but neither alone can tell us which records belong together.

TiMem starts with two questions. **Which observations describe the same episode? What connects separate episodes as the subject changes over time?**

## Memory model {#memory-model}

Each stream preserves its own records and timestamps. Related segments across streams form an **episode** (`Episode`). Successive episodes about the same subject form a **memory** (`Story`).

---

## Design philosophy {#design-principles}

**The world changes. Our understanding of the past changes too.** A new record can describe a change that just happened or supply evidence that was missing earlier. These have different consequences for a history.

- **Keep observations and allow interpretations to change.** TiMem stores source records separately from inferred relationships. New evidence can change a grouping while references still lead back to the original.
- **Distinguish event time from observation time.** Revisit the past with the evidence available today or ask what was known at the time.
- **Let one history answer many questions.** Writes organize episodes and histories. Queries select evidence for a specific question. Details omitted from a short answer remain searchable.

[Design philosophy](concepts/design.md) explains these tradeoffs. [Memory model](concepts/memory.md) and [Streams and dependencies](concepts/streams.md) show how they translate to Python.

## Use cases {#use-cases}

| Application | What TiMem provides |
| --- | --- |
| Personal assistants | Retrieve progress across sessions and distinguish the current state from earlier records. |
| Personal timelines and work reviews | Connect related records across apps and preserve the time and source of each change. |
| Multimodal retrieval | Use timecodes to match speech, frames and sensor readings from the same moment. |

## Limitations {#limitations}

TiMem processes the data you supply. Your application handles capture, sync, authorization and access control. The core library runs locally with Python and SQLite. Writes are serialized. Review the [storage limits](start/choose.md#storage-and-concurrency) if multiple servers need to write concurrently.

Automatic grouping can miss connections or combine unrelated records. Overlapping timestamps alone cannot establish causation. Supply transcripts and image descriptions or [configure recognizers](media.md) to produce them.

## Quickstart {#quickstart}

[Write your first memory in Python](start/quickstart.md) · [Features](features.md) · [Python API](reference/index.md)
