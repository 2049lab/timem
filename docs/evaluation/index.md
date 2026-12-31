---
description: Replay TiMem’s grouping benchmark offline and choose a test for historical reads, evidence retrieval or question answering.
---

# Evaluation

Do a recording and a note describe the same piano lesson? Does tomorrow’s lesson continue the same memory? TiMem scores these two kinds of links separately.

## Which records belong together?

The [development experiment](../experiments.md) compares rules alone with links proposed by `deepseek-v4.1-flash-1214` and checked by TiMem. Both runs use the same SDK revision and one [fictional bilingual journal](../evaluation.md).

Pair F1 accounts for missed and incorrect links. The five snapshots contain 128 target pairs within episodes and 512 across days. A pair can count in multiple snapshots.

| Pair F1 | Rules only | With model |
| --- | ---: | ---: |
| Episode | 69.52% | 93.13% |
| Cross-day | 61.62% | 95.21% |

See the [grouping results](../experiments.md#does-the-system-keep-two-moments-separate) for counts of correct and false links.

The model helped recover **487 of 512** cross-day pairs, up from **228** with rules alone. It also introduced **24 false links**, up from zero. The developers used this journal to tune grouping. Results on new journals may differ.

## Run the rules offline

From the repository root on macOS or Linux, use Python 3.9 or later. No packages, credentials or downloads are required.

```sh
PYTHONPATH=src python3 benchmarks/evolution.py --details
```

This runs the checked-out source. At [`dbd2bf6`](https://github.com/2049lab/timem/tree/dbd2bf6806cc2c199a2cd275b76cd48fea862da0), `episodes.pairs.f1` is `0.6952` and `cross_day.pairs.f1` is `0.6162`. The [original report](../evaluation.md) lists older 0.4.0 and 0.5.0 runs.

## Choose a test

| Question | What to check |
| --- | --- |
| What was visible before a correction? | [Historical reads](../snapshots.md) check the exact revision. [Sensor replay](../hapt.md) checks what survives a late upload. |
| Can the system separate overlapping events? | Compare [interleaved conversations](../dialogue.md), [next-day photo notes](../revisit.md) and [synchronized audio and video](../realworld.md). |
| Can a short overview preserve old details? | [100 days of readings](../retention.md) checks state changes, citations and targeted retrieval. |
| Can a description find the original media? | [Photo](../visual.md) and [speech](../speech.md) tests check whether the original appears in the top five. |
| Can a question recover all its evidence? | [LongMemEval-S and LoCoMo](../public.md) check all required sources. [Event lookup](../events.md) only requires a hit in the right session. |
| Can a reader answer correctly? | [EgoLifeQA](../egolife.md) scores a reader using retrieved captions and transcripts. The [two runs](../experiments.md) scored 224 and 225 out of 500, a one-question difference. |

See [offline checks and earlier releases](../benchmarks.md) and [local model comparisons for 0.6.0](../model-evaluation.md).
