# Following overlapping conversations

Several discussions can share a chat room and a clock. Can a memory keep each discussion together as messages arrive? This [online grouping check](../benchmarks/dialogue.py) measures which turns end up in the same episode or memory. It runs without a question or a retrieval step.

See the [follow-up on the remaining 271 messages](https://github.com/2049lab/timem/blob/main/docs/dialogue.md#after-freezing-the-sdk) for a disjoint check after the SDK was frozen.

## Sample and protocol

We fixed the first 120 ordinary chat messages from the annotated portion of the earliest Ubuntu test file in the [IRC Disentanglement corpus](https://jkk.name/irc-disentanglement/data/). The excerpt spans 42 minutes and 19 speakers. It covers zero-based lines 1000 through 1157, excluding 38 system notices. The preceding 1,000 lines supply no input text.

1. Write one message at a time with `Memory.add` in original order. Use the `chat` stream, an opaque source key and the same time for occurrence and observation. Treat the file date and logged minutes as UTC, using microseconds only to order ties. Replace speaker names and mentions of speakers seen so far with consistent aliases. No topic, thread ID, reply annotation or line number enters the SDK.
2. After 40, 80 and 120 writes, read `timeline` and `memories` before writing the next turn. Each read must cover every input exactly once. Score each prefix separately. The three measurements share data.
3. Follow the [corpus conversion method](https://jkk.name/irc-disentanglement/tools/) to connect annotated reply pairs into conversations. At each cutoff, discard edges with a later endpoint before computing connected components. Two messages can share a parent from earlier context. Only the selected chat turns count toward scores.
4. Count every unordered pair in the same component as a positive pair. Precision measures the share of predicted pairs in the reference. Recall measures the share of reference pairs recovered. F1 is their harmonic mean. Large discussions carry more weight. This is a custom diagnostic on one excerpt. The [original study](https://aclanthology.org/P19-1374/) evaluates conversation disentanglement more broadly.

The **gap** baseline groups consecutive messages until their logged minutes differ by more than one minute. The **speaker** baseline puts all messages from each author in one group.

## Results

The default results were identical on the 0.5.0 wheel and the 0.6.0 source checkout. The model comparison uses local Qwen3-VL weights at two sizes. **These are development results.** The developer saw earlier scores while revising the integration. The excerpt, labels, aliases and scoring rules stayed fixed. The prompts received no gold links or sample-specific examples. A blind estimate would require another excerpt.

| Method | F1 at 40 | F1 at 80 | F1 at 120 | Final groups | Final precision | Final recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gap | 53.42% | 51.45% | 52.61% | 6 | 36.80% | 92.24% |
| Speaker | 60.49% | 48.92% | 39.79% | 19 | 33.55% | 48.90% |
| Default episodes | 38.98% | 26.06% | 25.64% | 55 | 43.79% | 18.13% |
| Default memories | 38.98% | 26.57% | 25.70% | 53 | 41.83% | 18.55% |
| Prototype + 2B, episodes | 1.63% | 1.56% | 1.49% | 100 | 40.91% | 0.76% |
| Prototype + 2B, memories | 49.48% | 27.56% | 23.71% | 41 | 38.59% | 17.12% |
| 2B before checks, episodes | 40.68% | 44.30% | 41.83% | 19 | 49.60% | 36.17% |
| 2B before checks, memories | 40.00% | 42.70% | 30.84% | 15 | 26.18% | 37.52% |
| 0.6.0 + 2B, episodes | 40.53% | 29.34% | 22.95% | 78 | 71.68% | 13.66% |
| 0.6.0 + 2B, memories | 40.53% | 29.49% | 22.74% | 76 | 62.26% | 13.91% |
| 0.6.0 + 4B, episodes | 40.53% | 31.26% | 26.90% | 67 | 50.11% | 18.38% |
| 0.6.0 + 4B, memories | 40.53% | 31.38% | 26.63% | 65 | 46.62% | 18.63% |

The reference grows from 8 conversations and 240 pairs to 10 and 884, then 16 and 1,186. **The time gap baseline has the best final F1.** It recovers 1,094 pairs but joins 1,879 unrelated pairs. The default SDK tends to split conversations. Episodes recover 215 pairs and add 276 false pairs. Memories recover 220 and add 306.

**Adding the 2B model in 0.6.0 increases precision but lowers recall and F1 on this excerpt.** For example, the 15 memories formed before evidence checks look close to the 16 reference groups. Yet 1,255 of their predicted pairs are wrong. Requiring corroboration reduces that count to 100, while missing 1,021 of the 1,186 reference pairs.

**The 4B model improved final F1 slightly over the default.** Episodes recovered just three more correct pairs but removed 59 false pairs. Memories recovered one more correct pair and removed 53 false pairs. The larger model still split 16 reference conversations into 65 memories, with recall below 19%.

| Model decision rule | Correct episode pairs | Extra episode pairs | Correct memory pairs | Extra memory pairs |
| --- | ---: | ---: | ---: | ---: |
| Prototype + 2B | 9 | 13 | 203 | 323 |
| 2B before checks | 429 | 436 | 445 | 1,255 |
| 0.6.0 + 2B | 162 | 64 | 165 | 100 |
| 0.6.0 + 4B | 218 | 217 | 221 | 253 |

The reference captures conversational reply structure. An episode can cover part of a conversation and several conversations can concern the same subject. Aliases may change lexical matches. This short slice tests interleaving and continuation within a day. It cannot establish long-term retention, narrative quality or behaviour on other channels.

## What changed during development

The model sees the current turn and up to 16 earlier candidates. The first 2B prototype returned valid proposals for all 120 inputs but marked 67 as changes. It split the dialogue into 100 episodes and recovered just 9 correct episode pairs. We stopped an intermediate trial after 61 completions because 25 failed validation. Eighteen notes exceeded 320 characters and seven responses failed JSON parsing. We report no grouping score for that partial run.

The shorter prompt asks for a predecessor choice and a state. It presents candidates newest first. A change can now stay in the same episode. All 120 outputs from the 2B model passed schema validation. The model proposed a predecessor 96 times, abstained 24 times and marked 10 changes. After restarting the measurement wrapper, the run reused its first cached response and generated the other 119 once.

We replayed those exact 120 outputs from a local cache keyed by model version and complete prompt. This reproduced the scores before evidence checks, then let us isolate the effect of the final policy. Version 0.6.0 preserves strong local identifier matches. Otherwise, a proposed link needs a shared content token and compatible titles. Without that support, a local link needs at least two shared tokens. All 78 episodes in the final 2B run exposed an interpretation.

We then ran the same 0.6.0 policy with a 4B model and an empty cache. All 120 outputs passed validation. The model proposed a predecessor 111 times, abstained nine times and labelled every observation ongoing. All 67 episodes exposed an interpretation. A valid proposal does not guarantee that its link was accepted or correct.

## Reproduce

The runner reproduces the default and current model paths. Prototype rows document earlier development runs. The runner checks both SHA-256 digests and the three reference pair counts. Download the two pinned files to an ignored directory. Keep the logs local. Replacing nicknames does not remove every identifying detail in free text.

```sh
dir=build/v060/dialogue
mkdir -p "$dir"
base=https://raw.githubusercontent.com/jkkummerfeld/irc-disentanglement/82ed04f9627a45d0d6f2ec3c8683c88eb408a0d5/data/test
for kind in ascii annotation; do
    file="2005-07-06_14.$kind.txt"
    curl -fL "$base/$file" -o "$dir/$file"
done

PYTHONPATH=src python benchmarks/dialogue.py "$dir"
python -m venv .venv/v050
.venv/v050/bin/python -m pip install timem-core==0.5.0
.venv/v050/bin/python -I benchmarks/dialogue.py "$dir"
```

For the optional model comparison, supply local model directories. Both runs used Python 3.13.13 on Apple silicon, MLX 0.32.5 and mlx-vlm 0.8.5. Generation used temperature zero and a 128-token cap. Model outputs may vary with the runtime.

| Local weights | SDK model version |
| --- | --- |
| [Qwen3-VL-2B-Instruct-4bit](https://huggingface.co/mlx-community/Qwen3-VL-2B-Instruct-4bit) | `mlx/b70456765554ae4f5fbe77aa9ce4caaccc66ee0d498f844bc915ecd19e923a3b` |
| [Qwen3-VL-4B-Instruct-4bit](https://huggingface.co/mlx-community/Qwen3-VL-4B-Instruct-4bit) | `mlx/6bb992cfd70d207872619d5ad65af7de4537d3a229751ec1f00e39445b2435e9` |

```sh
python -m pip install 'mlx-vlm==0.8.5'
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
PYTHONPATH=src python benchmarks/dialogue.py build/v060/dialogue --mlx build/v060/Qwen3-VL-2B-Instruct-4bit
PYTHONPATH=src python benchmarks/dialogue.py build/v060/dialogue --mlx build/v060/Qwen3-VL-4B-Instruct-4bit
```

## After freezing the SDK

We kept the released 0.6.0 SDK, models, prompts and checks fixed. We evaluated the remaining **271** authored messages in the same log, starting with an empty journal for each run. These are different turns in the same room on the same day. The same people and conversations can recur. This check cannot establish performance on other rooms or corpora.

We kept the original alias pass for a consistent vocabulary, then skipped the first 120 authored messages. The model and memory received only the remaining messages. For this comparison we also dropped annotation edges with either endpoint before the first remaining turn. This prevents previous messages from bridging two reference groups but may split conversations that started earlier. The new slice has 33 reference groups and 2,568 pairs. We score it separately.

| Method | Groups | Correct pairs | Extra pairs | Precision | Recall | Pair F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One-minute gap | 4 | 1717 | 12209 | 12.33% | 66.86% | 20.82% |
| Same speaker | 31 | 1125 | 2692 | 29.47% | 43.81% | 35.24% |
| Rules · episodes | 88 | 515 | 1340 | 27.76% | 20.05% | 23.29% |
| 2B · episodes | 104 | 550 | 1700 | 24.44% | 21.42% | 22.83% |
| 4B · episodes | 97 | 602 | 2417 | 19.94% | 23.44% | 21.55% |
| Rules · memories | 82 | 577 | 2559 | 18.40% | 22.47% | 20.23% |
| 2B · memories | 98 | 764 | 4116 | 15.66% | 29.75% | 20.52% |
| 4B · memories | 91 | 821 | 6397 | 11.37% | 31.97% | 16.78% |

**The small 4B gain on the first 120 messages did not carry over.** On the remaining 271 it recovered 87 more episode pairs and added 1,077 false pairs. Memory grouping was more sensitive to false matches, with 6,397 extra pairs under 4B versus 2,559 under rules. Each model made 271 generations. Elapsed time including model initialization was 92 seconds for 2B and 209 seconds for 4B. Rules took about 0.1 seconds on this machine. No repeated timing trials were performed.

Use the current repository runner with the 0.6.0 wheel. The follow-up option was added after packaging. Prepare the same two files and local weights as above.

```sh
python -m pip install 'timem-core[mlx]==0.6.0' 'mlx-vlm==0.8.5'
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python -I benchmarks/dialogue.py build/v060/dialogue --remaining
for size in 2B 4B; do
    python -I benchmarks/dialogue.py build/v060/dialogue --remaining \
        --mlx "build/v060/Qwen3-VL-${size}-Instruct-4bit"
done
```
