# Find the moment inside a recording

A camera sees a pattern flip. A voltage rises. Which line in the operator log
was recorded at the same time?

[Run this synthetic optics experiment](../examples/sequence.py) with Python alone.

```sh
PYTHONPATH=src python examples/sequence.py
```

```text
$.chunks[1] @ 1s–2s
  Jules: Rotate the prism.  [$.chunks[1].text @ 1s–2s]
  Frames 0 → 1, visual change 1.000  [$.changes[0] @ 1s]
  Signal mean rise 1 → 4 V  [$.motion.windows[0:2] @ 1s]
  narrow beam  [$.annotations[0] @ 1.5s]
```

The words and the beam label come from the log. The frame difference and
voltage change come from numbers. Co-occurrence alone cannot establish
who rotated the prism or what caused the voltage to rise.

## Give one event a shared clock

Use seconds relative to the same origin in every track. A timed turn becomes
an independently searchable segment. Its spoken words keep their speaker
or role. The following points locate observations made during that turn.

```python
from datetime import datetime, timedelta, timezone
from timem import Memory

start = datetime(2025, 2, 23, 9, tzinfo=timezone.utc)
finish = start + timedelta(seconds=2)
with Memory() as m:
    ref = m.add(stream="video", at=start, end=finish, observed_at=finish, data={
        "subtitles": [
            {"start": 0, "end": 1, "speaker": "Ivy", "text": "Hold steady."},
            {"start": 1, "end": 2, "speaker": "Jules", "text": "Rotate."},
        ],
        "observations": [{"seconds": 1, "name": "supply", "value": 4, "unit": "V"}],
    })
    turn = m.search("rotate")[0]
    assert turn.ref == ref
    assert turn.text == "Jules: Rotate."
    assert turn.interval == (start + timedelta(seconds=1), finish)
    assert (turn.at, turn.end) == (start, finish)
    assert turn.points[1].locator == "$.observations[0].value @ 1s"
    assert len(m.search("steady")[0].points) == 1
    assert m.get(turn.ref).data["observations"][0]["value"] == 4
```

- Use `chunks`, `subtitles` or `segments` for timed words. A change belongs
  to a turn if its onset falls in `[start, end)`. With only `seconds` or
  `start`, the onset must match exactly. Overlapping turns can share evidence.
- A turn carries up to eight attachments in time order, with up to 160
  characters each. Open the cited revision with `m.get(turn.ref)` for full
  details. Ready observations, frame captions, OCR and unscoped annotations
  can be attached. Tentative and pending labels stay separate.
- `Segment.interval` is the absolute UTC pair for the evidence. The episode
  spans its selected evidence. `Segment.at` and `Segment.end` still describe
  the whole source. Query windows (`start` and `end`) select intersecting
  evidence intervals, including both endpoints.

## Locate a passage without releasing it early

A processor can return `Finding.span` as a pair of finite, nonnegative seconds
relative to the source start. Both offsets can be equal for a point. A locator
alone supplies no clock. Give the whole source an explicit end. With no span,
or a span beyond the declared duration, the interval falls back to the whole
source. A reversed span raises `ValueError`.

```python
from datetime import datetime, timedelta, timezone
from timem import Finding, Memory, Stream

def label(event, ctx):
    return Finding(event.data["cue"], locator="$.cue", span=(1.5, 2.0))

start = datetime(2025, 2, 23, 9, tzinfo=timezone.utc)
finish = start + timedelta(seconds=8)
with Memory(streams=[Stream("log", processor=label)]) as m:
    m.add(stream="log", at=start, end=finish, observed_at=start,
          data={"cue": "Bell"})
    assert not m.search("Bell", as_of=start + timedelta(seconds=3))
    cue = m.search("Bell", as_of=finish)[0]
    assert cue.interval == (start + timedelta(seconds=1.5), start + timedelta(seconds=2))
    assert not m.search("Bell", start=start + timedelta(seconds=3))
```

Even an early observation timestamp cannot release part of a longer recording.
`as_of` must cover the source end and the revision's observation time.
Processors reading history likewise need the earlier source to have finished
before the new input starts. For live access, split incoming material into
[separately timed sources](integrations.md).

## Pair separate tracks

Two streams can describe one recording. Assign the exact same stable `uri`
and independent source keys. In this example a frame falls inside a spoken
turn. A second frame lands exactly on its end.

```python
from datetime import datetime, timedelta, timezone
from timem import Memory

start = datetime(2025, 2, 23, 9, tzinfo=timezone.utc)

def t(seconds):
    return start + timedelta(seconds=seconds)

with Memory() as m:
    uri = "archive:optics/run-8"
    voice = m.add(stream="transcript", source="words", uri=uri,
                  at=t(0), end=t(10), observed_at=t(12),
                  data={"chunks": [{"start": 2, "end": 4, "text": "Rotate the prism."}]})
    frame = m.add(stream="image", source="frame-3", uri=uri, at=t(3),
                  observed_at=t(3), data={"caption": "A green beam."})
    later = m.add(stream="image", source="frame-4", uri=uri, at=t(4),
                  observed_at=t(4), data={"caption": "Blank wall."})
    assert not m.search("prism", as_of=t(11))
    result = m.recall("prism", as_of=t(12), limit=2)
    assert set(result.sources) == {voice, frame}
    paired, separate = m.timeline(as_of=t(12))
    assert {s.ref for s in paired.segments} == {voice, frame}
    assert separate.segments[0].ref == later
```

For this pairing the records must be ready, belong to one user and come from
different media streams (`image`, `video`, `audio` or `transcript`). Their topics
must agree, including two absent topics. A point belongs to a span when it
falls in `[start, end)`. In overlaps the earliest ending span wins, with the
later start breaking a tie. A timecode beyond a source's duration cannot
establish this pairing.

`timeline` can group these selected witnesses for display. With room for a
second segment, `recall` can look for a companion to its strongest hit under
the same filters. This can also find another continuous track covering the
middle of a turn. Synchronization by itself creates no processor citation
and leaves stored long-term membership unchanged. Use `m.memories()` to
inspect the underlying histories.

## What counts as a change?

| Track | Evidence |
| --- | --- |
| PCM WAV | A measured level region begins. Its previous level appears only for contiguous regions. |
| Frames | Adjacent grids, or RGB means when needed, differ. Supplied `changes` take precedence. A zero difference adds no change to a turn. |
| Signal | A threshold crossing or a difference between contiguous windows. Compare the mean first, then standard deviation and RMS when earlier statistics match. |
| Plain scalar samples | Adjacent rises and falls preserve order even when batch averages match. Sample indexes never stand in for seconds. |

Request `want=("motion", "changes")` for a video carrying both uniformly
sampled sensor data and frames. Existing [measurements](media.md) are reused.
For comparable frames without a saved difference, the processor can compare
the pair locally. Slice locators such as `[0:2]` include both source rows
0 and 1. Signal indexing keeps the first 256 threshold crossings and the
256 largest absolute differences in source order. The original arrays remain
available in the event. No label for a scene or activity is generated.
