---
description: TiMem is a multimodal, temporal memory framework for personal context. It connects observations across sources and time into a history you can trace.
---

# TiMem overview

## Continuity through change {#why-timem}

**Tracking change starts with recognizing the same subject over time.**

Every observation is partial. A frame captures an instant, a recording unfolds over time, and a sentence can sum up years of experience. One experience can leave many records, and one record can span many experiences.

Records made at the same time can be unrelated. Two records that contradict each other can mark a turning point in the same history.

## Memory model {#memory-model}

TiMem organizes [streams](concepts/streams.md) by source and memories by experience. An `Episode` groups segments from one or more streams that describe a single occurrence. A `Story` links episodes about the same subject over time.

**The world changes. Our understanding of the past changes too.** TiMem tracks [event time and observation time](concepts/time.md) separately. An application can revisit the past with today's evidence or reconstruct what was known at the time.

---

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
