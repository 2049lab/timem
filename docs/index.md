---
description: Explore TiMem, a local temporal memory library for Python. Replay a corrected record and inspect what a query would have returned at each point in time.
---

# Temporal memory for Python

<p class="tm-lead">TiMem keeps the original evidence behind a memory. Ask what changed, or replay what was known at a specific time.</p>

<InstallBar />

## Replay a correction

The first report put gateway p95 latency at 920 ms. A correction arrived at 14:00 UTC. Select a stage to see the last value available before the next update.

<Replay />

## How it works

TiMem stores a sequence of revisions in SQLite. Each has two clocks. The measurement happened at noon. Its first value became known five minutes later. A query with `as_of` sees only the revisions known by that time.

A source can be text, a conversation, an image, audio, video or a stream of readings. TiMem groups related observations into episodes and links episodes across time. You can inspect a matching passage and reopen the original revision.

The core runs locally with Python 3.9+ and SQLite. You can supply your own transcripts and captions or add [recognizers](media.md) and [models](models.md).

## Next steps

- [Quickstart](start/quickstart.md) — reproduce the three results above in Python.
- [Memory model](concepts/memory.md) — trace the path from a source to an episode.
- [Sync an application](guides/production.md) — persist a feed, retry a page and check a revision.
- [Python API](reference/index.md) — choose a method and inspect its return type.
- [Evaluation](evaluation/index.md) — run the offline checks and read the limitations.
