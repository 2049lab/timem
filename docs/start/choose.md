---
description: TiMem can draw context from a person's history to resume a task across sessions, revisit an experience or trace how something changed.
---

# Use cases {#when-to-use-timem}

## Personal context {#personal-context}

**A record can predate the task that makes it relevant.** A personal assistant might use a discussion to pick up unfinished work. Months later, a participant might revisit the same discussion to understand the reasons behind a choice.

On write, separate records by user and organize [streams](../concepts/streams.md) by source. Keep the original content, timestamps and provenance so details remain available. On read, let the current task determine which episodes, time range and evidence to retrieve.

## Choose an API by task {#what-do-you-need-to-retrieve}

| Task | Starting point |
| --- | --- |
| Resume work across sessions | Use [`memories`](../reference/reading.md#memories) to inspect related episodes and the latest state supported by evidence. |
| Build a personal timeline | Use [`timeline`](../reference/reading.md#timeline) to retrieve episodes within a time range, keeping their source references. |
| Prepare context for an assistant | Use [`recall`](../reference/reading.md#recall) to retrieve passages and source references. Set `budget` to limit the overview length in characters. |
| See what was known at an earlier time | Record `observed_at` for each version and [query with `as_of`](../concepts/time.md). |
| Verify a result against its source | Keep the hit’s `ref` and the query cutoff. [Open that revision](../reference/reading.md#get-versions-and-content) with `get`. |
| Change result order for one query | [Apply a ranking policy to a search or recall](../concepts/retrieval.md#rank-results). |

If your application already manages authorized revisions and only needs to search the current passages, consider [`PassageIndex`](../integrations.md#search-already-prepared-passages). It works without a second journal. Use `Memory` for historical views.

## What the application must provide

### Historical accuracy

Preserve stable source IDs, event times and the time each revision became known. Importing only the latest value cannot recover an earlier answer. Backdating an observation can change past results. Keep the original output separately if you must reproduce a response verbatim after processor changes.

### Storage and concurrency

`Memory()` discards its journal on close. `Memory("journal.db")` keeps originals and revisions in a local, unencrypted SQLite file. SQLite serializes writers. Use one handle per thread and plan for growth as revisions accumulate. See [storage and replay](../architecture.md).

### Access and withdrawal

Authenticate callers and check permissions in the host. A user ID selects a partition. A source reference grants no access. Keep independently revocable data in separate databases.

`delete` hides a source from current search but preserves earlier revisions and bytes. When access is revoked, block reads from the affected database first. [Rebuild from the remaining authorized sources](../releasing.md#replay-an-older-journal) and apply your retention policy to the old file, backups, caches and exports. TiMem has no physical purge API.

## Check the fit

Run the [Quickstart](quickstart.md) with synthetic data, then test a correction and a withdrawal against your [application’s import path](../integrations.md). Verify both the search result and the exact revision an authorized reader can open.
