# Teach a stream

A stream tells TiMem how to process one kind of input. Its name identifies the input, and its `kind` selects the built-in parser. Several streams can use the same parser. Add prefix rules to label messages or write a processor for custom logic.

Install with `python -m pip install timem-core`. Here `Failed:` marks an upload message with the stage label `failure`. The first search returns the latest retry. The second gives priority to the failure, so you can see why the upload failed.

```python
from timem import Memory, RetrievalPipeline, Stream

uploads = Stream("uploads", "chat", rules=(("Failed:", "failure"),))
failures = RetrievalPipeline(prefer_stages=("failure",))
with Memory(streams=[uploads]) as m:
    error = m.add(["Failed: upload timed out"], stream="uploads", at="2025-01-02T12:00:00Z")
    retry = m.add(["Retrying upload"], stream="uploads", at="2025-01-02T12:01:00Z")
    assert m.search("upload", limit=1)[0].ref == retry
    hit, = m.search("upload", pipeline=failures, limit=1)
    assert hit.ref == error and hit.points[0].stage == "failure"
```

See [query options](retrieval-pipeline.md) for reusable settings and Python callbacks.

## Built-in input shapes

Without an explicit definition the stream name acts as its kind. `m.add("a note")` defaults to `notes` with kind `text`. `m.add(messages=["First turn", "Second turn"])` defaults to `chat`. Inputs can include a `uri`, `topic`, JSON object in `data` and the event clocks.

| Kind | Structured input in `data` | Result |
| --- | --- | --- |
| `text` | Supply the top-level text argument | Verbatim text |
| `chat`, `ai` | `messages` array of strings or turns | Ordered points grouped by topic or exchange |
| `audio`, `transcript`, `video` | `chunks` with optional `start` and `end` or `seconds` | Timed turns become separate segments with speaker and source points |
| Any kind | `subtitles`, `segments`, `annotations`, `ocr` | Searchable evidence with supplied timecodes and status |
| `audio`, `transcript`, `video` | `transcript` string when no chunks are supplied | Supplied transcript |
| `image`, `video` | `caption` string | Supplied caption |
| `document` | `sections` array of strings or turns | Ordered section points |
| `sensor` | Scalar `samples` or three-axis `xyz`, optional `hz`, `window`, `threshold` | Sample statistics, adjacent differences or measured window transitions |
| `activity`, `event` | `name` string | Supplied event name |
| No usable finding | Original payload and optional URI | A locatable `pending` segment |

### From an observation to a changing memory

A stream can request recognized fields on every input with `Stream(..., want=...)`. A nonempty request on an individual write overrides that default. Each [recognizer](media.md) gets its declared inputs in order. The example below parses a known instrument log format. The incoming rows have no topic labels. A second device can supply the same kind of reading directly.

```python
from timem import Memory, Recognizer, Stream

def instrument(line):
    value, unit = line.split()
    return [{"subject": "tank", "name": "depth", "value": int(value), "unit": unit}]

models = {"observations": Recognizer("depth-1", instrument, requires=("text",))}
with Memory(streams=[Stream("meter", want=("observations",))], recognizers=models) as m:
    m.add("23 cm", stream="meter", at="2025-04-01T10:00:00Z")
    reading = m.add("26 cm", stream="meter", at="2025-04-02T10:00:00Z")
    m.add(stream="sensor", at="2025-04-03T10:00:00Z",
          data={"subject": "tank", "name": "depth", "value": 60,
                "unit": "cm", "status": "uncertain"})

    history = m.memories("tank depth")[0]
    assert [e.phase for e in history.episodes] == ["started", "changed", "uncertain"]
    assert history.current.segments[0].ref == reading
```

Every kind accepts `data["observations"]` as a list. A reading has a nonempty `name`, a scalar `value` and optionally `subject`, `unit`, `locator` and `status`. The `event`, `activity` and `sensor` kinds also accept a single reading directly. Subject, name and unit form an exact key within the user. Use a subject when tracking different objects. Different units stay separate. Any difference in the displayed value counts as a change. Filter noise and normalize units upstream when appropriate. The original log line and a derived reading can be independently searchable segments with the same source.

Use a recognizer for reusable work on the declared content. Use a processor with `ctx` for decisions that depend on earlier events.

### Conversations and attachments

Pass a list of strings or messages to `add`, or pass a single `{"role": "user", "content": "Ready?"}` object. The SDK stores the turns in `event.data["messages"]`. You can pass extra source fields in `data`. To revise a conversation, call `m.update(ref, messages=new_turns)`. This replaces all turns and preserves those extra fields. A custom stream with no configured kind and no top-level text also recognizes message lists.

The question and its reply share one segment. A second question starts another. The image stays `pending`. The amount comes from the supplied reply.

```python
from timem import Memory

turns = [
    {"role": "user", "content": [
        {"type": "text", "text": "What is the receipt total?"},
        {"type": "image_url", "image_url": {"url": "file:receipt.jpg"}},
    ]},
    {"role": "assistant", "content": "The total is 20 dollars."},
    {"role": "user", "content": "How do I request a refund?"},
]
with Memory() as m:
    ref = m.add(turns, stream="chat")
    first, = m.search("receipt")
    assert first.points[0].locator == "$.messages[0].content[0].text"
    assert first.points[1].text == "assistant: The total is 20 dollars."
    assert m.search("refund")[0].part != first.part
    attachment = next(s for s in m.search() if s.status == "pending")
    assert attachment.locator == "$.messages[0].content[1]"
    assert m.get(ref).data["messages"] == turns
```

- A turn accepts `text` or `content`, an optional `speaker` or `role`, and optional `topic` and `stage`. Explicit topics group turns across the source. A turn without a topic inherits the event topic. With neither, a `user` or `client` turn starts a new segment. Untagged `assistant` and `tool` replies follow that turn, including its topic if supplied. Plain strings keep their original indices.
- A content array can mix strings and objects. Text parts with type `text`, `input_text`, `output_text` or no type become searchable points. Each other part gets its own pending segment. Use its locator and source reference to recover the original payload.
- Stages use explicit annotations first, then case-insensitive prefix rules in declaration order, then [built-in cues](../src/timem/processors.py) and question marks. Unmatched conversation turns are `unknown`. The preview includes the opening and latest point of each stage. Search covers all point texts.
- Locators beginning with `$.` refer to the original data fields, with `$.text` reserved for the top-level text. Custom locators can use a page, frame or offset convention of your choice. Use the source reference to retrieve the revision behind a locator. A timecode in a locator alone does not set an evidence interval.

For media, top-level text is treated as a supplied description. Pass only the URI and metadata when the contents have not been interpreted. Files stay where you put them. A reference alone cannot preserve the contents of a mutable external file.

## Write a processor

A callable receives an `Event` and a short-lived `Context`. Return one `Finding` or an iterable. An empty iterable preserves the input as pending. Use `ctx.default()` for the built-in output and `ctx.guide` for an optional instruction string. Only your code or a [configured model](models.md) can interpret a guide.

This processor keeps the built-in document parser and uses the document’s `collection` field as the topic. If the field is absent, it keeps the event topic.

```python
from dataclasses import replace
from timem import Memory, Stream

def index_pages(event, ctx):
    for segment in ctx.default():
        yield replace(segment, topic=event.data.get("collection", event.topic))

catalog = Stream("catalog", "document", processor=index_pages)
with Memory(streams=[catalog]) as m:
    m.add(stream="catalog", data={"collection": "backups", "sections": ["Schedule", "Storage"]})
    assert len(m.recall(topic="backups").sources) == 1
```

Use `m.recall(topic="backups")` to select the exact group. The positional argument in `m.recall(question)` is always a text query, even when the question matches a topic name. Combine both to look for evidence within a group, as in `m.recall("schedule", topic="backups")`.

### Locate evidence within a source

Give a finding a `span` in seconds from the source start. A marker at a single instant uses equal offsets. In this example, the instrument records an opening at second 3. A reader can find it inside the log after the complete recording becomes available.

```python
from datetime import datetime, timedelta, timezone
from timem import Finding, Memory, Stream

def marker(event, ctx):
    t = event.data["seconds"]
    return Finding(event.data["label"], locator="$.label", span=(t, t))

start = datetime(2025, 4, 1, tzinfo=timezone.utc)
tick = start + timedelta(seconds=3)
end = start + timedelta(seconds=10)
with Memory(streams=[Stream("meter", processor=marker)]) as m:
    m.add(stream="meter", at=start, end=end, observed_at=end,
          data={"seconds": 3, "label": "Valve opened"})
    hit, = m.search("valve", start=tick, end=tick)
    assert hit.interval == (tick, tick)
    assert (hit.at, hit.end) == (start, end)
    assert not m.search("valve", as_of=tick)
```

`Finding.span` accepts an ordered pair of finite, nonnegative numbers. TiMem converts an in-range span into `Segment.interval` in UTC. Without a span, or when the span exceeds the source duration, the interval defaults to the entire source. Query filters `start` and `end` use inclusive overlap with the evidence interval. Visibility at `as_of` still requires both the source end and the revision's observation time to have passed. See [timed media](sequences.md) and [snapshot rules](architecture.md).

Processors can run again during dependent replay, a rebuild or historical reconstruction. Keep them deterministic. Put expensive recognition in a [recognizer](media.md) so replay can use the saved result. For a result that arrives later, update the source with the complete upstream payload and set `observed_at` to when the result became available.

## Read only useful context

| Expression | Scope |
| --- | --- |
| `ctx.history()` | Earlier segments of this stream |
| `ctx.history("notes", limit=1)` | Latest eligible note |
| `ctx.history(("chat", "notes"), topic=event.topic)` | Both streams, filtered by exact topic if supplied |
| `ctx.history("*", within=timedelta(minutes=5))` | All permitted streams in a narrower window |
| `ctx.recall("backup", streams="notes")` | Ranked matches from earlier notes |

Set `Stream("review", read=("chat", "notes"))` to permit those streams plus the stream itself. The default allows only itself. `read=("*",)` explicitly permits every stream for that user. A disallowed named stream raises `PermissionError`. All calls share at most eight lookups and a total of `Stream.limit` returned hints (default 8, maximum 64). Set the limit to zero to disable history. The lookback defaults to one day.

Both methods return frozen hints and share the same read policy, time window, call count and hint budget. `ctx.history()` orders hints newest first. `ctx.recall(question)` ranks local evidence and can follow shared cues and citations for up to two steps. It never invokes an application’s `similarity` callback.

Hints carry a segment link, source time bounds, topic, status and the first 512 characters of the segment text. They contain no original payload. Filter by status before relying on a hint. Only sources ending **before** this input starts are eligible, even for a finding with an earlier span. The earliest contributing event must begin inside the requested window. A reader must have access to every stream queried by an upstream processor, even if a query returned no matches. A prior all-stream query with unrestricted access therefore requires unrestricted access downstream.

Call history only when needed. In [the project example](../examples/story.py) a requirement found in chat triggers a second lookup for a test. In [the IMU example](../examples/imu.py) signal statistics decide whether a travel lookup is useful. A context expires when its processor returns.

### Cite only the evidence a finding uses

The processor reads two notes about backups. Only the failure report supports the finding. `trace` returns the finding itself followed by that report. Correct the report and TiMem runs the processor again. The revised finding cites no earlier note.

```python
from datetime import datetime, timedelta, timezone
from timem import Finding, Memory, Stream

def inspect(event, ctx):
    matches = ctx.recall("backup", streams="notes", limit=3)
    for hit in matches:
        if hit.status == "ready" and "failed" in hit.text:
            return Finding("Backup failure found.", citations=(hit.link,))
    return Finding("No failure found.", citations=())

review = Stream("review", processor=inspect, read=("notes",))
t = datetime(2025, 1, 1, tzinfo=timezone.utc)
with Memory(streams=[review]) as m:
    report = m.add("Backup failed.", at=t)
    m.add("Backup schedule saved.", at=t + timedelta(minutes=1))
    m.add("Check backup status.", stream="review", at=t + timedelta(minutes=2))
    decision = m.search(stream="review")[0]
    assert decision.text == "Backup failure found."
    assert [s.ref for s in m.trace(decision)[1:]] == [report]
    m.update(report, text="Backup completed.")
    revised = m.search(stream="review")[0]
    assert revised.text == "No failure found."
    assert revised.basis == ()
```

Omit `citations` to link all hints read during that invocation. Supply a tuple of their `.link` values to select supporting evidence, or `()` for none. A link the processor never read raises `ValueError` and rolls back the write. Each finding retains its own direct source. The full set of reads still governs permissions, lookback and recomputation even if a finding cites only one hint.

## Score visible passages at query time

Use `Memory(similarity=compare)` to score how closely each passage matches the query. This example uses character similarity to find `database` when the query is misspelled as `databse`. The topic filter removes a draft containing the exact typo before the callback runs.

```python
from difflib import SequenceMatcher
from timem import Memory

def compare(query, passages):
    assert set(passages) == {"database", "backup"}
    return [SequenceMatcher(None, query, text).ratio() for text in passages]

with Memory(similarity=compare) as m:
    target = m.add("database", topic="keywords")
    m.add("backup", topic="keywords")
    m.add("databse", topic="drafts")
    story = m.recall("databse", topic="keywords", limit=1)
    assert story.sources == (target,)
```

By default, `m.recall(question)` and `m.memories(question)` invoke the callback for nonblank queries with visible candidates. Pass `pipeline=RetrievalPipeline(recall="text")` to `m.recall` to skip similarity scoring for that read. Journal search stays lexical.

The callback receives the question and a tuple of candidate texts after user, stream, topic and time filters. Return one finite score per passage in order, with higher values indicating closer matches. Use `None` for a passage you cannot score. Keep scoring self-contained. Calling back into `Memory` from this function raises `RuntimeError`.

The callback can see more texts than the final `limit` allows. It scores a bounded candidate set, so it cannot recover a passage outside that set. If the function sends text to a service, that service receives both the question and candidate passages. Choose a provider allowed to see this data. The SDK never calls this function during ingestion, replay or `ctx.recall()`. For an example with a local encoder, see [the BGE guide](bge.md).

## Change a policy

Pass the same stream definitions whenever you reopen a user's database. TiMem checks a signature of the configuration. The callable itself is never serialized or hashed. Bump `Stream.version` when your processor changes. A [recognizer](media.md) has its own version for caching. Reopen with `Memory(path, streams=updated_streams, rebuild=True)` to replace that user's projections and dependencies atomically. Other handles with a different signature will reject further operations. Rebuilding reinterprets old evidence, including historical snapshots, under the new rules.
