# Can a question retrieve the original evidence?

[Run the evaluator](../benchmarks/public.py) on [LongMemEval-S](https://github.com/xiaowu0162/LongMemEval)
or [LoCoMo](https://github.com/snap-research/locomo). It gives the retriever the
conversation text and the original question. It scores the returned source IDs
against the annotated evidence. No generated answer, model judge or API key is involved.

## Reproduce a run

Run from a checkout with Python 3.9 or newer. The following commands fetch the
pinned files from their publishers into the ignored `build/` directory. The
evaluator checks each file's SHA-256 before parsing it and never downloads data.

```sh
mkdir -p build
curl -fL https://raw.githubusercontent.com/snap-research/locomo/3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376/data/locomo10.json -o build/locomo10.json
curl -fL https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/98d7416c24c778c2fee6e6f3006e7a073259d48f/longmemeval_s_cleaned.json -o build/longmemeval_s_cleaned.json

PYTHONPATH=src python benchmarks/public.py locomo-turn build/locomo10.json --workers 4
PYTHONPATH=src python benchmarks/public.py locomo-session build/locomo10.json --workers 4
PYTHONPATH=src python benchmarks/public.py lme-both build/longmemeval_s_cleaned.json --workers 4
PYTHONPATH=src python benchmarks/public.py lme-user build/longmemeval_s_cleaned.json --workers 4
```

The runner uses the SDK’s default retrieval with `--split dev --limit 10 --workers 1`.
Choose a limit of 1–1000 and run each limit separately. The SDK presents selected evidence in chronological order, so
taking the first five items of a ten-item story would give a different test.

For a quick subset, add `--shard 0/4`. Shard indices start at zero. Eligible
corpora within the split go to shards round-robin in file order. Each process
can score a different corpus. Keep a conversation on one shard so its questions
share the same index. To combine shards, add the integer counts and recompute
rates. There are only five LoCoMo conversations per half.

## Read the output

The evaluator prints one JSON object with totals and a breakdown by question
type. It checks both denominators on every unsharded run.

| Field | Calculation at the requested limit |
| --- | --- |
| `any_rate` | Questions with at least one evidence hit / eligible questions |
| `all_rate` | Questions with every required source / eligible questions |
| `micro_recall` | Evidence hits / required sources summed over questions |
| `returned` | Number of distinct sources returned, summed over questions |

A hit is a source ID match within a question's own corpus. Extra sources
consume the limit but do not lower recall directly. Finding every supporting
session says little about the cost of reading it. A session can contain many
turns. Compare methods **within a row**.

| Mode | Dev questions / targets | Holdout questions / targets | All questions / targets |
| --- | ---: | ---: | ---: |
| `lme-both` | 238 / 468 | 232 / 422 | 470 / 890 |
| `lme-user` | 216 / 419 | 203 / 375 | 419 / 794 |
| `locomo-session` | 760 / 1,027 | 776 / 1,086 | 1,536 / 2,113 |
| `locomo-turn` | 760 / 1,106 | 775 / 1,253 | 1,535 / 2,359 |

These are local splits. LongMemEval dev uses
`sha256(question_id.encode()).digest()[0] % 2 == 0`. LoCoMo dev uses the first
five conversations in the pinned file. Use `--split holdout` for the rest or
`--split all` to reproduce a full run. The split was defined after testing
0.3.0 on the full datasets. Full-set scores include development questions.

## Results at ten sources

Each entry counts questions for which **all** required sources were selected.
We added the counts from both halves. The default runs require only the SDK.
The last column uses the same call with [an optional local English encoder](bge.md).
A dash means we did not run that combination.

| Evidence | Normalized BM25 | 0.3.0 | 0.4.0 | 0.4.0 + BGE |
| --- | ---: | ---: | ---: | ---: |
| `lme-both` / 470 | 423 (90.00%) | 394 (83.83%) | 433 (92.13%) | 448 (95.32%) |
| `lme-user` / 419 | 376 (89.74%) | 357 (85.20%) | 387 (92.36%) | — |
| `locomo-session` / 1,536 | 1,266 (82.42%) | 1,258 (81.90%) | 1,319 (85.87%) | 1,338 (87.11%) |
| `locomo-turn` / 1,535 | 720 (46.91%) | 808 (52.64%) | 932 (60.72%) | 990 (64.50%) |

### 0.5.0 and 0.6.0 regression checks

We reran all four modes with local defaults on both releases, separately for both halves. The optional write-time model was off in these regressions. All eight ALL@10 counts matched 0.4.0, including 211/232, 182/203, 659/776 and 460/775 on the held-out halves in table order. These comparisons use the same data as earlier releases. The BGE results above apply to 0.4.0 only. See [event retrieval](events.md) for a different question about the same LoCoMo histories.

### Does the gain transfer?

We froze the new ranking before running it on the other half. The 0.3.0
column below subtracts the old dev count from the old full run. The public
data and earlier aggregate scores were available throughout development.
These splits measure transfer within a corpus. They cannot establish how
well a new journal will work. See also [the everyday checks](benchmarks.md),
where the new default brought back more unrelated references.

| Evidence | 0.4.0 dev | 0.3.0 held out | 0.4.0 held out | 0.4.0 + BGE held out |
| --- | ---: | ---: | ---: | ---: |
| Both speakers | 222/238 | 192/232 | 211/232 | 222/232 |
| User only | 205/216 | — | 182/203 | — |
| Conversation session | 660/760 | 625/776 | 659/776 | 668/776 |
| Single turn | 472/760 | 398/775 | 460/775 | 491/775 |

Run with `--model-dir build/bge --workers 1` after preparing the pinned
files in [the offline guide](bge.md). Use the same adapters and question text.
We ran LoCoMo with the example scorer and reused cached vectors for
LongMemEval-S. Both use first-token pooling, L2 normalization and cosine
similarity over the first 512 tokens, with no query instruction. The cache
was keyed by text and model. No question labels enter scoring. These historical runs used a shortlist of up to 64 passages. The current
[ranking algorithm](architecture.md#add-a-similarity-signal) also scores recent evidence. Real deployments should
budget for embedding time and distinguish weak results from evidence.

### Where the gap comes from

On the 238 development questions in `lme-both`, the previous default missed
50 of 468 target sessions. In a diagnostic replay, 16 lost their only matching
cues when the middle of the text was omitted from the index, 16 ranked too
low and 8 failed the minimum overlap rule. The new index covers the middle
of long records too. Ranking now uses scoped term rarity, saturating term
counts and mild length normalization. On the first five LoCoMo conversations,
allowing a nearby reply to share context raised turn ALL@10 from 56.32%
to 62.11% in development. This rule can also pick up an unrelated aside.

| LongMemEval-S, both speakers | Questions | 0.4.0 ALL@10 | With BGE |
| --- | ---: | ---: | ---: |
| User or assistant, single session | 120 | 120 | 120 |
| Preferences | 30 | 29 | 28 |
| Knowledge updates | 72 | 71 | 71 |
| Multiple sessions | 121 | 102 | 113 |
| Temporal reasoning | 127 | 111 | 116 |

Together the last two groups account for 35 of the default's 37 incomplete
questions. With five slots, the default found every source on 409/470
questions (87.02%) and BGE on 425/470 (90.43%). Use `--limit 5` to check.

On LoCoMo turns, finding at least one target was much easier (1,126/1,535
by default and 1,194/1,535 with BGE). Only 48/282 category 1 questions
had all their turns recovered by default, and 56/282 with BGE. A strong
session-level result can hide poor coverage of scattered lines.

For context, [GBrain's public report](https://github.com/garrytan/gbrain-evals/blob/main/docs/benchmarks/2026-10-21-external-ideas-wave-b-results.md)
lists 464/470 for LongMemEval-S ALL@10.
[MemHouse](https://memhouse.org/docs/benchmarks/) reports 97.2% on
LongMemEval-S and 87.6% on LoCoMo at session ALL@10. These are external
reports with their own indexing, models and evaluation code. We have not
rerun those systems here.

## Baselines

To check a released wheel independently of the source tree, run the same
script with an isolated interpreter. The optional baseline uses
[rank-bm25](https://github.com/dorianbrown/rank_bm25) and NumPy. We used
Python 3.9 and the versions below. NumPy versions can differ on tied scores.

```sh
python -m venv build/public-env
build/public-env/bin/python -m pip install timem-core==0.3.0 rank-bm25==0.2.2 numpy==1.26.4
build/public-env/bin/python -I benchmarks/public.py locomo-turn build/locomo10.json --split all --workers 4
build/public-env/bin/python -I benchmarks/public.py locomo-turn build/locomo10.json --split all --workers 4 --bm25
```

`--bm25` runs BM25Okapi with default parameters on the same strings.
Documents and questions use `re.findall(r"\w+", text.casefold())`.
Selection uses `np.argsort(scores)[::-1][:limit]`, even for zero scores.
timem may return fewer items. This normalization differs from splitting on
literal spaces in the [upstream LongMemEval baseline](https://github.com/xiaowu0162/LongMemEval/blob/main/src/retrieval/run_retrieval.py#L98-L102).

## What goes into memory

Both adapters use session times interpreted as UTC for event and observation
times. Each call sees the entire supplied history up to its last document.
No answer text from the QA fields, relevance flags, topic labels or generated
summaries go into the index.

**LongMemEval-S.** Each question has a fresh memory. Each session becomes
one document with space-separated messages, addressed by its ordinal position
because upstream IDs can reveal relevance. We omit the 30 abstention cases.
Both-role mode keeps every message and scores the annotated answer sessions.
User mode keeps user messages and counts only answer sessions containing a
user turn marked `has_answer`. We skip 51 questions left without evidence.
There are 58 empty user documents. BM25 keeps their positions in the corpus
and timem skips empty writes.

The [cleaned file](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned)
includes sessions dated after the question in 69 eligible histories, including
required evidence for 41 both-role and 40 user-only questions. These runs
test retrieval over the supplied corpus. For historical visibility and
corrections see the [offline replay](benchmarks.md).

**LoCoMo.** Each conversation has a fresh memory. We keep the speaker and
utterance, omit image captions, and use one source per turn or join each
session with newlines. Turn order within a session uses microsecond offsets.
The file has 272 sessions and 5,882 turns across ten conversations.

We omit 446 adversarial questions and four with empty evidence. We split
packed IDs on whitespace or semicolons, repair a stray colon after the
`D` prefix, remove duplicates and keep only resolvable targets. One malformed
fragment and three unknown turn IDs occur. Session mode resolves the session
prefix first. This preserves one more question than turn mode. Questions
needing more than ten sources stay in the denominator, including four in
turn mode and one in session mode.
