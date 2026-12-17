# Does a note join the right photo the next day?

A note written about an earlier scene should join the memory that holds its
photo. The [revisit runner](../benchmarks/revisit.py) writes real COCO photos
and later human descriptions to separate streams. It inspects the stories from
`m.memories()` after all writes, without searching or asking a model to grade
the result.

## Development results

We fixed the schedule, shuffle and scoring before measuring the methods.
After reviewing errors on this sample and other runs, we added a general
evidence check for proposed links. This makes the comparison a development
result. The final policy has yet to be tested on unseen albums.

| Method | Correct | Extra | Missed | Precision | Recall | F1 | Clean pairs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Merge each entire album | 48 | 336 | 0 | 12.50% | 100% | 22.22% | 0/48 |
| 2B captions + rules | 39 | 136 | 9 | 22.29% | 81.25% | 34.98% | 9/48 |
| Same captions + Qwen3-VL-2B before checks | 32 | 134 | 16 | 19.28% | 66.67% | 29.91% | 1/48 |
| Same captions + Qwen3-VL-2B after checks | 37 | 127 | 11 | 22.56% | 77.08% | 34.91% | 4/48 |
| Same captions + Qwen3-VL-4B after checks | 43 | 151 | 5 | 22.16% | 89.58% | 35.54% | 10/48 |

**Precision stayed near 22% with both checked models.** The 4B model
recovered four more true pairs than the rules at the cost of 15 additional
false matches. F1 rose by 0.56 percentage points. The checked 2B model
avoided nine false matches but lost two true pairs relative to the rules.
Compared with its unchecked version it recovered five true pairs and
eliminated seven false matches.

To isolate the policy change we cached the earlier 2B run locally, keyed
by model version, prompt and image digest. All 144 requests matched during
replay, including 48 image descriptions and 96 grouping decisions. The
runner checked after each write that the latest interpretation cited that
source. All 96 decisions were valid. The model suggested 39 predecessors.
After checks, 30 interpretations retained a predecessor in the selected
story. These counts include same-day links.

The 4B model received only the 96 text prompts, which matched the 2B run
exactly. It never received an image. All 48 captions came from the same
2B cache. Of 96 valid 4B decisions, 44 suggested a predecessor and 43
retained one. This isolates the effect of changing the grouping model.

Cross-day links are scored as pairs. If a story contains two photos and
three notes, it predicts all six photo–note combinations. Each photo has
exactly one correct note. A clean pair is a correct story containing just
those two sources. The runner also checks that every source belongs to
exactly one story.

The six albums contain 48 positive and 336 negative pairs in total.
Precision, recall and F1 use pooled counts across albums. Joining an entire
album recovers every true pair but also all 56 negative pairs in that album.
Leaving everything separate yields zero recall, zero F1 and undefined precision.

## Replay protocol

1. Reuse the [visual sample](visual.md) in its SHA-256 order. Split it into
   six consecutive groups of eight. Each group starts with an empty database.
   Use the human reference caption for each photo as its next-day note.
   The four other captions play no role here.
2. Start at 09:00 UTC on day one. Write one JPEG per minute with
   `stream="image"` and `want=("caption",)`. The local model receives the
   standard vision prompt and image. It generated 48 of 48 captions.
3. Start at 18:00 UTC on day two. Write one note every two minutes with
   `stream="notes"`. Within each album sort slots by the SHA-256 of the UTF-8
   string `revisit-v1/{album}/{slot}`, with both numbers zero-based. The SDK
   assigns fresh source IDs. No filenames, matching IDs, topics or custom
   guidance enter the database. Observation time equals event time. Just
   three of the 48 notes happen to preserve their original ordinal position.
4. Run the default rules with only the 2B caption recognizer. For model
   grouping, also pass a judge to `Memory(model=...)`. Each album uses a
   separate in-memory cache keyed by JPEG bytes so both methods receive the
   same caption. The runner verifies the stored captions match exactly.
   The model sees dated text excerpts and proposes a predecessor and state.
   The [combined policy](../src/timem/evolution.py) protects local matches
   on exact titles or alphanumeric codes. For other matches, the earlier
   policy accepted the proposed predecessor and kept the local result
   on abstention.
5. The final policy requires a shared token of at least four ASCII characters
   or a shared non-ASCII token, and rejects conflicting titles. If the
   proposal lacks support or the model abstains, ordinary local matches
   need two shared tokens to survive. The change affects both acceptance
   of model proposals and retention of weak local links.

## Reproduce

Follow [the visual setup](visual.md) for the COCO data, environment and pinned
MLX weights. From the checkout run the following command. Add `--rules-only`
to skip model-based grouping. The script reports the local baseline and
current policy. The earlier unchecked variant is a historical comparison,
with no runtime switch in the SDK.

```sh
PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  build/visual-env/bin/python benchmarks/revisit.py build/v060/visual \
  --mlx build/v060/Qwen3-VL-2B-Instruct-4bit
```

To repeat the larger judge comparison, download the
[4-bit MLX 4B model](https://huggingface.co/mlx-community/Qwen3-VL-4B-Instruct-4bit)
and keep the 2B path for `--mlx`. The measured 4B model version was
`mlx/6bb992cfd70d207872619d5ad65af7de4537d3a229751ec1f00e39445b2435e9`.
The command loads both models and regenerates the captions locally.
The measured runs reused cached 2B captions to control for runtime variation.

```sh
build/visual-env/bin/hf download mlx-community/Qwen3-VL-4B-Instruct-4bit \
  --revision 2fd8dacbdb8f1e54b8c005f081ec5bf79c56376b \
  --local-dir build/v060/Qwen3-VL-4B-Instruct-4bit
PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  build/visual-env/bin/python benchmarks/revisit.py build/v060/visual \
  --mlx build/v060/Qwen3-VL-2B-Instruct-4bit \
  --judge-mlx build/v060/Qwen3-VL-4B-Instruct-4bit
```

## What the numbers cover

- **Timing.** COCO 2017 validation supplies images and descriptions, with
  no observed diary sequence or next-day recollections. Each simulated album
  spans 2000-01-01 09:00 through 2000-01-02 18:14 UTC. True pairs are
  32 h 53 min to 33 h 12 min apart. No capture dates are used.
- **Context.** No observation sees a later one. At most 15 earlier entries
  exist in each album, so all fit the default 16-candidate budget. The
  [model](../src/timem/inference.py) sees up to 256 characters per earlier
  entry. This task does not stress long histories or recovery after edits.
- **Scope.** Shared image identity defines the target. A real event can have
  many photos and a note can span several events. Similar scenes can be
  difficult to distinguish. The six albums share a fixed, small sample and
  pretraining exposure to COCO is unknown. Pair counts within each album are
  dependent. These descriptive scores do not establish statistical significance
  or performance on a personal archive.
