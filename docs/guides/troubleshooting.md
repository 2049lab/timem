---
description: Diagnose missing TiMem records, revision conflicts, pending media and SQLite errors in timem-core 0.9.0.
---

# Troubleshooting

For a failed read, keep the database path, authenticated user, exact `Ref` and `as_of` cutoff fixed while checking the result. For a failed import, keep the original page and leave its cursor unchanged.

## Installation and storage

| Symptom | What to check |
| --- | --- |
| Python cannot import `Memory` | Check `python -m pip show timem-core timem`. An unrelated profiler shares the import name. [Install `timem-core` in a clean environment](../start/install.md) and check that no local `timem.py` shadows it. |
| Records disappear after restart | `Memory()` uses an in-memory database. [Reopen the same file](./production.md) using the same user. A relative path can point to another file after a working directory change. |
| `Incompatible memory format` | Stop writers, back up the database and [replay authorized sources into a new file](../releasing.md#replay-an-older-journal). `rebuild=True` only works within a compatible format. |

## Write errors {#write-errors}

Catch `timem.Conflict` before `ValueError` because it subclasses `ValueError`. Inspect the message before deciding whether to replay the page.

| Symptom | Recovery |
| --- | --- |
| `an imported revision cannot change its content` | Resend the original payload and bytes. Send real changes as a higher revision with the complete replacement. |
| `unseen revision precedes a newer imported revision` | Check the upstream sequence. Only previously imported revisions can be retried out of order. To recover missing history, replay the ordered feed in a fresh file. |
| `source has local edits outside this feed` | Reconcile the local edits with the upstream record. Give the key one writer. Retrying the same page will still conflict. |
| `stream policies differ` | Restore the original stream definitions and model for writes. If the change is intentional, [rebuild that user's projections](../processors.md#change-a-policy). This can change historical results. |
| `revision predates the previous observation` | Check the offset and `observed_at` for that source. A late event can have an earlier `at`. Its correction must preserve observation order. |

## Missing or unexpected evidence

- **A preferred stage has no effect.** Check the `stage` values in the hit's `points`. Verify that the [stream rules](../processors.md) marked the decision when writing it. A per-call `pipeline=` replaces all defaults for that read. Check the [candidate limit](../concepts/retrieval.md#rank-results) too.
- **`Choose either pipeline.ranker or reranker`.** Use a batch `ranker` to order candidate IDs or a per-segment `reranker` to return a finite score. Choose one per read.
- **`PermissionError` on a read.** Check the authenticated identity and the journal binding. On a shared handle, an omitted `user_id` selects the default journal. A reference grants no access.
- **Empty search or `KeyError` from `get()`.** Check [both clocks](../concepts/time.md). The revision must be observed and the event must have ended by the cutoff. If the exact version resolves, check later edits and tombstones with `versions()` and review the search filters.
- **A passage omits the answer.** Check `passage.truncated`. Read `get(passage.link.ref, as_of=cutoff)` with the original cutoff or increase the character budget for [`recall()`](../reader.md).
- **Media stays `pending`.** Inspect `get(ref).data.get("pending")`. TiMem never fetches a URI. Check the requested output, recognizer and authorized inputs. For an imported record, supply missing bytes or annotations in a newer full revision. [Media diagnostics](../media.md#check-what-remains-unprocessed)
- **A deleted record still opens by reference.** Deletion removes the current search result and preserves prior versions. For access revocation, follow the [storage and access guidance](./production.md#storage-boundary).
