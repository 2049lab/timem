# Testing temporal memory

Start with [current development results](experiments.md). The four protocols cover different parts of the same pipeline.

| What is being tested? | Evidence and metric |
| --- | --- |
| [A week of first-person life](egolife.md) | 500 multiple-choice answers from captions and transcripts, graded against the answer key |
| [Synchronized audio and video](realworld.md) | Three real recordings, 125 narration intervals and 49 sound intervals |
| [Compression over 100 days](retention.md) | State coverage, exact evidence links and retrieval beyond the 1,000-segment page |
| [Evolution across streams](evaluation.md) | Pair F1 over five historical snapshots and exact source revisions |

## Earlier releases

See [real model comparisons](model-evaluation.md) for image and speech retrieval, next-day associations, interleaved chat and two model sizes on the same synthetic journal.

| Question | Data and protocol | 0.5.0 result |
| --- | --- | --- |
| Which observations belong together? | [Bilingual journal with five snapshots](evaluation.md) | 68.22% episode F1 and 62.18% cross-day F1 on the development fixture |
| Can a second stream revise the first? | [UCI HAPT, simulated late sensor](hapt.md) | 19/19 historical views preserved, 290/290 onsets traced |
| Can an event description find its source? | [LoCoMo, session hit in five turns](events.md) | 612/666 including supplied captions |
| Can a question recover all supporting evidence? | [LongMemEval-S and LoCoMo](public.md) | 433/470 both-speaker sessions on LongMemEval-S and 932/1,535 individual turns on LoCoMo |

The first three protocols are specific to these experiments. They have different targets and cannot be combined into a leaderboard score.

For retrieval on public datasets, see [LongMemEval-S and LoCoMo](public.md). The local checks below use fictional records to test source selection, revisions and replay. They run without downloads or model calls.

For end-to-end QA, the [conversation reader](reader.md) shows how to keep the reply with its question and inspect exactly what a downstream model sees.

## Finding evidence without tags

Can a question about a bicycle library lead back to the photo of a repair schedule, even when the caption never mentions the library? The [untagged check](../benchmarks/untagged.py) asks for the exact source revisions that connect the two.

We wrote 72 fictional entries in one journal over seven months. Chat, notes, documents, activities, human photo descriptions and transcripts go in as plain text. The only other inputs are stream names, numeric source IDs and timestamps. There are no topic labels, relationships, embeddings or answer fields.

The fixture contains 28 question and cutoff pairs, split evenly between Chinese and English. Each of seven groups has four cases.

- **Scattered evidence** requires three sources across months of intervening entries.
- **Bridges** link three sources by a name introduced along the way. The last entry omits the original subject.
- **Namesakes** share a name across unrelated activities.
- **Corrections, late arrivals and deletions** repeat a question at two knowledge cutoffs after all writes have finished.
- **Absent evidence** checks whether an unsupported question brings back unrelated sources.

### Scoring

Each call can return up to six sources. We compare sets of complete references, including versions. Returning an old revision instead of the expected revision costs both a miss and a false positive. Across the 24 answerable cases there are 52 target references. Recall counts hits out of 52. Precision counts hits out of all returned references across the 28 cases. An empty result has undefined precision. Complete cases contain every target. Exact cases also exclude unrelated sources. Abstentions count only the four unsupported questions.

| Retrieval method | Hits | Extras | Precision | Complete | Exact | Abstentions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **0.4.0 and 0.5.0 default recall** | **51/52** | **2** | **96.2%** | **23/24** | **21/24** | **4/4** |
| 0.3.0 default recall | 48/52 | 1 | 98.0% | 20/24 | 19/24 | 4/4 |
| 0.2.0 search, manual keyword | 44/52 | 8 | 84.6% | 20/24 | 16/24 | 4/4 |
| 0.2.0 search, whole question | 0/52 | 0 | — | 0/24 | 0/24 | 4/4 |
| 0.2.0 recall, whole question | 0/52 | 0 | — | 0/24 | 0/24 | 4/4 |

Both recent versions received the original questions via `m.recall(question, limit=6, as_of=cutoff)`. Version 0.4.0 recovered 11 of 12 bridge references and all references for corrections, late arrivals and deletions. One extra bridge result and one namesake caused its two false positives. Every returned revision was visible at the requested cutoff.

Version 0.2.0 used exact topics for recall and literal substrings for search. Both returned nothing for full questions, as expected on this fixture. For a more useful comparison we also gave search a hand-picked keyword per question. This assisted baseline found four of twelve bridge references and returned eight unrelated namesake matches.

**These are development results.** We froze the entries, operations, questions, keywords and expected references before scoring. We used aggregate results from this set to improve filtering and expansion in 0.3. The same fixture remains a regression check for 0.4. The [fixture test](../tests/test_untagged_bench.py) pins the original SHA-256 digest. Several cases share a scenario. This check measures source retrieval only. It cannot establish answer quality, summary quality or accuracy on unseen journals.

### Reproduce

Run the default retriever from the repository root. Add `--details` to inspect missing and extra source versions for every imperfect result.

```sh
PYTHONPATH=src python benchmarks/untagged.py --details
```

To reproduce the historical defaults, use a separate interpreter with [0.3.0](https://pypi.org/project/timem-core/0.3.0/). The `-I` flag keeps the local source tree off the import path.

```sh
python -m venv .venv/v030
.venv/v030/bin/python -m pip install timem-core==0.3.0
.venv/v030/bin/python -I benchmarks/untagged.py --details
.venv/v030/bin/python -I benchmarks/transfer.py
```

Only the [0.2.0 baseline](https://pypi.org/project/timem-core/0.2.0/) needs `--legacy`.

```sh
python -m venv .venv/baseline
.venv/baseline/bin/python -m pip install timem-core==0.2.0
.venv/baseline/bin/python -I benchmarks/untagged.py --legacy --details
```

## A second set of everyday questions

The [transfer check](../benchmarks/transfer.py) uses 36 fictional sources, one correction and 17 English, Chinese and mixed-language questions. Fourteen are answerable and three ask for absent evidence. The author had previously seen the retrieval implementation. The cases and expected revisions were fixed before the first run. This is an internal check of how well the rules transfer to different wording.

| Version, limit 6 | Targets recovered | Precision | Complete answerable sets | Exact answerable sets | Correct empty results |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.4.0 and 0.5.0 default | 16/20 | 16/21 | 11/14 | 8/14 | 2/3 |
| 0.3.0 default | 16/20 | 16/20 | 11/14 | 9/14 | 2/3 |

The default in 0.4.0 recovered the same number of targets as 0.3.0 and returned one additional unrelated reference. Both versions returned nothing on three answerable questions. During 0.3 development, the first run recovered 14/20 targets. Inspecting that run exposed a length threshold that dropped a three-character parcel number. Fixing it recovered the collection notice and the pickup. We kept the questions and targets unchanged.

A paraphrase of a lost-key question had almost no overlap with the note. Asking who gave someone a lamp returned records about a repair. Those records were related to the object but contained no answer. Treat a retrieved passage as a candidate to inspect.

```sh
PYTHONPATH=src python benchmarks/transfer.py
```

See also [the historical lookup benchmark](snapshots.md) for a separate 0.2 to 0.3 comparison of processor calls and latency.

## Offline cross-stream replay

From the timem checkout, run the [local check](../benchmarks/replay.py) with Python 3.9 or newer.

```sh
PYTHONPATH=src python benchmarks/replay.py --seed 7 --trials 64
```

A ticket reads a notice, which reads the most recent room assignment for its workshop during the previous 30 minutes. Each processor requests one hint. The fixture includes another topic, an expired observation and an event at the notice's exact start time.

Each trial evaluates the initial ticket, a late assignment, a correction, a move outside the window, a move back, a competing report and two deletions. The generator varies event times and whether an earlier fallback exists. After both deletions, the runner queries all eight past checkpoints again.

| Mode | Exact result and evidence path |
| --- | ---: |
| Immediately after each batch | 512/512 |
| Reconstructed later with `as_of` | 512/512 |

A plain Python reference scans the observed prefix using integer minutes. A check passes only if the ticket text and every ordered stream, source and revision in its trace match. The command emits per-phase counts as JSON and exits with an error on any miss. A [negative control](../tests/test_benchmark.py) demonstrates the check catches queries that ignore the knowledge cutoff.

These are repeatable checks of a single dependency pattern with variations. They measure correctness of replay and invalidation. They do not estimate success rates on independent conversations or throughput on a large database.

## Archived 0.2.0 results with structured facts

### Agent Memory Benchmark v1

This separate test supplied a predicate schema and structured facts. It measured the 0.2.0 SDK plus a custom adapter. Its scores do not measure untagged retrieval.

We ran the [upstream v1.0 scorer and dataset](https://github.com/memvara/memvara/tree/a92d2f8a1e056ec845a7a768844ab99ddba836cd/benchmarks/agent_memory) with strict matching. All five configurations received the same 262 synthetic observations and 100 questions in a single memory per system. The runner strips the answer key before calling each adapter. Each system produced identical answers on two runs.

| Correct answers | timem + adapter | memvara | memvara-anchored | vector-rag | naive |
| --- | ---: | ---: | ---: | ---: | ---: |
| Current state | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 |
| Temporal | 47/47 | 47/47 | 47/47 | 43/47 | 16/47 |
| Knowledge time | 7/7 | 7/7 | 7/7 | 7/7 | 3/7 |
| Contradictions | 5/5 | 5/5 | 5/5 | 5/5 | 3/5 |
| Provenance | 11/11 | 11/11 | 11/11 | 11/11 | 6/11 |
| Retrieval | 9/14 | 9/14 | 8/14 | 10/14 | 9/14 |
| Irrelevance | 6/6 | 3/6 | 5/6 | 3/6 | 3/6 |
| **Total** | **95/100** | **92/100** | **93/100** | **89/100** | **50/100** |

The temporal row covers historical state (27), changed values (11) and change dates (9). The separate knowledge-time row checks when information was available. Both memvara configurations and timem tied on these rows. The difference in overall scores came from retrieval and abstention.

The upstream runner supplied all four comparisons. We ran memvara 0.21.0 with its default and anchored adapters. The anchored run emitted `UnjoinedStoreWarning` because its graph walk found no joins and was inactive. The other baselines use a one-clock log with hashed TF-IDF and a latest-value dictionary respectively.

**Where timem struggled.** The adapter answered two of six multi-hop questions and seven of eight distractor questions. All five misses came from open retrieval. The vector baseline recovered one more of these questions. Each system saw structured observations, and 83 questions named a subject and predicate. A score here says little about extracting facts from raw conversation, recognizing images or writing a useful answer.

### What the adapter does

The [adapter](../benchmarks/timem_amb.py) uses the published predicate schema. It maps each subject and predicate to a topic. A new effective time creates a source. Competing reports with the same effective time share a revision chain for single-valued predicates. Multi-valued predicates can accumulate values.

- **timem** stores observations and revisions. The query passes the event cutoff to `end` and the knowledge cutoff to `as_of`. The audit API retains superseded reports.
- **The adapter** converts visible records into values, dates, sources or sets. For open questions, it tries a literal subject match, follows up to two edges and ranks paths by token overlap. This is application code outside the SDK. It can read all matching records up to 1,000 per query, which covers v1. No model or embedding service is involved.
- **Read cost.** The [upstream convention](https://github.com/memvara/memvara/blob/a92d2f8a1e056ec845a7a768844ab99ddba836cd/benchmarks/agent_memory/README.md#what-the-cost-columns-do-not-measure) counts one adapter query per question in `db_reads`. The timem adapter made 297 public SDK reads across 100 questions, reported as `usage.extra.sdk_read_calls`. That includes 100 searches, 171 exact reads and 26 version lookups. Open questions can scan the full segment index of this small corpus. Matching subjects in topic metadata limits the original records loaded to candidate paths.
- **Development disclosure.** We corrected the adapter after inspecting provenance errors. It now checks the revision log for the first report, including later retractions. Treat the figures as reproducible development results on a public dataset. The maintainers of another memory system authored this small suite.

### Reproduce the external run

We used a locally built timem-core 0.2.0 wheel, Python 3.13.13 and NumPy 2.5.2. The timem SDK and local replay check do not require NumPy. The external vector and memvara baselines use it. Start in this checkout. The following downloads the upstream benchmark into an isolated environment. No dataset is bundled here.

```sh
python3.13 -m venv .venv/amb
. .venv/amb/bin/activate
python -m pip install timem-core==0.2.0 numpy==2.5.2
export PYTHONPATH="$PWD/benchmarks"
git clone https://github.com/memvara/memvara.git .venv/amb/upstream
cd .venv/amb/upstream
git checkout --detach a92d2f8a1e056ec845a7a768844ab99ddba836cd
python -m benchmarks.agent_memory --system timem_amb:Timem \
  --system memvara --system memvara-anchored --system vector-rag --system naive \
  --match strict --compare --repeat-check
```

## Evaluating a complete assistant

For a product that adds a reader or model, [LongMemEval](https://arxiv.org/abs/2410.10813) includes cross-session questions, knowledge updates and temporal reasoning. [LoCoMo](https://aclanthology.org/2024.acl-long.747/) adds event summaries and multimodal conversation tasks. Measure retrieval separately from answer generation and report the model and context budget. Neither suite contributed to the scores above.
