# Teach a stream

A stream names one line of material with its own format, cadence and interpretation. Choose a built-in kind, add literal stage rules, or supply a callable. Different streams can share a kind.

```python
from timem import Memory, Stream

studio = Stream("studio", "chat", rules=(("We printed", "action"), ("It broke", "feedback")))
with Memory(streams=[studio]) as m:
    m.add(stream="studio", data={"messages": ["We printed a frame.", "It broke."]})
    assert m.search()[0].points[1].stage == "feedback"
```

## Built-in input shapes

Without an explicit definition the name acts as the kind. The default stream `notes` uses `text`. All inputs accept `text`, `uri`, `topic`, a JSON object in `data` and the event clocks.

| Kind | Structured input in `data` | Result |
| --- | --- | --- |
| `text` | Supply the top-level text argument | Verbatim text |
| `chat`, `ai` | `messages` array of strings or turns | One segment per topic with ordered points |
| `audio`, `transcript`, `video` | `chunks` array of turns with optional `seconds` | Points with timecodes |
| `audio` | `transcript` string | Supplied transcript |
| `image`, `video` | `caption` string | Supplied caption |
| `document` | `sections` array of strings or turns | Ordered section points |
| `sensor` | `samples` array of finite numbers and optional `unit` | Count, minimum, arithmetic mean and maximum |
| `activity`, `event` | `name` string | Supplied event name |
| Other or missing interpretation | Retain the URI and original payload | Pending segment |

Each turn has `text` or `content` and optional `speaker` or `role`, `topic` and `stage`. A turn inherits its topic from the event. Stages use explicit annotations first, then case-insensitive prefix rules in declaration order, then [built-in cues](../src/timem/processors.py) and question marks. Unmatched conversation turns are `unknown`. The preview includes the opening and latest point of each stage. Search covers all point texts. Locators beginning with `$.` refer to the original data fields, with `$.text` reserved for the top-level text. Custom locators can use a page, frame or offset convention of your choice.

For media, top-level text is treated as a supplied description. Pass only the URI and metadata when the contents have not been interpreted. Files stay where you put them. A reference alone cannot preserve the contents of a mutable external file.

## Write a processor

A callable receives an `Event` and a short-lived `Context`. Return one `Finding` or an iterable. An empty iterable preserves the input as pending. Use `ctx.default()` for the built-in output and `ctx.guide` for an optional instruction string. Only your code or model can interpret a guide.

```python
from dataclasses import replace
from timem import Memory, Stream

def index_pages(event, ctx):
    for segment in ctx.default():
        yield replace(segment, topic=event.data.get("collection", event.topic))

catalog = Stream("catalog", "document", processor=index_pages)
with Memory(streams=[catalog]) as m:
    m.add(stream="catalog", data={"collection": "prints", "sections": ["Ink", "Paper"]})
    assert len(m.recall("prints").sources) == 1
```

An adapter can also call a real local recognizer. This factory accepts a function taking a URI and a guide and returning recognized text. An empty result falls back to the built-in behavior.

```python
from timem import Finding, Stream

def camera(recognize):
    def read(event, ctx):
        if event.uri:
            text = recognize(event.uri, ctx.guide)
            if text:
                return Finding(text, locator="frame:0")
        return ctx.default()
    return Stream("camera", "image", processor=read, version="1",
                  guide="Transcribe visible labels. Leave unreadable words blank.")
```

Processors run on ingestion, dependent replay, explicit rebuild and some historical reads. For expensive or changing recognizers, prefer running recognition separately and writing back the result with `m.update(ref, data={**m.get(ref).data, "caption": text}, observed_at=...)`. Use the time the result became available. Keep untrusted URIs away from filesystem or network calls until you have validated them.

## Read only useful context

| Expression | Scope |
| --- | --- |
| `ctx.history()` | Earlier segments of this stream |
| `ctx.history("bench", limit=1)` | Latest eligible bench segment |
| `ctx.history(("crew", "bench"), topic=event.topic)` | Both streams, filtered by exact topic if supplied |
| `ctx.history("*", within=timedelta(minutes=5))` | All permitted streams in a narrower window |

Set `Stream(read=("crew", "bench"))` to permit those streams plus the stream itself. The default allows only itself. `read=("*",)` explicitly permits every stream for that user. A disallowed named stream raises `PermissionError`. All calls share at most eight lookups and a total of `Stream.limit` returned hints (default 8, maximum 64). Set the limit to zero to disable history. The lookback defaults to one day.

Hints are frozen and newest first. They carry a segment link, time bounds, topic, status and the first 512 characters of the segment text. They contain no original payload. Filter by status before relying on a hint. Only segments ending **before** this input starts are eligible. The earliest contributing event must begin inside the requested window. A reader must have access to every stream queried by an upstream processor, even if a query returned no matches. A prior all-stream query with unrestricted access therefore requires unrestricted access downstream.

Call history only when needed. In [the project example](../examples/story.py) a requirement found in chat triggers a second lookup for a test. In [the IMU example](../examples/imu.py) signal statistics decide whether a travel lookup is useful. A context expires when its processor returns.

## Change a policy

Pass the same stream definitions whenever you reopen a user's database. timem checks a signature of the configuration. The callable itself is never serialized or hashed. Bump `Stream.version` when your code or model changes. Reopen with `Memory(path, streams=updated_streams, rebuild=True)` to replace that user's projections and dependencies atomically. Other handles with a different signature will reject further operations. Rebuilding reinterprets old evidence, including historical snapshots, under the new rules.
