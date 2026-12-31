---
description: TiMem connects records from different sources into histories. An application can read the current state, see how it changed and inspect the evidence for each change.
---

# Features

## Multiple streams on one timeline {#multimodal}

Conversations, documents, audio, images and sensor readings can arrive independently. Each [stream](concepts/streams.md) processes its own inputs. TiMem orders the results by event time, so each source can sync at its own pace.

For tracks from the same recording, TiMem can [align speech, frames and measurements by timecode](sequences.md). An application can find what was on screen during an utterance even when the transcript and frame description share no keywords.

## Cross-stream grouping and state tracking {#history}

On each write, TiMem uses time, identifiers and content clues to connect records at two levels.

- An **episode** (`Episode`) groups segments from different streams that describe one occurrence.
- A **memory** (`Story`) links successive episodes about the same subject. It preserves the sequence of changes and the latest state supported by evidence.

Applications can write records without assigning topics in advance. The default [grouping rules](concepts/memory.md#how-grouping-works) can miss a connection or group unrelated records together.

## Retrieval at different levels of detail {#ranking}

Four operations read the same underlying data.

| Question | Call | Result |
| --- | --- | --- |
| Which passages match the query? | `search()` | Matching segments |
| What happened during a time window? | `timeline()` | Episodes in chronological order |
| How did a subject evolve? | `memories()` | Episodes and current state for each memory |
| What evidence would help answer a question? | `recall()` | Evidence and context selected across relevant memories |

For an individual search or recall, [adjust the ranking](concepts/retrieval.md#rank-results) by time, relevance or application rules. Changing the order of results leaves the stored grouping intact.

## Trace a result to its source {#evidence}

Every segment identifies its source and version. When the input includes coordinates, applications can [locate a specific message, field or time range](reference/types.md#trace-and-locate) within that source.

When a processor cites other segments in its output, `trace()` follows those citations through earlier results. **Grouping connects related content. Citations identify the evidence a result used.**

## Historical views and automatic updates {#replay}

TiMem records both when an event happened and when the system learned about each version. Use `start` and `end` to select an event window. Use [`as_of`](concepts/time.md) to see what was known at a given time.

When a processor reads another stream, TiMem remembers the time range it checked, even if it found nothing. Late records, corrections and withdrawals cause TiMem to [rerun affected processors](processors.md) and update the relevant histories.

## Short context with access to original records {#context}

An overview keeps references to the start of a history, key changes and recent records. Applications can retrieve details from local storage as needed without sending the entire history to a model. See [how TiMem keeps evidence in long histories](architecture.md#how-a-long-history-keeps-its-evidence).

## Local storage and extensions {#readers}

The core library uses Python and SQLite. Writing, grouping, retrieval and tracing run offline without a model or API key. Applications can [define stream processors](processors.md) and [add models](models.md) for transcription, image descriptions or grouping.

[Quickstart](start/quickstart.md) · [Design principles](concepts/design.md) · [Python API](reference/index.md)
