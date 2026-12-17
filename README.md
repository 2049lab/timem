# timem

Temporal memory for Python. Keep a history of what happened, what you knew at the time, and which evidence changed your mind.

[中文上手](docs/zh.md) · [Architecture](docs/architecture.md) · [Writing a processor](docs/processors.md) · [Examples](examples)

```python
from timem import Memory

m = Memory()                         # or Memory("journal.db", user="reader")
ref = m.add("Built a paper lantern.", topic="walk", source="draft")
print(m.search("lantern")[0].text)
print(m.recall("walk").overview)
print(m.timeline()[0].segments[0].ref)
m.close()
```

Python 3.9+ with SQLite and its JSON functions. No runtime dependencies, API keys or services. Install from this repository.

```sh
python -m pip install git+https://github.com/2049lab/timem.git
```

## One story, several streams

A design chat, a sketch and a bench test can all belong to one project. Two messages in the same chat can be about different things. Give related inputs the same `topic`, or have a processor assign it.

```python
from timem import Memory

with Memory() as m:
    m.add(stream="chat", topic="walk", data={"messages": [
        {"text": "Can we keep the path lit in a breeze?"},
        {"text": "Built a tall lantern."},
        {"text": "Feedback: it fell over."},
        {"text": "Instead use a wide base."},
        {"text": "Bring tea.", "topic": "picnic"},
        {"text": "Who can test it?"},
    ]})
    m.add(stream="image", uri="file:prototype.jpg", topic="walk")
    story = m.recall("walk")
    for episode in story.episodes:
        for segment in episode.segments:
            print(segment.status, segment.text)
            for point in segment.points:
                print(point.stage, point.locator, point.text)
            original = m.get(segment.ref)
```

The chat yields a trigger, action, feedback, turn and open question with turn indices. Tea stays in `picnic`. The image stays `pending` until you provide a caption or a recognizer. The built-ins use structure and literal cues. They never open the URI.

## Ask for context inside a processor

A processor can look back when a decision calls for it. Here a passed test can change a rehearsal plan. The lookup also works if the test arrives **after** the review.

```python
from datetime import timedelta
from timem import Finding, Memory, Stream

def review(event, ctx):
    tests = ctx.history("bench", topic=event.topic, limit=1)
    if tests and tests[0].text == "passed":
        return Finding("Schedule a rehearsal.")
    return Finding("Wait for a passing test.")

streams = [
    Stream("bench", "activity"),
    Stream("review", processor=review, read=("bench",), lookback=timedelta(hours=2)),
]
with Memory(streams=streams) as m:
    m.add("Check readiness", stream="review", topic="walk",
          at="2024-04-03T12:00:00Z", observed_at="2024-04-03T12:00:00Z")
    report = m.add("passed", stream="bench", topic="walk", source="run-1",
                   at="2024-04-03T11:30:00Z", observed_at="2024-04-03T14:00:00Z")
    then = m.recall("walk", as_of="2024-04-03T13:00:00Z")
    assert "Wait" in then.overview
    decision = m.search(stream="review")[0]
    assert decision.text == "Schedule a rehearsal."
    assert m.trace(decision)[1].ref == report

    corrected = m.update(report, text="failed")
    assert "Wait" in m.search(stream="review")[0].text
    m.delete(corrected)
    assert not m.search(stream="review")[0].basis
```

Each read has a time window, an allowed set of streams and a shared result budget. History ends strictly before the current input starts. timem remembers even an empty lookup and replays affected processors when relevant evidence arrives, moves, changes or disappears.

## Reading and writing

| Call | Behavior |
| --- | --- |
| `add(text, stream=..., source=..., at=..., end=..., observed_at=...)` | Returns a versioned `Ref`. A stable source makes equal retries idempotent within a user and stream. |
| `update(ref, **changes)` / `delete(ref)` | Require the current ref. Return a new revision for a change. Stale writes raise `Conflict`. |
| `get(ref)` / `versions(ref)` | Resolve an exact original or inspect its journal, including retired versions. Deletion is a tombstone. |
| `search("text", stream=..., topic=...)` | Literal case-insensitive matches in segment text, topics and points, newest first. |
| `timeline(gap=...)` | Group by topic and time, oldest episode first. Untagged sources stay separate. Default gap is two hours. |
| `recall("walk")` | Exact topic across streams and episodes. Inspect `.overview`, `.sources` and `.truncated`. |
| `trace(segment)` | Follow the processor's actual reads breadth-first, starting with the segment. |

All reads accept `as_of` for a knowledge snapshot. Use offset-aware datetimes or ISO timestamps. `start` and `end` on search, timeline and recall select overlapping events in that snapshot. `limit` bounds returned segments before grouping. See [time semantics and costs](docs/architecture.md).

## Run the examples

```sh
git clone https://github.com/2049lab/timem.git
cd timem
python -m pip install .
python examples/story.py
python examples/imu.py
python examples/sleep.py
python examples/photos.py
```

| Example | What changes the result |
| --- | --- |
| [Project story](examples/story.py) | A chat requirement gates a second lookup. A late report and its correction change a review. |
| [IMU](examples/imu.py) | A synthetic three-axis signal looks step-like until a boarding record supplies context. |
| [Sleep log](examples/sleep.py) | A late bedtime pairs with a wake entry across midnight. A correction shortens the interval. |
| [Photo sequence](examples/photos.py) | Album and time separate bursts. A missing caption becomes searchable after a revision. |

## Scope

timem is a local, synchronous library. Topics are explicit, matching is literal, and an episode is a time grouping. A history link records what was read, without asserting causality. Supply your own OCR, ASR, vision or language model when needed. Use trusted processors and protect the SQLite file. User scoping does not authenticate callers. Historical queries can replay processors. See [extension guidance](docs/processors.md) before connecting external services.

For development, install `pytest`, `build` and `ruff`, then run `python -m pytest`, `ruff check src tests examples` and `python -m build`.

[MIT](LICENSE)
