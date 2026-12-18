# Can a late audio track recover the moment in a first-person video?

The [runner](../benchmarks/realworld.py) starts with a sequence of independently
captioned frames. Speech arrives later, with its original recording times. Can
timem put a picture and a spoken observation together at the right moment?
Can it still reconstruct what was known before the audio arrived?

## Recordings and reference times

We use the first three complete 720p previews in the
[HumynLabs APAC Egocentric Residential voiceover release](https://huggingface.co/datasets/humyn-labs/APAC-Egocentric-Residential-Voiceover/tree/aa83686ce5ed67808dc1dd2bafb78c581cd4e036).
These cover cooking, washing dishes and folding clothes. Together they run just
over 15 minutes. The download includes the three uncaptioned videos with sound
and three WebVTT files, 164,026,339 bytes in total.

The wearer describes actions aloud. The publisher supplies **125 narration
intervals** and **49 sound-event intervals** for these recordings. The
[dataset card](https://huggingface.co/datasets/humyn-labs/APAC-Egocentric-Residential-Voiceover)
does not establish manual verification of each timestamp. We use the published
times unchanged. A speech interval describes when someone speaks. It may cover
only part of an activity, or commentary about an earlier action.

HumynLabs (2026) releases the data under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The publisher describes consent for research and asks users to avoid identifying
people. The recordings include voices and views inside homes. Keep media and
generated descriptions local. This repository contains the runner and synthetic
tests only.

## What goes into memory

1. Use the uncaptioned video. Decode the first frame on or after each odd
   second, keeping its actual presentation timestamp in milliseconds. Fit
   the image into 448 × 448 pixels, encode as JPEG at quality 90 and use
   `Model.mlx(...).caption` with the SDK's fixed vision prompt.
2. Independently run local Whisper tiny on the full audio track. Keep its
   segment times and words. The decoder uses English, beam size 5, temperature
   zero, word timestamps and voice activity detection with 500 ms of silence.
   No previous-text conditioning is used. Whole-file recognition can use
   later context. This measures offline ingestion.
3. Start a fresh `Memory` per recording. Use `ingest` to write image captions
   and then audio transcripts as two pages. Each source has a modality-specific
   ordinal and a timestamp relative to the start of its video. An arbitrary UTC
   origin and a simulated one-day delay separate the two observation times.
   Source times resolve back to the local recording. Media bytes stay outside
   the database. The runner checks each source's stored start and end.
4. The default run supplies no recording identifier. With `--recording-uri`,
   every source in the same recording gets the original MP4 filename as its
   URI. The name indicates the general activity and the common recording.
   It supplies no phrase boundaries or correspondence between individual
   frames and utterances. Both runs use exactly the same recognition cache.
5. Only after forming the groups does scoring parse the reference tracks.
   No caption cue, transcript from the publisher, segment boundary from a
   reference, topic annotation or test query guides ingestion.

## Three measurements

**Formation.** A candidate episode contains at least one image and one audio
source. Its interval runs from the first source start to the last source end.
It matches a narration interval if their intersection covers at least half
their union and both a frame and an audio midpoint fall in the reference
interval expanded by one second on either side. The one-second tolerance is
half the frame sampling period. It does not relax the overlap threshold.
Maximum one-to-one matching within each recording prevents a merged episode
from claiming multiple targets. We pool counts across recordings and compute
F1 as twice the matches divided by proposals plus targets.

The clock baseline pairs each independent speech segment with the frame
closest to its midpoint. The primary SDK measurement uses
`timeline(gap=timedelta(seconds=2))`. A separate sensitivity check uses
2.1 seconds because 412 of 451 successive frame gaps slightly exceed two
seconds. A whole-story comparison applies the same criterion to
`memories()`. Long-running stories may be useful even when they fail this
short-interval criterion.

**Recovery.** Each original narration or sound description is a query.
Remove WebVTT formatting and sound brackets. For each call to
`recall(text, limit=5)`, a hit needs a returned source midpoint in the same
expanded interval. The visual run reads the historical image-only snapshot,
the speech control reads a separate audio-only memory and the combined run
shares five references across both streams. A paired hit needs both modalities
in the same response. We keep every query, including repeated phrases and
intervals with no detected speech. The 174 cues have 137 distinct texts
when counted per recording and ignoring case. The same wording can refer to
several moments, and the query has no timestamp. Sound descriptions reach
only the retriever. The metric measures location in time. It cannot establish
semantic accuracy or direct recognition of sound effects.

**Replay.** Compare ordered source references in stories and episodes against
both the original image-only snapshot and a clean chronological ingestion of
both streams. After scoring, simulate a timestamp correction to the first
speech segment, moving it to one hour after the recording begins, then delete
it. Check that current groups contain only live revisions and that the original
and corrected snapshots and a transcript query reproduce their earlier source
references. This last perturbation is synthetic and does not affect the scores.

## Reproduce

From a checkout on Apple silicon with Python 3.13, fetch the public inputs
and local weights. The runner checks SHA-256 of all six dataset files. No API
keys or hosted inference are needed. The
[vision model](https://huggingface.co/mlx-community/Qwen3-VL-2B-Instruct-4bit)
and [speech model](https://huggingface.co/Systran/faster-whisper-tiny)
occupy about 1.8 GB together.

```sh
set -e
d=build/engine/real
python3.13 -m venv "$d/env"
py="$d/env/bin/python"
"$py" -m pip install mlx==0.32.5 mlx-vlm==0.8.5 transformers==5.27.1 \
    huggingface-hub==2.8.0 numpy==2.5.5 pillow==13.0.0 \
    faster-whisper==1.2.1 ctranslate2==4.9.3 av==15.1.0 \
    tokenizers==0.23.3 onnxruntime==1.32.0
PYTHONPATH=src "$py" benchmarks/realworld.py "$d" --download
"$d/env/bin/hf" download mlx-community/Qwen3-VL-2B-Instruct-4bit \
    --revision 9c4f5209e57b31f4b9dfba735de3fb983739c9cc --local-dir "$d/vision"
"$d/env/bin/hf" download Systran/faster-whisper-tiny \
    config.json model.bin tokenizer.json vocabulary.txt \
    --revision d90ca5fe260221311c53c58e660288d3deb8d356 --local-dir "$d/tiny"
PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    "$py" benchmarks/realworld.py "$d" --mlx "$d/vision" --whisper "$d/tiny"
```

Replay either condition with standard Python, without re-running the models.
The output reports a combined digest of the three recognition caches in
dataset order. Compare runs with the same digest. Model outputs can differ
across runtimes. Two independent local recognition runs on Python 3.13.13
gave the same digest,
`ced367ca08889ff6e1fa95364041aff425677710f926572e91d9acd8ba024f0f`.

```sh
PYTHONPATH=src python benchmarks/realworld.py build/engine/real
PYTHONPATH=src python benchmarks/realworld.py build/engine/real --recording-uri
```

To compare with the earlier SDK using exactly the same runner and caches,
extract the baseline package into an ignored directory.

```sh
d=build/engine/real
mkdir -p "$d/baseline"
git archive f72fbacf52f70f247947dd1d8389e69058f62052 src/timem | tar -xf - -C "$d/baseline"
PYTHONPATH="$d/baseline/src" python benchmarks/realworld.py "$d"
PYTHONPATH="$d/baseline/src" python benchmarks/realworld.py "$d" --recording-uri
```

## Development results

The first run on [the baseline SDK](https://github.com/2049lab/timem/tree/f72fbacf52f70f247947dd1d8389e69058f62052)
informed the later recording alignment work. All comparisons use the same
454 frame descriptions and 62 speech segments. This is a project-defined
task on three recordings with no unseen test split.

| Method | Matched / proposed | Precision | Recall over 125 | F1 |
| --- | ---: | ---: | ---: | ---: |
| Speech + nearest frame | 20/62 | 32.26% | 16.00% | 21.39% |
| Baseline, separate streams | 1/5 | 20.00% | 0.80% | 1.54% |
| Baseline, shared URI | 1/5 | 20.00% | 0.80% | 1.54% |
| Current, separate streams | 1/4 | 25.00% | 0.80% | 1.55% |
| Current, shared URI | 19/60 | 31.67% | 15.20% | 20.54% |

| Five sources per query | Narration hit | Both tracks | Sound hit | Both tracks |
| --- | ---: | ---: | ---: | ---: |
| Current, image only | 17/125 | — | 10/49 | — |
| Current, speech only | 29/125 | — | 3/49 | — |
| Baseline, separate streams | 36/125 | 2/125 | 10/49 | 1/49 |
| Baseline, shared URI | 36/125 | 2/125 | 10/49 | 1/49 |
| Current, separate streams | 44/125 | 3/125 | 10/49 | 0/49 |
| Current, shared URI | 44/125 | 19/125 | 10/49 | 4/49 |

The shared clock helps recover both tracks together. It supplies little evidence
for deciding whether two moments belong to the same long-term story. No whole
story matched the short narration reference intervals in either SDK. The simple
clock baseline still wins on episode formation. Only 42 of the 125 narration
windows contain both kinds of observation under the midpoint test. There are 19
such windows among 49 sound events.

With a 2.1-second grouping window, the current shared-URI run again matched 19
of 60 proposed episodes. All three recordings passed the late-arrival,
chronological replay and correction/deletion checks in both conditions.
