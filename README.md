<p align="center">
  <img src="https://raw.githubusercontent.com/2049lab/timem/main/docs/media/header.png" alt="TiMem — Temporal memory for Python" width="100%">
</p>

<p align="center">
  <a href="https://github.com/2049lab/timem/actions/workflows/ci.yml"><img src="https://github.com/2049lab/timem/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/2049lab/timem/releases"><img src="https://img.shields.io/github/v/release/2049lab/timem?color=4568a8" alt="Latest GitHub release"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-476b92" alt="Python 3.9 or later">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-32766e" alt="MIT license"></a>
</p>

<p align="center">
  <a href="docs/zh.md">中文上手</a> &nbsp;·&nbsp;
  <a href="https://github.com/2049lab/timem/blob/main/docs/media/timem.mp4">Watch in 40s</a> &nbsp;·&nbsp;
  <a href="examples">Examples</a> &nbsp;·&nbsp;
  <a href="docs/benchmarks.md">Benchmarks</a> &nbsp;·&nbsp;
  <a href="docs/integrations.md">App integration</a> &nbsp;·&nbsp;
  <a href="docs/architecture.md">Architecture</a>
</p>

**What happened at noon? What did you know at noon?** A late report can give those questions different answers.

TiMem is a local Python SDK for keeping both histories. Bring chat, photos, recordings and sensor readings into one timeline. Follow a decision back to the exact turn, file or revision that informed it. Runs on SQLite with **zero runtime dependencies**.

## Try it

Install the `timem-core` wheel from [GitHub Releases](https://github.com/2049lab/timem/releases/tag/v0.2.0) in a fresh Python environment.

```sh
python -m pip install https://github.com/2049lab/timem/releases/download/v0.2.0/timem_core-0.2.0-py3-none-any.whl
```

```python
from timem import Memory

with Memory() as m:
    m.add("Wind test passed", topic="walk",
          at="2024-04-03T11:30:00Z", observed_at="2024-04-03T14:00:00Z")

    assert m.search("wind", as_of="2024-04-03T13:00:00Z") == []
    print(m.recall("walk").overview)
    # 2024-04-03T11:30:00+00:00  Wind test passed
```

Use `Memory("journal.db", user="reader")` to persist a journal. Python 3.9+ and SQLite with JSON functions are required. The [PyPI package named timem](https://pypi.org/project/timem/) is an unrelated profiler that uses the same import. [Other installation options](docs/releasing.md)

## A report arrives two hours late

The crew wants to rehearse. At noon there is no wind test on file. At 14:00 a report comes in for a test performed at 11:30. TiMem updates the review while keeping the earlier answer available.

<p align="center">
  <a href="https://github.com/2049lab/timem/blob/main/docs/media/timem.mp4">
    <img src="https://raw.githubusercontent.com/2049lab/timem/main/docs/media/replay.gif" alt="A late wind test changes the review from Wait to Rehearse. Rewinding to 13:00 restores Wait." width="100%">
  </a>
  <br>
  <a href="https://github.com/2049lab/timem/releases/download/v0.2.0/timem.mp4">Download the 40-second film</a> · <a href="https://github.com/2049lab/timem/tree/main/tools/film">Render it from Python</a>
</p>

A processor can consult earlier segments **at the point where it needs them**. It can read its own stream, selected streams, or all streams permitted by its policy. A query that returns nothing still matters. TiMem remembers the window it checked.

```python
from datetime import timedelta
from timem import Finding, Memory, Stream

def review(event, ctx):
    reports = ctx.history("bench", topic=event.topic, limit=1)
    if not reports:
        return Finding("Wait")
    return Finding("Rehearse" if reports[0].text == "Passed" else "Retest")

streams = [
    Stream("bench", "activity"),
    Stream("review", processor=review, read=("bench",), lookback=timedelta(hours=2)),
]

with Memory(streams=streams) as m:
    m.add("Ready?", stream="review", topic="walk",
          at="2024-04-03T12:00:00Z", observed_at="2024-04-03T12:00:00Z")
    assert m.search(stream="review")[0].text == "Wait"

    report = m.add("Passed", stream="bench", topic="walk", source="run-1",
                   at="2024-04-03T11:30:00Z", observed_at="2024-04-03T14:00:00Z")
    decision = m.search(stream="review")[0]
    assert decision.text == "Rehearse"
    assert m.trace(decision)[1].ref == report

    corrected = m.update(report, text="Failed")
    assert m.search(stream="review")[0].text == "Retest"
    m.delete(corrected)
    assert m.search(stream="review")[0].text == "Wait"
```

History is read-only, scoped to one user and strictly earlier than the current event. An invocation shares one budget across its reads. Late arrivals, corrections and deletions trigger a replay of affected processors in time order. [How replay works](docs/architecture.md)

## From a story to a single turn

A source can cover more than one topic. A topic can span many sources and days. TiMem uses the topic and a time gap to group related segments into episodes. Each point inside a segment keeps its original location.

```python
from timem import Memory

with Memory() as m:
    m.add(stream="chat", topic="walk", at="2024-04-03T09:00:00Z", data={"messages": [
        "Can we keep the path lit in a breeze?",
        "Built a tall lantern.",
        "Feedback: it fell over.",
        "Instead use a wide base.",
        {"text": "Bring tea.", "topic": "picnic"},
        "Who can test it?",
    ]})
    m.add(stream="image", topic="walk", at="2024-04-03T09:10:00Z", uri="file:prototype.jpg")
    episode = m.recall("walk").episodes[0]
    chat, photo = episode.segments
    assert chat.points[-1].locator == "$.messages[5]"
    assert photo.status == "pending"
    assert m.get(photo.ref).uri == "file:prototype.jpg"
```

The conversation yields a trigger, action, feedback, turn and open question. Tea stays in the picnic topic. A photo without a description stays pending. The built-ins use structure and literal cues. Add your own rules or connect a recognizer through a [stream processor](docs/processors.md).

| Start with | What you can build |
| --- | --- |
| [Project history](examples/story.py) | Trace a review through team chat, an AI session, drawings and a corrected report. |
| [Motion sensors](examples/imu.py) | Use a boarding record to reconsider what looks like walking in three-axis acceleration data. |
| [Overnight sleep log](examples/sleep.py) | Pair two manual entries across midnight, even when the wake entry arrives first. |
| [Photo bursts](examples/photos.py) | Separate overlapping albums and add a caption to an unprocessed frame. |
| [App connector](examples/connector.py) | Import pages atomically, retry old pages safely and pass JSON evidence to a [Swift reader](examples/Trace.swift). |

## How well does it handle time?

On [Agent Memory Benchmark v1](https://github.com/memvara/memvara/tree/a92d2f8a1e056ec845a7a768844ab99ddba836cd/benchmarks/agent_memory), **TiMem with a structured adapter scored 95/100** under strict matching. No model was used. All 262 observations were synthetic and 83 questions supplied both a subject and a predicate.

| Historical state and changes | Knowledge time | Provenance | Open retrieval |
| :---: | :---: | :---: | :---: |
| **47/47** | **7/7** | **11/11** | **9/14** |

Multi-hop retrieval remains weak at **2/6**. These are development results on a public dataset. Our separate offline replay check passed 512 live and 512 historical assertions covering both answers and evidence paths. [Baselines, limitations and reproduction commands](docs/benchmarks.md)

## API at a glance

| Call | Behavior |
| --- | --- |
| `m.add(..., stream=..., source=...)` | Return a versioned reference. Retry the same content with a stable source. |
| `m.ingest(page)` | Commit a page of versioned changes atomically, including explicit tombstones. |
| `m.update(ref, **changes)` · `m.delete(ref)` | Revise the current version. Stale writes raise `Conflict`. |
| `m.search("wind")` | Find literal, case-insensitive matches in topics, summaries and points. |
| `m.timeline(gap=...)` | Group the most recent matching segments into chronological episodes. |
| `m.recall("walk")` | Read an exact topic across streams. Inspect `.overview`, `.sources` and `.truncated`. |
| `m.trace(segment)` | Follow the segments the processor read, starting at the result. |
| `m.get(ref)` · `m.versions(ref)` | Resolve an exact original or inspect its revision history. |
| `to_json(result)` | Serialize a story, timeline, trace or original for a host app. |

All reads accept `as_of`. Use offset-aware timestamps. Filters `start` and `end` select overlapping events within that snapshot.

## Before connecting an app

- Use a trusted processor and protect the database. The host app controls authorization. A deletion keeps the previous revisions in the journal.
- Historical reads can replay visible inputs with the current processor code. Store expensive recognition results as timestamped revisions.
- Use the [integration guide](docs/integrations.md) for ordered feeds and JSON output. The [architecture guide](docs/architecture.md) covers limits, transaction boundaries and replay costs.

## Development

```sh
git clone https://github.com/2049lab/timem.git
cd timem
python -m pip install . pytest ruff build
python -m pytest -q
python examples/story.py
python benchmarks/replay.py
```

[MIT license](LICENSE)
