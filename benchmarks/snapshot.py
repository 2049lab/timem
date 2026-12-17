"""An offline comparison of one indexed historical read on 0.2 and 0.3."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from statistics import median
from time import perf_counter

from timem import Change, Finding, Memory, Stream


def run():
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    calls = 0

    def project(event, ctx):
        nonlocal calls
        calls += 1
        return Finding(event.text)

    def row(i):
        at = start + timedelta(seconds=i)
        return Change(
            "log",
            str(i),
            revision=1,
            at=at,
            observed_at=at,
            topic="crossing" if i == 37 else "routine",
            text="Gate four" if i == 37 else f"Entry {i}",
        )

    counts, elapsed = [], []
    correct = True
    with Memory(streams=[Stream("log", processor=project)]) as m:
        refs = m.ingest(row(i) for i in range(10_000))
        cutoff = start + timedelta(seconds=10_000)
        m.update(refs[37], text="Gate nine", observed_at=cutoff + timedelta(seconds=1))

        for _ in range(5):
            calls = 0
            before = perf_counter()
            matches = m.search(topic="crossing", as_of=cutoff, limit=1)
            elapsed.append(1000 * (perf_counter() - before))
            counts.append(calls)
            correct &= (
                len(matches) == 1
                and matches[0].ref == refs[37]
                and matches[0].text == "Gate four"
            )

    return {
        "processor_calls": counts,
        "median_read_ms": round(median(elapsed), 3),
        "correct": correct,
    }


if __name__ == "__main__":
    report = run()
    print(json.dumps(report))
    if not report["correct"]:
        raise SystemExit(1)
