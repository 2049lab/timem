---
description: Replay a delayed latency report in TiMem, query snapshots before and after a correction, and verify the exact source revisions.
---

# Quickstart

The report for a gateway’s 12:00 UTC measurement arrived at 12:05. At 14:00 the monitoring system corrected the p95 latency from 920 ms to 92 ms. Which value was visible one second before the correction?

In five minutes you’ll replay three snapshots and check the original report behind each result. The example runs in memory with no model or API key.

## Install TiMem

On macOS or Linux, use Python 3.9 or later. For Windows, see [Installation](install.md).

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install timem-core==0.9.0
```

## Replay the correction

Save this as `replay.py`. Both versions describe the same measurement, so `update` takes the reference returned by `add` and keeps the original `at`. A new measurement would get its own `source`.

```python
from timem import Memory

with Memory() as m:
    first = m.add(
        "Gateway p95 latency: 920 ms",
        source="gateway-p95-1200",
        at="2026-05-07T12:00:00Z",
        observed_at="2026-05-07T12:05:00Z",
    )
    m.update(
        first,
        text="Gateway p95 latency: 92 ms",
        observed_at="2026-05-07T14:00:00Z",
    )

    for utc in ("12:04:59Z", "13:59:59Z", "14:00:00Z"):
        cutoff = f"2026-05-07T{utc}"
        hits = m.search("latency", as_of=cutoff)
        if not hits:
            print(utc, "no report")
            continue
        original = m.get(hits[0].ref, as_of=cutoff)
        print(utc, f"v{original.ref.version}", original.text)
```

```sh
python replay.py
```

```text
12:04:59Z no report
13:59:59Z v1 Gateway p95 latency: 920 ms
14:00:00Z v2 Gateway p95 latency: 92 ms
```

## Check the result

The first column is the query cutoff. The version and text come from `get`, which opens the exact revision identified by the search hit. Pass the same `as_of` to both calls.

| Parameter | What it controls |
| --- | --- |
| `at` | When the event happened. Both versions refer to noon. |
| `observed_at` | When this version became known. The report was unavailable until 12:05. The correction arrived at 14:00. |
| `as_of` | What the reader could see **up to and including** this instant. One second changes the result from v1 to v2. |

To filter by **event time**, change the calls to `m.search("latency", end=cutoff)` and `m.get(hits[0].ref)`. All three queries return v2. Omitting `as_of` selects the current snapshot, and the noon measurement falls before all three `end` values.

For events with a duration, see [Event time and observation time](../concepts/time.md). To inspect all versions of a source, use [`versions`](../reference/reading.md#get-versions-and-content).
