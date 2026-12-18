# Model experiments with TiMem 0.6.0

For the redesigned write path and the week-long question replay, see the [current experiments](experiments.md).

We separated perception from association. The first asks whether original pixels or audio can become searchable evidence. The second asks whether two observations should become part of the same history. All model calls ran locally. The SDK uses the same prompts across tasks and languages. Queries and answer keys never enter the models.

## From originals to searchable evidence

| Protocol | With measurements alone | With recognition |
| --- | ---: | ---: |
| [Find a photo by a human description](visual.md) · COCO, 48 photos, 192 queries | 0/192 at five | 156/192 (81.25%) with Qwen3-VL-2B |
| [Find an audio clip by a reference quote](speech.md) · LibriSpeech validation fixture, 73 clips | 0/73 at five | 68/73 (93.15%) with Whisper tiny |

The default measurements contain no object descriptions or speech transcripts. One independent human caption per photo reached 115/192 at five. The generated captions were longer on average, which creates more search cues. The speech fixture has one reader. Its word error rate was 11.30%. Neither experiment is an official benchmark score for question answering.

## From observations to memories

The [bilingual journal](evaluation.md) contains 56 sources, 60 writes, five historical snapshots and 29 questions. The input includes human descriptions of images and audio in **every** arm. Only grouping changes. We score pairs over all five snapshots. All arms retained the 237 visible source instances in both listings. We also checked for stale query references.

| Method | Episode pairs | Extra | Episode F1 | Cross-day pairs | Extra | Cross-day F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rules | 73/128 | 13 | 68.22% | 231/512 | 0 | 62.18% |
| Qwen3-VL-2B + checks | 61/128 | 36 | 54.22% | 210/512 | 72 | 52.90% |
| Qwen3-VL-4B + checks | 86/128 | 22 | 72.88% | 302/512 | 63 | 68.87% |

The larger model recovered 71 additional cross-day pairs at the cost of 63 false links. Its precision fell from 100% to 82.74% while recall rose from 45.12% to 58.98%. A wrong link can combine entire histories. For applications where mixed histories are expensive, begin with media recognition and keep grouping deterministic.

Two public-data checks expose different failure modes. We measure pair F1 with the same grouping code.

| Task | Rules | 2B + checks | 4B + checks |
| --- | ---: | ---: | ---: |
| [Interleaved IRC](dialogue.md) · episodes, 120 messages | 25.64% | 22.95% | 26.90% |
| [IRC · remaining 271 messages](https://github.com/2049lab/timem/blob/main/docs/dialogue.md#after-freezing-the-sdk) | 23.29% | 22.83% | 21.55% |
| [Next-day photo memories](revisit.md) · 48 photos and 48 notes | 34.98% | 34.91% | 35.54% |

On the first 120 IRC messages, a one-minute gap baseline scored **52.61%**. The 4B model still split 16 conversations into 65 memories. The remaining messages were evaluated after freezing 0.6.0. On those, 4B recovered 87 additional episode pairs but added 1,077 incorrect ones. In the photo task we scheduled real COCO photos and separate human descriptions on different days. All three runs used identical 2B captions. The larger model recovered four more true pairs and added 15 false ones. Only 10 of the 48 photos ended up paired with the correct note and no other cross-day match.

## What happens to retrieval?

Grouping can affect the opening and latest evidence that `recall` reopens. The text ranker, budgets and question strings are held constant. Each cell is **target references found / extra references returned**.

| Journal | Targets | Rules | 2B | 4B |
| --- | ---: | ---: | ---: | ---: |
| [Evolution](evaluation.md), 29 questions | 36 | 24 / 51 | 24 / 51 | 25 / 57 |
| [Untagged](benchmarks.md), 28 questions | 52 | 51 / 2 | 51 / 2 | 52 / 10 |
| [Transfer](benchmarks.md), 17 questions | 20 | 16 / 5 | 16 / 6 | 16 / 5 |

For evolution, 14 of 20 answerable questions recovered all required evidence in all three runs. The larger model reduced exact answers with no extra sources from three to one. Only three of nine unanswerable queries returned an empty set. [LongMemEval-S and LoCoMo](public.md) were rerun with the base engine only. Those scores cannot establish an effect of LLM writes.

## Development history and limitations

These are development comparisons. We saw earlier results and revised the method. There is no blind test claim. The journals, public samples and labels stayed fixed. No thresholds, prompts or input routes switch on benchmark identity. The same camera data was used for two different checks.

1. A first attempt asked for a generated sentence along with the match and treated reported changes as immediate episode boundaries. It repeated earlier text in small trials and over-segmented conversations. Episode F1 was 5.93% with 2B on the development journal. A second prompt was stopped during testing after frequent schema failures.
2. We removed generated prose from the linking task. The model now proposes an earlier row number and a state. Within a short text episode a change can be a turn in that conversation. The engine retains excerpts and source links.
3. We replayed the **same** responses with and without requiring independent evidence for the proposed merge. Before this check, journal episode / cross-day F1 were 46.44% / 33.42% for 2B and 67.92% / 68.91% for 4B. The check cut 4B cross-day false links from 327 to 63, losing 139 correct pairs. The [matching rules](models.md) document the trade-off. A shared token is weak evidence and paraphrases may have no token in common.

The evolution run required 154 distinct text decisions for each model including replays of later entries. Both produced 154 schema-valid responses. We cached raw responses locally by model version and full prompt for the paired comparison. No model response, corpus or weight is bundled. Results can vary across model and runtime builds.

## Reproduce

Use the [local MLX environment](visual.md) and Python 3.13 on Apple silicon. The [2B](https://huggingface.co/mlx-community/Qwen3-VL-2B-Instruct-4bit) and [4B](https://huggingface.co/mlx-community/Qwen3-VL-4B-Instruct-4bit) weights use 4-bit quantization. Inference used temperature zero and a maximum of 128 generated tokens. The audio runner uses a separate [CPU environment](speech.md).

```sh
hf download mlx-community/Qwen3-VL-2B-Instruct-4bit \
    --revision 9c4f5209e57b31f4b9dfba735de3fb983739c9cc --local-dir build/v060/2B
hf download mlx-community/Qwen3-VL-4B-Instruct-4bit \
    --revision 2fd8dacbdb8f1e54b8c005f081ec5bf79c56376b --local-dir build/v060/4B
export PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
for suite in evolution untagged transfer; do
    python "benchmarks/$suite.py"
    python "benchmarks/$suite.py" --mlx build/v060/2B
    python "benchmarks/$suite.py" --mlx build/v060/4B
done
```

See the linked guides for data checksums, exact sampling, queries and separate runners for [photos](visual.md), [speech](speech.md), [cross-day associations](revisit.md) and [conversations](dialogue.md).
