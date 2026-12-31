---
description: Choose a TiMem guide for ingestion, custom processors, media recognition, retrieval or debugging.
---

# Guides

For a first run, [write and read a memory](../start/quickstart.md). To connect an existing system, [sync an ordered feed to SQLite](./production.md) and verify the journal after a restart.

## Write and process records

| Task | Guide |
| --- | --- |
| Connect a transcript, a screenshot and a log | [Group related records across streams](./cross-stream.md) |
| Map messages, documents or media to journal entries | [Import typed items or segments](../integrations.md#ingest-typed-items-or-segments) |
| Retry a page, correct a record or withdraw it | [Sync a feed](./production.md) · [Change contract](../integrations.md#journal-change-contract) |
| Parse a custom format or cite earlier evidence | [Stream processors](../processors.md) · [Context and citations](../processors.md#read-only-useful-context) |
| Reuse transcripts or request missing outputs | [Media and recognizers](../media.md) · [Timed evidence](../sequences.md) |
| Run optional models locally | [Image captions and grouping](../models.md) · [Speech recognition](../speech.md#use-local-asr-in-an-application) |

## Retrieve evidence

- [Choose a read method](../concepts/retrieval.md) and [follow a passage to its original](../reader.md). For a historical read, keep the [same cutoff](../concepts/time.md) when resolving citations.
- [Browse curated documents](../knowledge.md) by library or follow backlinks.
- [Rank prepared passages](../retrieval-pipeline.md#prepared-passages) if the application already tracks versions and permissions. For journal recall, you can [add a local similarity scorer](../bge.md).
- [Customize result ranking](../concepts/retrieval.md#rank-results) in `search()` and `recall()`, then [reuse the settings](../retrieval-pipeline.md#reuse-the-same-settings) with `Memory.from_config()`.

## Explore experimental readers

[Discover candidate evidence](../discovery.md), [identify possible goals](../directions.md) or compare [successive attempts](../pursuits.md) and [changes across periods](../reflection.md). Check inferred goals against the cited material before using them.

## Diagnose a failure

Start with [troubleshooting](./troubleshooting.md) for missing records, conflicts and pending media. For exact arguments and return types, see the [Python API](../reference/index.md).
