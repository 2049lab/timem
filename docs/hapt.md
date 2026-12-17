# Can a late sensor change an episode without rewriting history?

The [HAPT runner](../benchmarks/hapt.py) uses real accelerometer and gyroscope
recordings from a waist-mounted phone. It delays an entire sensor stream and
checks whether timem recovers the right motion intervals, preserves the earlier
view and traces the first window of every episode back to the raw samples.

A separate test asks how well short movements locate annotated changes in
posture. This is a local event detection task on public data. It measures
neither the direction of the transition nor twelve-class activity recognition.

## Replay the experiment

From a checkout with Python 3.9 or newer, download the [UCI HAPT archive](https://doi.org/10.24432/C54G7M)
once. The runner verifies its SHA-256 and reads it directly without extraction.
No third-party Python packages, trained model or API keys are required.

```sh
mkdir -p build/hapt
curl -fL 'https://archive.ics.uci.edu/static/public/341/smartphone+based+recognition+of+human+activities+and+postural+transitions.zip' -o build/hapt/uci.zip
PYTHONPATH=src python benchmarks/hapt.py build/hapt/uci.zip --split train
PYTHONPATH=src python benchmarks/hapt.py build/hapt/uci.zip --split test
```

The [UCI catalog](https://archive.ics.uci.edu/dataset/341/smartphone%2Bbased%2Brecognition%2Bof%2Bhuman%2Bactivities%2Band%2Bpostural%2Btransitions)
lists CC BY 4.0. The older README inside the archive also states a restriction
on commercial use. Check those terms before reuse. This repository distributes
only code and synthetic tests.

## What changed after backfill

We used the 0.5.0 source tree and UCI's subject split. Each trial has its own
in-memory database. A sample pair contains one three-axis reading per sensor.

| Split | People | Trials | Sample pairs | Window pairs | Trials with changed boundaries | Traced motion onsets |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | 21 | 42 | 797,484 | 31,923 | 35 | 708/708 |
| Test | 9 | 19 | 325,288 | 13,021 | 16 | 290/290 |

All 19 test trials reproduced the original gyroscope-only intervals in a
historical query after backfill. All 19 also matched an independent Python
scan of the two completed streams. The scan uses the same measurements and
rules, so agreement checks the SDK's grouping and replay. The phone recordings
are real. The delayed delivery schedule is simulated.

1. **Measure.** `timem.media.motion` computes statistics of three-axis
   magnitudes over non-overlapping 25-sample windows at 50 Hz. The final
   short window stays in the trial. The runner reads the raw files in order
   and uses only subject membership from the official split.
2. **Write the first stream.** A page of `Change` objects reports gyroscope
   RMS at the closing edge of each half-second window. A processor marks
   motion at or above 0.15 rad/s. Its sole permitted cross-stream read uses
   `ctx.history("acc", limit=1)` with a half-second lookback. Initially there
   are no acceleration reports.
3. **Backfill.** A second page arrives half a second after the final report.
   Each acceleration record covers its original window through the last
   sample, strictly before the gyroscope report. The processor also marks a
   window as moving when acceleration magnitude has a population standard
   deviation of at least 0.025 g. Both thresholds are heuristic.
4. **Verify.** `timeline(topic="moving", gap=timedelta(seconds=1))` joins
   adjacent active windows across at most one quiet window. The processor
   derives the topic from sensor measurements. A second query with the
   original `as_of` must reproduce every earlier interval. For each fused
   onset, `trace` and `get` must resolve both archive member names and their
   exact one-based line ranges. Any disagreement aborts the run.

## Where the detector fails

The detector proposes posture changes for movements lasting at most eight
seconds with at least two seconds of rest on each side. The first train run
used duration alone. It returned 441 proposals for 250 actual transitions.
We added the rest condition after that run and fixed the rules before scoring
the test subjects. The condition requires later context, so a final decision
is available only after the burst has ended and sufficient rest has elapsed.

The runner opens `RawData/labels.txt` only after producing every proposal.
It treats sample endpoints as one-based and inclusive. Activity IDs 7–12
supply the target intervals. A prediction and target must overlap by at least
half their union in the same recording. Each can count once. Extra detections
anywhere in the recording, including unlabeled gaps, cost precision.

| Test method | Matched / proposed | Matched / 108 targets | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Accelerometer | 68/133 | 68/108 | 51.13% | 62.96% | 56.43% |
| Gyroscope | 64/106 | 64/108 | 60.38% | 59.26% | 59.81% |
| Both sensors | 64/113 | 64/108 | 56.64% | 59.26% | 57.92% |
| Both without rest check | 72/184 | 72/108 | 39.13% | 66.67% | 49.32% |

The gyroscope alone achieved the best test F1. Combining the sensors admitted
seven more proposals for the same number of matches. The rest check removed
63 false positives and lost eight true positives. A short, isolated movement
can have many causes. Tracing it correctly cannot establish that a person sat
down, stood up or lay down.

The project-specific detector supplies the thresholds, rest condition and
duration limit. timem supplies the window statistics, scoped history,
dependency replay, timeline and source references. See also
[the conversation benchmarks](public.md) for text retrieval.

**Attribution.** Reyes-Ortiz, Anguita, Oneto and Parra, [Smartphone-Based
Recognition of Human Activities and Postural Transitions](https://doi.org/10.24432/C54G7M),
UCI Machine Learning Repository, 2015. See Reyes-Ortiz et al.,
[Transition-Aware Human Activity Recognition Using Smartphones](https://doi.org/10.1016/j.neucom.2015.07.085).
