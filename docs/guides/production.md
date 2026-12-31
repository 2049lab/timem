---
description: Sync an ordered feed to a user-bound TiMem journal. Verify retries, corrections and historical reads after reopening SQLite.
---

# Sync a timestamped feed to SQLite

Use `Memory.ingest()` when another system owns the records and may resend them. The application authenticates the caller, selects the authorized changes and saves the sync cursor. TiMem commits each page to a local journal.

## Verify a correction across restarts

This example runs with [timem-core 0.9.0](../start/install.md). A deployment report arrives at 09:02 UTC. At 10:00 the upstream system corrects the zone. After reopening the file, the connector receives the original report again.

```python
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from timem import Change, Memory

report = Change(
    "deployments", "run-42", revision=7,
    at="2025-03-01T09:00:00Z", observed_at="2025-03-01T09:02:00Z",
    text="Build B742 deployed to zone A.",
)
correction = replace(
    report, revision=8, observed_at="2025-03-01T10:00:00Z",
    text="Build B742 deployed to zone B.",
)
cutoff = "2025-03-01T09:30:00Z"

with TemporaryDirectory() as directory:
    path = Path(directory) / "journal.db"
    with Memory(path, user="alpha") as journal:
        first, = journal.ingest([report])
        revised, = journal.ingest([correction])

    with Memory(path, user="alpha") as journal:
        retry, = journal.ingest([report])
        assert retry == first
        assert journal.search("B742", as_of=cutoff)[0].ref == first
        assert journal.search("B742")[0].ref == revised
        assert journal.get(first, as_of=cutoff).text == report.text
        assert journal.get(revised).text == correction.text
        print([event.ref.version for event in journal.versions(first)])

    with Memory(path, user="beta") as journal:
        assert not journal.search("B742")
```

The script prints `[1, 2]`, the local versions assigned to upstream revisions 7 and 8. Retrying revision 7 returns its original reference. A current search still finds zone B, while the 09:30 snapshot shows zone A.

The temporary directory is removed on exit. In an application, use a stable path in a protected data directory and bind `user=` to the authenticated identity each time you open it.

## Commit one page at a time

1. **Identify each record.** Keep `(user, stream, source)` stable across edits. Give the next deployment a new source. Assign one writer to each key and keep its upstream revisions in increasing order.
2. **Send the full revision.** Include all fields to retain. Set `at` to the event time and `observed_at` to when this revision became available. Omitting `observed_at` uses import time, which changes historical reads during a backfill.
3. **Save the cursor after `ingest()` returns.** A failed page rolls back. If the process stops between commit and checkpoint, resend the identical page, including any bytes. A higher revision with unchanged content can reuse the same local version.
4. **Handle conflicts explicitly.** If the same revision carries different content, reconcile it upstream. Avoid local `update()` or `delete()` on feed-owned keys. See [write failures](troubleshooting.md#write-errors).

## Storage and access {#storage-boundary}

- **Access.** A user binding partitions reads. The SQLite file is unencrypted. Enforce access in the host before opening a journal or resolving a reference. Use separate files for scopes that can be revoked independently.
- **Removal.** Send a higher revision with `deleted=True` to withdraw a key from current results. Omissions have no effect. Earlier versions remain readable and the key stays reserved. For revocation, block the old scope, invalidate cached results and [replay authorized data](../releasing.md#replay-an-older-journal) into a fresh file.
- **Concurrency.** Use one connection per thread. SQLite serializes writes. Processors and recognizers run inside the transaction. Keep slow network calls and external side effects outside that transaction.

See the [change contract](../integrations.md#journal-change-contract) for input constraints and [deployment notes](../architecture.md#deployment-boundary) for operational limits.
