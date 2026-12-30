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

## Search already prepared passages

Use `timem.passages.PassageIndex` when an application already supplies dated evidence
with stable source IDs, revisions and ordered passages. Open one index per owner.
Supply the complete visible revision map to `sync` whenever the source snapshot
changes. The loader returns a `Source` only for a new or changed revision. A revision
must change whenever the text, order, date or source mapping changes. Omitted sources
leave the index. Search returns positions into the original sequence, so an application
can resolve a citation without storing another journal or matching by text.

```python
from timem.passages import PassageIndex, Source

index = PassageIndex()
scope = {"note": "version-1"}
index.sync(scope, lambda key: Source("2025-02-01T12:00:00Z", ("F47K", "Board at the pier")))
hit, = index.search("f47k", allowed=scope)
assert (hit.item, hit.part) == ("note", 0)
index.sync({}, lambda key: None)
assert not index.search("f47k", allowed=scope)
```

Text search prefers literal evidence. Codes, links and tags match complete tokens.
When a phrase is absent, several cues must match the same passage. Each hit exposes
up to three matching text positions in `parts`, best first. The first remains
available as `part`. Vector-only hits have no text positions. Only allowed, current
sources participate. Repeating a query can reuse matches on unchanged sources.
Each search checks the supplied revisions and ranks within that scope. An empty query returns
nothing. Use a serial reader for search and snapshot updates. Closing the index
releases its prepared text and cached matches. Use `Memory` for journal writes,
historical views, provenance across revisions and event evolution.

Set `Source(..., raw=True)` for a long original split into windows. Use distinct
source IDs when one original and its reviewed reading are both available. A
reviewed reading wins a date tie on literal matches. Lexical search checks every
window in shortlisted originals for shared cues and scores up to eight matching
windows per original. Switching a source between modes requires a new revision.
For a large snapshot the reader keeps disposable text blocks in memory.
Each block covers 128 sources in retrieval order. Only short raw sources
totaling up to 256 characters each are copied into the block. A block can
rule out sources only when the request covers every copied revision.
Long sources and readings are checked individually. A narrower or stale
request probes only the permitted sources. Matches, term scores and evidence positions are
always verified within their own sources. Updates replace affected blocks
and closing the reader releases them. No additional text is stored on disk.

When two views represent the same source, pass `groups={view_id: source_id}`
to `recall`. Unmapped views keep their own ID. The mapping only affects ranking
within the allowed set. Each source gets at most one vote per retrieval method,
and duplicates consume no rank positions. The returned `item` identifies the
best text view, or the best vector view if there is no text hit. A vector from
a different view can support the rank without supplying a mismatched citation.

For hybrid recall, attach a `timem.vectors.VectorCollection` backed by a host-supplied
store. TiMem owns revision reconciliation, removal, candidate selection, passage
ranking and reciprocal rank fusion. The store owns persistence, encoding and vector
operations. A host may use its existing vector store. Keep a single writer lease per
directory and a distinct directory for each owner, model and passage format. The
host must validate permissions and original versions again before delivering evidence.

For collections of mixed document lengths, `sync(..., batch_size=2048,
max_chunks=1024)` groups short documents into larger publications. Each batch
respects both limits, except that a single longer document is kept whole.
With a chunk limit, the loader receives up to 64 changed keys at a time.
Without one, the loader and publication both use `batch_size` as before.
An append publishes the new fingerprints only after backend confirmation.
Replacements and withdrawals still invalidate the old fingerprints first.

Use `collection.needs_sync(revisions)` to detect changes, withdrawals and unfinished
cleanup. A backend with interrupted writes exposes `needs_recovery` while cleanup is
pending and reports only published IDs in `items`. Its next `sync` must finish cleanup
even if no new documents arrive. Unchanged sources remain searchable.

When the encoder is offline, call `collection.prune(revisions, reconcile=check)`
with the complete authorized snapshot. The check must raise if that snapshot has
changed. Pruning withdraws revoked, superseded and orphaned vectors without
loading or embedding documents. New and changed documents remain pending for
`sync`. The return value counts physical removals and retained vectors, with
`updated` set to zero. A failed input load during `sync` also triggers this
cleanup after revalidation, then propagates the load error.

By default `recall` includes dates, mixed questions and acronyms in hybrid search.
Punctuation around a standalone code or tag preserves its exact identifier match.
Queries without meaningful cues use only literal text.
Use `exact=True` for literal text only. Each index allows one vector request at a
time. The first vector request gets 3.5 seconds for startup and later requests
get 0.8 seconds. Pass `timeout` in seconds to override either deadline. Text search
runs in parallel. If the vector request runs longer, subsequent searches use scoped text until the
request finishes. Late results are discarded. The backend must set its own I/O
timeouts because an already running operation cannot be forcibly stopped.

If the vector query raises `OSError` (including `TimeoutError`), `RuntimeError` or
`ValueError`, recall returns the scoped text results and logs only the exception
class. Signal access denials with `PermissionError`. Denials received before the
deadline and errors in text search propagate to the caller. Enforce access before
calling `recall` even if the vector backend also checks permissions.

### Select evidence by task

Pass an `EvidencePolicy` from `timem.evidence` to `PassageIndex.recall` to
rank before truncation. This reader works without a host SDK or a model.
`context_type` selects session, project, decision, person, event, knowledge,
preference or original evidence. `intent` selects continue, review, research or
verify. Both default to auto and may be supplied independently. Source filtering
belongs in the caller's authorized revision map. A source may have several
`context_types`. They describe evidence and never confer access.

Supply `turns` parallel to the original passages. Use None for unlocated text
and repeat the same Turn.id for overlapping windows. Offsets and Hit.span count
Unicode code points, not bytes, relative to the source turn and selected passage
respectively. Hit.parts starts with the selected part and may contain supporting
parts of this same revision. Hit.copies lists equivalent permitted source IDs,
never substitute citation coordinates. A continuation may include a nearby
answer that omits the cue. The caller must verify all citations before delivery.
Diagnostic traces are opt-in and may contain excerpts, so protect them like input.

Each `Hit.ranges` entry is a (position, start, end) triple. These are the
only spans to deliver within `max_chars` (256 through 16000, default 4000).
A vector-only position names a vector chunk. Supply `Source.vector_lengths` in
chunk order if the vector partition differs from the text partition. When
`Hit.paired` is true, both original turns are needed to establish the match.
For continuation, a full topic match can occur in any word order or across an
immediate prompt and response. The budget reserves both required spans.

For keyword topics mixing Han characters and Latin words, spaces at script
boundaries are optional. For example, both “草原 UV” and “草原UV” match
“草原UV怎么防护”, but neither matches “草原 SUV” or “草原 /UV/log”.
A non-phrase match needs all words within 180 code points of one passage,
or a cited prompt and its immediate answer for continuation. A heading alone
cannot displace a matching exchange. A vector score can contribute to the
ranking of these matches but cannot supply a missing word. Session continuation
prefers evidence of progress in a conversation over lookup requests or a list
of desired report sections in a single prompt. Repeated openings are spaced
apart before truncation without treating distinct replies as copies. Continuation
shares a small evidence budget across results, carrying unused space forward and
keeping both anchors of a split match together whenever they fit.

The selector uses bounded lexical rules in English and Chinese. It cannot infer
a topic from an unqualified request to resume, or establish that a passage
answers the question. For exact identifiers use the literal search interface.

```python
from timem.evidence import EvidencePolicy
from timem.passages import PassageIndex, Source, Turn

index = PassageIndex()
scope = {"workshop": "r1"}
source = Source(
    "2025-02-12T10:00:00Z",
    ("How should we set up the kiln?", "We finished the vent. Next step is a firing test."),
    raw=True,
    turns=(Turn("m1", "user"), Turn("m2", "assistant")),
    context_types=frozenset({"session", "project"}),
)
index.sync(scope, lambda item: source)
hits = index.recall(
    "kiln", allowed=scope, versions={"workshop": 1}, limit=4,
    policy=EvidencePolicy(context_type="session", intent="continue", max_chars=800),
)
assert hits[0].parts == (0, 1)
index.close()
```
