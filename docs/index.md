---
description: TiMem is a framework for organizing multimodal personal context into memories over time. It runs locally with Python and SQLite.
---

# TiMem overview

## Why TiMem? {#why-timem}

One person’s work can span many apps and devices. Chats store messages, documents change in versions, and audio and screen recordings capture continuous activity. These sources use different formats and time scales. They rarely share an identifier.

**Unrelated activities can happen at the same time. A single activity can span months.** A timeline alone makes it hard to tell which records belong together. Searching for similar passages can bring back an old state as if it were still current.

TiMem lets an application retrieve the latest state of a subject, follow the changes that led to it and check the evidence for each change.

## Memory model {#memory-model}

**Write by source, organize by episode and read by question.** Each stream accepts records independently. TiMem groups segments across streams into episodes and links successive episodes about the same subject into a history.

---

## Design choices {#design-principles}

- **Keep original evidence.** An overview selects key changes. For details, follow a reference to a message, a document version or a time range in a recording.
- **Separate event time from observation time.** A late record can fill a gap in an earlier episode. Applications can still query what was known before it arrived.
- **Separate memory from retrieval.** Writes update histories. Queries select evidence for a particular question. Changing the ranking leaves those histories intact.

[Design principles](concepts/design.md) covers the tradeoffs. [Memory model](concepts/memory.md) and [Streams and dependencies](concepts/streams.md) show how they translate to code.

## Use cases {#use-cases}

| Application | What TiMem provides |
| --- | --- |
| Personal assistants | Retrieve progress across sessions and distinguish the current state from earlier records. |
| Personal timelines and work reviews | Connect related records across apps and preserve the time and source of each change. |
| Multimodal retrieval | Use timecodes to match speech, frames and sensor readings from the same moment. |

## Limitations {#limitations}

TiMem processes the data you supply. Your application handles capture, sync, authorization and access control. The core library uses local SQLite with serialized writes. Review the [storage limits](start/choose.md#storage-and-concurrency) if multiple servers need to write concurrently.

Automatic grouping can miss connections or combine unrelated records. Overlapping timestamps alone cannot establish causation. Supply transcripts and image descriptions or [configure recognizers](media.md) to produce them.

## Quickstart {#quickstart}

[Write your first memory in Python](start/quickstart.md) · [Features](features.md) · [Python API](reference/index.md)
