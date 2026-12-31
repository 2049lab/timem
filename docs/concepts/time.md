---
description: Use event windows and historical snapshots to distinguish a late arrival from a correction or a logical deletion.
---

# Event time and observation time

The RX17 check ran at 09:00. Its report arrived at 11:00 and was corrected at noon. To find the morning's checks, filter by **event time**. To reproduce what the journal showed at 11:00, set **`as_of`**.

<ModelDiagram mode="time" />

## Record both clocks

| Field | Meaning | Default in `add()` |
| --- | --- | --- |
| `at` | When the event began | `observed_at` |
| `end` | When the event finished | `at` |
| `observed_at` | When this revision became known | Current time |

For [feed imports](../guides/production.md), each non-deletion `Change` requires an explicit `at`. Use a timezone-aware `datetime` or an ISO timestamp with an explicit offset. TiMem returns UTC times. When importing history, setting `observed_at` to the original event time makes the input appear known then. Only do this if that is the history you want to reproduce.

## Replay a correction

A **late arrival** adds a previously missing source with an earlier event time. A **correction** updates the same source. Observation times for the same source can stay equal or increase. If they tie, the higher version wins.

After all three writes, this example reads four snapshots using [timem-core 0.9.0](../start/quickstart.md). All hours are UTC.

```python
from timem import Memory

def hour(h):
    return f"2025-01-07T{h:02d}:00:00Z"

with Memory() as m:
    v1 = m.add("RX17 passed", source="run-17",
               at=hour(9), observed_at=hour(11))
    v2 = m.update(v1, text="RX17 failed", observed_at=hour(12))
    v3 = m.delete(v2, observed_at=hour(13))

    assert not m.search("RX17", as_of=hour(10))
    assert m.search("RX17", as_of=hour(11))[0].ref == v1
    assert m.search("RX17", as_of=hour(12), end=hour(9))[0].ref == v2
    assert not m.search("RX17", as_of=hour(13))

    assert m.get(v1, as_of=hour(13)).text == "RX17 passed"
    assert [e.ref for e in m.versions(v1, as_of=hour(13))] == [v1, v2, v3]
```

The noon read includes the corrected result because the event still ends at 09:00. At 13:00 the deletion hides the source from ordinary reads. `delete()` appends a tombstone and retains the earlier data, including any stored bytes. For audits, `get()` opens an exact revision and `versions()` lists revisions that meet both time cutoffs.

## How a snapshot is selected

For each source, TiMem selects the highest version observed by `as_of` (default now). It then excludes deleted versions and events that end after the cutoff. If a correction moves the event beyond the cutoff, the source disappears from that snapshot. The previous version stays out of the result.

A recording becomes visible as a whole. If it ends at 09:05, a snapshot taken at 09:02 still hides the turn at 09:01. Use separate sources for observations that need to become visible independently.

## Filter the visible intervals

On `search()`, `recall()` and `timeline()`, `start` and `end` select visible segments by **inclusive overlap**. A segment qualifies when its interval ends at or after `start` and begins at or before `end`. Either bound can be omitted. If two clips meet at 09:01, setting both bounds to that instant matches both clips.

`Segment.at` and `Segment.end` describe the whole source. `Segment.interval` can narrow that range using offsets such as transcript timecodes. If offsets fall outside the source duration, TiMem keeps the source interval and preserves the locator. Set the source end to cover its final sample.

See [how to verify evidence at the same cutoff](retrieval.md) and [how historical reads work](../snapshots.md).
