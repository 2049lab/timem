# What did we know before the correction?

A gate assignment changed from “Gate four” to “Gate nine.” A historical lookup for the original assignment should return its original source revision, even when thousands of unrelated records arrived in between.

[Run the comparison](../benchmarks/snapshot.py) from a 0.3 checkout.

```sh
PYTHONPATH=src python3 benchmarks/snapshot.py
```

To compare both versions with the same interpreter and script, install the earlier distribution in an isolated environment. The benchmark itself runs offline.

```sh
python3 -m venv .venv/snapshot-02
.venv/snapshot-02/bin/python -m pip install timem-core==0.2.0
.venv/snapshot-02/bin/python -I benchmarks/snapshot.py
PYTHONPATH=src .venv/snapshot-02/bin/python benchmarks/snapshot.py
```

## One local run

The script creates 10,000 independent records in memory, with event time and observation time increasing together. Only one record has the topic `crossing`. A subsequent correction is observed one second after the requested cutoff. Each of five reads calls `search(topic="crossing", as_of=cutoff, limit=1)` and checks both the text and the exact reference.

| Version | Processor calls per read | Median read time | Correct reads |
| --- | ---: | ---: | ---: |
| 0.2.0 from PyPI | 10,000 | 178.444 ms | 5/5 |
| 0.3 source checkout | 0 | 0.136 ms | 5/5 |

These observations used macOS on arm64, Python 3.9.6 and SQLite 3.51.0. A trivial processor returns each record's text and counts calls. Timings cover only the lookup. Ingest, correction and verification happen outside the timer. Latency varies by machine. Ranking quality, model accuracy and backfill cost are outside the scope of this experiment.

## Where the work goes

When a write changes an input or a downstream judgment, timem keeps the old segments, their evidence links and their searchable cues. Each projection has an observation interval. Its start is inclusive and its end is exclusive. A historical query merges valid retired and live segments, and checks that the event itself had finished. The same source revision can therefore support different conclusions at different observation times.

A late event **observed now** follows the regular update path. A **backdated observation** can change the past between its observation time and the latest previously known observation. For that interval, timem reconstructs the visible inputs in a temporary database. Other conservative replay cases include history predating a policy rebuild or migration, and intermediate times inside a batch where one reader could have seen several different states. Processors may run again in these cases.

The tradeoff is extra write work and disk space. Retired projections and their cue entries accumulate alongside the original journal. A frequently revised source with many dependent readers can retire many segments on each edit. Logical deletion still preserves earlier revisions. See the [snapshot tests](../tests/test_snapshots.py) for backdated evidence, policy changes, migration and differential checks against fresh replay.
