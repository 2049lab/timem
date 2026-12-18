# Connect an application

Install the `timem-core` distribution and import `timem`. Keep your app in charge of identity, permissions, upstream cursors and media files. Feed one authorized page at a time to a user-scoped `Memory` handle. For an older SQLite format, [replay the original feed in a fresh database](releasing.md).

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

## Ingest typed items or segments

If your application already produces segments, pass its authorized page directly.
Keep one representation per feed. A combined page indexes only the segment
entries and uses matching originals to recover exact media clocks and file blob IDs.

```python
from timem import Memory

def read_page(host, user, query):
    with Memory(user=user) as m:
        page = host.segments(user, page_size=50)
        m.ingest(page)
        return [(hit.text, m.locate(hit)) for hit in m.search(query)]
```

Use `m.ingest(host.items(user), blobs=approved_bytes)` for originals. Supply a
mapping from blob IDs to bytes only when local processing needs them.
Alternatively, read a blob on demand with the host's own authorization checks
using the `blob_id` returned by `m.locate(hit)`. Keep your database open across
pages and advance the host cursor after each successful import.

The pair `kind/subtype` becomes the stream name. These eight pairs are recognized
on typed input. Custom streams still accept ordinary journal changes.

| Stream | Item payload | Evidence |
| --- | --- | --- |
| `conversation/transcript.ambient` | `messages[]` with ID, timestamp and content blocks | Individual utterances with roles and message IDs |
| `conversation/agent.session` | The same message shape | Main conversation turns, excluding tool and system messages |
| `document/note` | Ordered `content[]` and optional `attachments[]` | Mixed text and media with block positions |
| `document/doc` | Ordered content and optional title or author | Reference sections with character offsets for long or sectioned text |
| `media/image` | A single `ref` or an array of `files` | Descriptions and image positions, with blob IDs when supplied |
| `media/audio` | A recording and optional `transcript` | Text or timed utterances |
| `media/video` | A recording and optional `script` | Text or shots with source timecodes |
| `media/file` | File reference and MIME type | Extracted reference text and source coordinates |

An item has an `item_id`, `occurred_at`, `kind`, `subtype` and `payload`.
Media payloads repeat the subtype as `media_type`. Use a `ref` containing a
`blob_id` or `url`. A transcript or script can contain `text` or a `segments`
array of objects with `text` and `time_ms: [start, end]`. Supplied descriptions
and transcripts take precedence. With bytes, missing results use registered
`caption`, `transcript`, `script` or `file_text` recognizers returning text.
UTF-8 text files have a local decoder. Other unresolved blocks remain pending.
Blob bytes passed this way stay at the host. TiMem persists their digest and
derived observations. URLs are never fetched. Use `Change(content=...)` for
SDK-managed originals.

A prepared segment carries `segment_id`, `kind`, `subtype` and `entries[]`.
Each entry has `at`, optional `end_at`, ordered `content` blocks and
`source.item_id` with an optional `source.locator`. Entry clocks can be rounded.
For absolute millisecond precision pass `{"segments": segments, "items": originals}`
with matching versions. File offsets remain available either way. A text-only excerpt without a
file reference resolves to its item ID. Include the matching authorized file
item to recover its blob ID. Each entry
is visible as a unit at its end time. Whole-segment summaries are ignored so
that an earlier turn cannot reveal a later one.

Document and file references remain searchable and marked `[reference]`. They
cannot replace a personal memory's `current` episode. They are excluded from
automatic history prompts. A custom processor may explicitly consult them.

**Identity and changes.** Keep the returned refs, one per message or prepared
entry and one per other original. Identity uses the owner app, item and source
locator within the stream. Without a locator the segment sequence and entry
index must stay stable. A changed segmentation needs explicit removal of
retired keys. Use the upstream item version or pass `revision=` on import
(default 1 when absent). Set `observed_at=` to the time the observation became
available, especially for late arrivals. Otherwise the row's observation,
update or creation timestamp is used, then import time. Replay identical
bytes on retries. Send `Change(ref.stream, ref.source, revision, deleted=True)`
for each removed source. A partial page never implies deletion.

[Run a late photograph through three revisions](../examples/observations.py)
and compare the history before and after withdrawal.

## Journal change contract

- Pass `Change` values or dictionaries with the same fields. Use one stable `stream` and `source` pair per upstream item. The handle supplies the user. A record is a full replacement. Omitted metadata is cleared.
- Supply a nonnegative integer `revision` below 2⁶³ that increases per source. Gaps are fine. Keep separate keys for separate accounts. If the upstream lacks revisions, assign an ordered sequence in your connector and retain it across retries.
- `at` records event time. Set `end` to cover the final turn or sample. `observed_at` defaults to the page import time. Supply it when you know when that revision became available.
- `ingest` returns a reference per input, in order. Keep pages small enough to fit in memory. Advance your cursor after success. The journal, receipts and all affected projections commit together. Processor exceptions roll them back. External side effects cannot be rolled back.
- Replaying a known revision with identical content returns its original reference, even after a later edit. An unchanged higher revision reuses the local version. A previously unseen older revision, conflicting retry or attempt to overwrite local edits raises `Conflict`. Give each key one writer.
- Send an explicit tombstone for a removal. Missing rows in partial pages have no effect. A deleted key stays reserved. Prior originals and import receipts remain on disk. If revocation requires physical removal, use an isolated disposable database and discard it under your app's retention policy.

## Decide where the raw material lives

A host can supply a stable URI and already authorized observations, with no raw copy in TiMem. Alternatively, pass `content=` bytes to store a versioned original. `m.content(ref, as_of=...)` reads that revision. The SDK never fetches an arbitrary address. Keep bytes separate from JSON. `to_json` serializes SDK results and cannot encode binary input changes.

```python
from timem import Change, Memory

clip = Change("audio", "session-7", 1, at="2025-01-01T08:00:00Z",
              end="2025-01-01T08:01:11Z", uri="archive:session-7",
              data={"chunks": [{"speaker": "A", "seconds": 32, "text": "Turn left."}]},
              want=("transcript", "acoustic"))
with Memory(user="guide") as m:
    ref, = m.ingest([clip])
    assert m.get(ref).data["pending"] == {"acoustic": "unavailable"}
    turn = m.search("left")[0]
    assert turn.ref == ref
    assert (turn.interval[0] - turn.at).total_seconds() == 32
    assert turn.interval[0] == turn.interval[1]
```

The transcript already exists. The missing waveform prevents a level measurement. `turn.at` and `turn.end` cover the entire source. `turn.interval` locates the spoken words on the event clock. This cue has only a start, so both endpoints are the same. A processor can supply `Finding(..., span=(32, 34))` for a two-second passage. Offsets are in seconds relative to `event.at`.

A separate track from this recording can use the same exact `uri` and its own source key. Eligible tracks can pair in `timeline` and `recall` when their evidence times line up. Use a stable recording identifier without credentials. Timing comes from each source. Access still requires authorization. [See the working example](sequences.md).

If the host grants raw access later, send a newer full change with the authorized bytes and the supplied transcript. The host controls identity, permissions, retention and revocation. Keep each independently revocable scope in its own database. Grouping uses the whole authorized user journal. A stream filter alone cannot protect a data source from other consumers of the file.

## Keep each frame on its own clock

Two frames from one shoot can be 71 seconds apart. Give each upstream entry a stable `source` and a separate `Change`. Keep mutable grouping in `data`. Pass the existing caption as `text` so the image processor can index it directly without opening the file or running recognition again.

```python
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from timem import Change, Memory

start = datetime(2025, 5, 3, 8, tzinfo=timezone.utc)

def frame(key, offset, caption):
    at = start + timedelta(seconds=offset)
    return Change("image", key, 1, at=at, observed_at=at + timedelta(seconds=2),
                  text=caption, uri=f"media:{key}", data={"group": "harbor"})

early = frame("f31", 0, "Empty pier.")
late = frame("f32", 71, "A canoe arrives.")
with Memory(user="reader") as m:
    first, second = m.ingest([early, late])
    minute = start + timedelta(minutes=1)
    assert [s.ref for s in m.search(as_of=minute)] == [first]
    assert [s.ref for s in m.search(start=minute)] == [second]

    correction = replace(late, revision=2, observed_at=start + timedelta(minutes=5),
                         text="A kayak arrives.", data={"group": "kayaks"})
    revised, = m.ingest([correction])
    assert m.search(as_of=start + timedelta(minutes=2))[0].ref == second
    assert m.search("kayak")[0].ref == revised
    assert m.get(revised).at == m.get(second).at
```

Here each caption became available two seconds after capture. Set `observed_at` to the actual availability time in your feed. The `as_of` cutoff limits what was known then. The `start` filter selects events by capture time. Within a longer source, `start` and `end` filters use the evidence interval. All findings from one `Event` share its visibility boundary. The complete source must have ended and its revision must have been observed by `as_of`. A `locator` points into the original. To publish or correct a frame independently, keep its own source even if it shares a recording URI.

Sending `deleted=True` preserves prior revisions for historical reads. `get` can still resolve an old revision. A historical cutoff is a time filter, never a permission check. For access revocation, stop serving the affected scope, isolate its journal, discard derived projections and cached answers, and rebuild in a fresh database from the remaining authorized originals. Apply the same retention policy to attachments, backups and exports.

## Return evidence

`to_json` encodes stories, timelines, search results, traces and exact events as JSON strings with UTC timestamps. Stories include the overview, source references and episodes. For a small model prompt, send only `story.overview`. Its character budget does not limit the full serialized result. Keep references available for an authenticated drill-down. Segments retain turn locators and dependency links. Use `m.trace(segment)` for earlier evidence, then `m.get(ref)` for an original. Pass the same `as_of` to all three historical reads.

Treat `story.highlights` from `memories()` as a variable-length list. Its size grows logarithmically with the history. Each `Link` identifies a revision and a part. Resolve it against the returned segments before opening the original. A later tentative report can be visible alongside the last confirmed episode.

```python
from timem import Memory

with Memory(user="reader") as m:
    key = {"subject": "Gallery", "name": "door"}
    confirmed = m.add(stream="sensor", data={**key, "value": "locked"})
    m.add(stream="sensor", data={**key, "value": "open", "status": "uncertain"})
    story = m.memories()[0]
    assert story.current.segments[-1].ref == confirmed
    parts = {s.link: s for ep in story.episodes for s in ep.segments}
    for link in story.highlights:
        segment = parts[link]
        print(segment.interval, segment.locator, m.get(link.ref).data["value"])
```

The overview keeps the opening, the two newest reports, the latest confirmed observation and the latest confirmed change. [Older links are grouped by kind and count](architecture.md). A history page holds up to 1,000 segments, including the highlighted ones. All originals remain searchable with `recall(question)`. Its `highlights` identify the excerpts selected for that question under the requested character budget.

Use `episode.phase` to show when a history starts (`started`), continues (`continued`) or changes (`changed`). A pending or uncertain episode remains visible, while `story.current` points to the last supported episode when one exists. A question can span histories, so `recall` leaves `current` unset.

If an optional model ran, `episode.interpretation` can include its judgment. A supported `same` decision can extend one occurrence across a long gap. `continued` suggests a later occurrence in the same history. `ongoing` leaves the usual timing rules in effect. The model may also propose `changed` or `uncertain`. Use the stored phase and the linked originals when displaying the result.

A local Python worker can write these strings directly to a host process. Only expose results the caller may read. Even a summary may contain sensitive text. Check access before resolving a reference. A `Ref` identifies a revision and grants no permission.

Run [the connector example](../examples/connector.py) to see a late sound check change a decision, an old page retry safely and a removal withdraw the evidence. See [processors](processors.md) for custom decoders and read policies.

## Try a Swift host

In a checkout with the wheel installed, run the worker and pipe its output to [a small Foundation reader](../examples/Trace.swift).

```sh
python examples/connector.py | swift examples/Trace.swift
```

The worker emits one JSON trace. The host decodes the review and matches its evidence by user, stream, source, version **and** segment part. The output identifies the second local revision of the microphone check. The upstream edit number is 8. These numbers serve different purposes.

For an app with background sync, keep one local worker per authorization scope. Split long conversations and recordings at natural boundaries with their own start and end times. Pass stable references to externally stored media. Index each change page and persist its cursor only when the transaction succeeds. If access is revoked, stop serving the affected index before rebuilding it with the remaining authorized sources.
