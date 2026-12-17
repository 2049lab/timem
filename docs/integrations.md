# Connect an application

Install the `timem-core` distribution and import `timem`. Keep your app in charge of identity, permissions, upstream cursors and media files. Feed one authorized page at a time to a user-scoped `Memory` handle.

```python
import json
from timem import Change, Memory, Ref, to_json

with Memory(user="reader") as m:
    page = [Change("notes", "n4", revision=7, at="2024-03-05T16:45:00Z",
                   text="Check the microphone.", topic="concert", uri="archive:notes/n4/7")]
    refs = m.ingest(page)
    assert m.ingest(page) == refs
    result = json.loads(to_json(m.recall("concert")))
    source = Ref(**result["sources"][0])
    assert m.get(source).uri == "archive:notes/n4/7"
    m.ingest([Change("notes", "n4", revision=8, deleted=True)])
    assert not m.search()
```

## Start with a conversation

For one authorization scope, bind the user when opening the file. A shared service can also use a single connection per thread and pass the authenticated identity on every operation.

```python
from timem import Memory

with Memory() as m:
    turns = [{"role": "user", "content": "The new studio opens on Sunday."}]
    ref = m.add(turns, user_id="blue", source="turn-1")
    story = m.recall("When does the studio open?", user_id="blue", budget=350)
    assert story.sources == (ref,)
    assert not m.search("studio", user_id="green")
    assert m.get(ref, user_id="blue").data["messages"] == turns
```

A call without `user_id` on a shared handle uses the default journal. References never select a user automatically. A handle opened with `user=` rejects attempts to switch users. These are data partitions. Always verify an identity in the host. A stream filter on the read side cannot revoke information already captured by a processor. Use separate databases or trusted policies for separate audiences.

## Import contract

- Pass `Change` values or dictionaries with the same fields. Use one stable `stream` and `source` pair per upstream item. The handle supplies the user. A record is a full replacement. Omitted metadata is cleared.
- Supply a nonnegative integer `revision` below 2⁶³ that increases per source. Gaps are fine. Keep separate keys for separate accounts. If the upstream lacks revisions, assign an ordered sequence in your connector and retain it across retries.
- `at` records event time. Set `end` to cover the final turn or sample. `observed_at` defaults to the page import time. Supply it when you know when that revision became available.
- `ingest` returns a reference per input, in order. Keep pages small enough to fit in memory. Advance your cursor after success. The journal, receipts and all affected projections commit together. Processor exceptions roll them back. External side effects cannot be rolled back.
- Replaying a known revision with identical content returns its original reference, even after a later edit. An unchanged higher revision reuses the local version. A previously unseen older revision, conflicting retry or attempt to overwrite local edits raises `Conflict`. Give each key one writer.
- Send an explicit tombstone for a removal. Missing rows in partial pages have no effect. A deleted key stays reserved. Prior originals and import receipts remain on disk. If revocation requires physical removal, use an isolated disposable database and discard it under your app's retention policy.

## Return evidence

`to_json` encodes stories, timelines, search results, traces and exact events as JSON strings with UTC timestamps. Stories include the overview, source references and episodes. For a small model prompt, send only `story.overview`. Its character budget does not limit the full serialized result. Keep references available for an authenticated drill-down. Segments retain turn locators and dependency links. Use `m.trace(segment)` for earlier evidence, then `m.get(ref)` for an original. Pass the same `as_of` to all three historical reads.

A local Python worker can write these strings directly to a host process. Only expose results the caller may read. Even a summary may contain sensitive text. Check access before resolving a reference. A `Ref` identifies a revision and grants no permission.

Run [the connector example](../examples/connector.py) to see a late sound check change a decision, an old page retry safely and a removal withdraw the evidence. See [processors](processors.md) for custom decoders and read policies.

## Try a Swift host

In a checkout with the wheel installed, run the worker and pipe its output to [a small Foundation reader](../examples/Trace.swift).

```sh
python examples/connector.py | swift examples/Trace.swift
```

The worker emits one JSON trace. The host decodes the review and matches its evidence by user, stream, source, version **and** segment part. The output identifies the second local revision of the microphone check. The upstream edit number is 8. These numbers serve different purposes.

For an app with background sync, keep one local worker per authorization scope. Split long conversations and recordings at natural boundaries with their own start and end times. Pass stable references to externally stored media. Index each change page and persist its cursor only when the transaction succeeds. If access is revoked, stop serving the affected index before rebuilding it with the remaining authorized sources.
