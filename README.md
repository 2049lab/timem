<p align="center">
  <img src="https://raw.githubusercontent.com/2049lab/timem/main/docs/media/header.png" alt="TiMem — Temporal memory for Python" width="100%">
</p>

<p align="center">
  <a href="https://github.com/2049lab/timem/actions/workflows/ci.yml"><img src="https://github.com/2049lab/timem/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://pypi.org/project/timem-core/"><img src="https://img.shields.io/pypi/v/timem-core?color=4568a8" alt="Latest PyPI release"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-476b92" alt="Python 3.9 or later">
  <a href="https://github.com/2049lab/timem/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-32766e" alt="MIT license"></a>
</p>

<p align="center">
  <a href="https://github.com/2049lab/timem/blob/main/docs/zh.md">中文上手</a> &nbsp;·&nbsp;
  <a href="https://github.com/2049lab/timem/blob/main/docs/media/timem.mp4">Watch in 40s</a> &nbsp;·&nbsp;
  <a href="https://github.com/2049lab/timem/tree/main/examples">Examples</a> &nbsp;·&nbsp;
  <a href="https://github.com/2049lab/timem/blob/main/docs/public.md">Benchmarks</a> &nbsp;·&nbsp;
  <a href="https://github.com/2049lab/timem/blob/main/docs/integrations.md">App integration</a> &nbsp;·&nbsp;
  <a href="https://github.com/2049lab/timem/blob/main/docs/architecture.md">Architecture</a>
</p>

**Remember the reason, even after the name changes.**

TiMem is a local memory SDK for Python. Give it messages, notes or events. Ask a question and get a short timeline with links to the original evidence. Corrections change what you see today. You can still ask what was known yesterday.

**SQLite · zero runtime dependencies · no API key · no topic labels required**

## Try it

```sh
pip install timem-core
```

```python
from timem import Memory

with Memory() as m:
    m.add("Permit RX17 was denied because the ramp was too steep.")
    m.add([{"role": "user", "content": "QX31 replaces RX17."}])
    m.add("Kestrel applied with QX31.")

    story = m.recall("What happened with Kestrel?")
    print(story.overview)
    assert "too steep" in m.get(story.sources[0]).text
```

Only the last note says *Kestrel*. The conversation connects two permit numbers. Follow them back and the original problem comes into view.

```text
Permit RX17 was denied because the ramp was too steep.
user: QX31 replaces RX17.
Kestrel applied with QX31.
```

The overview adds timestamps. `budget=500` caps its length without discarding source references. [Run the full example](https://github.com/2049lab/timem/blob/main/examples/untagged.py) to see a correction change the chain.

Use `Memory("journal.db", user="reader")` for a persistent, user-bound journal. A shared `Memory()` also accepts `user_id=` on each call. The host authenticates users. Python 3.9+ and SQLite with JSON functions are required. Install [timem-core](https://pypi.org/project/timem-core/) in a fresh environment because the unrelated [timem profiler](https://pypi.org/project/timem/) uses the same import. [Installation guide](https://github.com/2049lab/timem/blob/main/docs/releasing.md)

## How recall works

- **Keep the original.** A stream processor turns a source into searchable segments. A segment can point to an exact message, frame or timecode. An unrecognized attachment stays pending.
- **Compress at read time.** For frequent cues, keep recent detail, the oldest match and samples at progressively wider intervals. Older passages get fewer characters. Ask a more specific question to reopen details from the same originals.
- **Follow a lead.** A question can bring back its reply. A permit number can lead to an earlier document. TiMem follows shared cues or processor citations for at most two steps. Every lookup uses the same user and time filters. A shared phrase suggests a possible connection. Only recorded processor reads appear in `trace`.

The default engine ranks words and character pairs with BM25 and extracts passages. A host can add a [local similarity scorer](https://github.com/2049lab/timem/blob/main/docs/bge.md) once when opening the journal. Retrieval can miss paraphrases, confuse namesakes or find related evidence that doesn't answer a question. It generates no facts. [How the index works](https://github.com/2049lab/timem/blob/main/docs/architecture.md) · [Connect a recognizer or model](https://github.com/2049lab/timem/blob/main/docs/processors.md)

## A report arrives two hours late

The crew wants to rehearse. At noon there is no wind test on file. At 14:00 a report comes in for a test performed at 11:30. TiMem updates the review while keeping the earlier answer available.

<p align="center">
  <a href="https://github.com/2049lab/timem/blob/main/docs/media/timem.mp4">
    <img src="https://raw.githubusercontent.com/2049lab/timem/main/docs/media/replay.gif" alt="A late wind test changes the review from Wait to Rehearse. Rewinding to 13:00 restores Wait." width="100%">
  </a>
  <br>
  <a href="https://github.com/2049lab/timem/releases/download/v0.4.0/timem.mp4">Download the 40-second film</a> · <a href="https://github.com/2049lab/timem/tree/main/tools/film">Render it from Python</a>
</p>

A stream can look back while interpreting an event. This review checks the previous two hours for a wind report. Even an empty lookup creates a dependency, so a late report can change the decision.

```python
from datetime import timedelta
from timem import Finding, Memory, Stream

def review(event, ctx):
    hits = ctx.recall("wind test", streams="bench", limit=1)
    if not hits:
        return Finding("Wait")
    report = hits[0]
    verdict = "Rehearse" if report.text == "Wind test passed" else "Retest"
    return Finding(verdict, citations=(report.link,))

streams = [
    Stream("bench", "activity"),
    Stream("review", processor=review, read=("bench",), lookback=timedelta(hours=2)),
]
with Memory(streams=streams) as m:
    m.add("Ready?", stream="review",
          at="2024-04-03T12:00:00Z", observed_at="2024-04-03T12:00:00Z")
    report = m.add("Wind test passed", stream="bench", source="run-1",
                   at="2024-04-03T11:30:00Z", observed_at="2024-04-03T14:00:00Z")

    assert m.search(stream="review", as_of="2024-04-03T13:00:00Z")[0].text == "Wait"
    decision = m.search(stream="review")[0]
    assert decision.text == "Rehearse"
    assert m.trace(decision)[1].ref == report

    corrected = m.update(report, text="Wind test failed")
    assert m.search(stream="review")[0].text == "Retest"
    m.delete(corrected)
    assert m.search(stream="review")[0].text == "Wait"
```

Use `ctx.history()` for chronological reads and `ctx.recall()` for ranked reads. Both share one time window, allowlist and hint budget. Only events ending **before** the current input starts can contribute. [Read policies and examples](https://github.com/2049lab/timem/blob/main/docs/processors.md)

## From a story to a single turn

```python
from timem import Memory

with Memory() as m:
    m.add([
        {"role": "user", "content": "How do we keep the path lit in a breeze?"},
        {"role": "assistant", "content": "Built a tall lantern."},
        {"role": "assistant", "content": "Feedback: it fell over."},
        {"role": "assistant", "content": "Instead use a wide base."},
        {"role": "assistant", "content": "Who can test it?"},
        {"role": "user", "content": "Bring tea."},
    ])
    chat = m.search("lantern")[0]
    assert [p.stage for p in chat.points] == ["trigger", "action", "feedback", "turn", "open"]
    assert chat.points[-1].locator == "$.messages[4].content"
    assert m.search("tea")[0].part != chat.part
```

These stages come from message boundaries, punctuation and prefix rules. You can replace the rules, supply a custom processor or leave ambiguous stages as `unknown`.

| Start with | What you can build |
| --- | --- |
| [No tags](https://github.com/2049lab/timem/blob/main/examples/untagged.py) | Follow a renamed permit through six months of conversation, then correct the link. |
| [Project history](https://github.com/2049lab/timem/blob/main/examples/story.py) | Trace a review through team chat, an AI session, drawings and a corrected report. |
| [Motion sensors](https://github.com/2049lab/timem/blob/main/examples/imu.py) | Use a boarding record to reconsider what looks like walking in three-axis acceleration data. |
| [Overnight sleep log](https://github.com/2049lab/timem/blob/main/examples/sleep.py) | Pair two manual entries across midnight, even when the wake entry arrives first. |
| [Photo bursts](https://github.com/2049lab/timem/blob/main/examples/photos.py) | Separate overlapping albums and add a caption to an unprocessed frame. |
| [App connector](https://github.com/2049lab/timem/blob/main/examples/connector.py) | Import pages atomically, retry old pages safely and pass JSON evidence to a [Swift reader](https://github.com/2049lab/timem/blob/main/examples/Trace.swift). |

## How often does it find all the evidence?

**ALL@10** counts a question only when the ten selected sources include **every** annotated source. These runs cover all eligible questions. They score retrieval, before any answer is written.

| Evidence unit | Questions | 0.3.0 | 0.4.0 | 0.4.0 + local BGE |
| --- | ---: | ---: | ---: | ---: |
| LongMemEval-S · session, both speakers | 470 | 83.83% | **92.13%** | 95.32% |
| LoCoMo · session | 1,536 | 81.90% | **85.87%** | 87.11% |
| LoCoMo · individual turn | 1,535 | 52.64% | **60.72%** | 64.50% |

A whole conversation is easier to find than the precise line that matters. Wider retrieval can also add noise. On [17 everyday questions](https://github.com/2049lab/timem/blob/main/docs/benchmarks.md), the new default found the same 16 of 20 targets and returned one extra unrelated source.

[Reproduce the runs, including held-out results](https://github.com/2049lab/timem/blob/main/docs/public.md) · [Test corrections and time travel](https://github.com/2049lab/timem/blob/main/docs/benchmarks.md) · [Inspect a 10,000-event replay](https://github.com/2049lab/timem/blob/main/docs/snapshots.md)

## API at a glance

| Call | Behavior |
| --- | --- |
| `m.add(text_or_messages, source=...)` | Return a versioned reference. A stable source makes retries idempotent. |
| `m.ingest(page)` | Commit a page of versioned changes atomically, including tombstones. |
| `m.update(ref, **changes)` · `m.delete(ref)` | Revise the current version. Stale writes raise `Conflict`. |
| `m.search("wind")` | Prefer literal matches. Multi-term questions can fall back to ranked direct hits. Use `literal=True` to require the substring. |
| `m.timeline(gap=...)` | Group nearby segments by shared evidence or content. Explicit topics still work. |
| `m.recall(query, budget=...)` | Read an overview with episodes and sources. Omit the query for recent history and older landmarks. |
| `m.trace(segment)` | Follow processor citations starting at the result. |
| `m.get(ref)` · `m.versions(ref)` | Open an exact original or inspect its revisions. |
| `to_json(result)` | Serialize a story, timeline, trace or original for a host app. |

All reads accept `as_of`. Supply timezone-aware timestamps. `start` and `end` filter overlapping events in that snapshot. For an exact topic filter, pass `topic=`. A positional question always searches across the allowed records. [Upgrading from 0.3](https://github.com/2049lab/timem/blob/main/docs/releasing.md#upgrading-from-03)

## Before connecting an app

The journal lives in a local, unencrypted SQLite database. Deletion keeps earlier revisions. Only run trusted processors. Most historical reads reuse saved segments, while backdated observations and policy changes can require replay with the current code. Store expensive recognition outputs as timestamped revisions.

[App integration](https://github.com/2049lab/timem/blob/main/docs/integrations.md) · [Architecture](https://github.com/2049lab/timem/blob/main/docs/architecture.md) · [Contributing and releases](https://github.com/2049lab/timem/blob/main/docs/releasing.md)

## Development

```sh
git clone https://github.com/2049lab/timem.git
cd timem
python -m pip install . pytest ruff build
python -m pytest -q
python examples/untagged.py
python benchmarks/untagged.py
```

[MIT license](https://github.com/2049lab/timem/blob/main/LICENSE)
