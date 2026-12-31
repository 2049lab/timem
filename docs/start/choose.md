---
description: Decide whether TiMem fits your application. Check what historical reads require and how local SQLite storage, access control and withdrawal work.
---

# When to use TiMem

Use TiMem when your Python application needs to show **what was known at a specific time** and **which source supported it**. A corrected report can change today’s view of an incident while an earlier query still shows the version available to the on-call engineer.

## What do you need to retrieve?

| Requirement | Starting point |
| --- | --- |
| Check which reports were available when a decision was made | Set `observed_at` on each revision and [query with `as_of`](quickstart.md). |
| Verify a result against its source | Keep the hit’s `ref` and the query cutoff. [Open that revision](../reference/reading.md#get-versions-and-content) with `get`. |
| Rank an approved decision above a later suggestion | [Label messages with `Stream` and rank them with `RetrievalPipeline`](install.md#verify-the-installation). |
| Follow related events across logs, messages and transcripts | Use [`memories`](../concepts/memory.md) to inspect episodes and the latest supported state. |
| Collect cited excerpts for a question | Use [`recall`](../reader.md) and resolve its passage references before presenting an answer. |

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
