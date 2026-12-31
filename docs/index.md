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

### Personal context {#personal-context}

**A person's life unfolds on many time scales at once.** An action takes seconds, a project can last months, and a relationship can span years. Understanding someone's circumstances today often means connecting experiences across these time scales.

TiMem connects conversations, documents, audio and images that describe the same experience. An application can [retrieve different context for each task](start/choose.md#personal-context) from the same history, within the scope the user authorized.

| Application | Context for the task |
| --- | --- |
| Personal assistants | Prior commitments, subsequent changes and the most recently confirmed plans. |
| AI agents | Previous attempts at the same task across sessions, their outcomes and the latest progress. |
| Personal timelines | Activities that overlapped during a period, where each began and how it continued. |
| Work reviews | The path from an initial idea to its first test, with source material from each stage. |
| Multimodal retrieval | The timecode of a spoken phrase, the frames at that moment and synchronized sensor readings. |

## Limitations {#limitations}

TiMem processes the data you supply. Your application handles capture, sync, authorization and access control. The core library runs locally with Python and SQLite. Writes are serialized. Review the [storage limits](start/choose.md#storage-and-concurrency) if multiple servers need to write concurrently.

Automatic grouping can miss connections or combine unrelated records. Overlapping timestamps alone cannot establish causation. Supply transcripts and image descriptions or [configure recognizers](media.md) to produce them.

## Quickstart {#quickstart}

[Write your first memory in Python](start/quickstart.md) · [Features](features.md) · [Python API](reference/index.md)
