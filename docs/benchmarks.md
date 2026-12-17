# Testing temporal memory

Two checks answer different questions. The external benchmark asks which fact held at a given time. The local replay check asks whether a change to one stream repairs the downstream story and preserves past snapshots.

## Agent Memory Benchmark v1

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
python -m pip install . numpy==2.5.2
export PYTHONPATH="$PWD/benchmarks"
git clone https://github.com/memvara/memvara.git .venv/amb/upstream
cd .venv/amb/upstream
git checkout --detach a92d2f8a1e056ec845a7a768844ab99ddba836cd
python -m benchmarks.agent_memory --system timem_amb:Timem \
  --system memvara --system memvara-anchored --system vector-rag --system naive \
  --match strict --compare --repeat-check
```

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

## Evaluating a complete assistant

For a product that adds a reader or model, [LongMemEval](https://arxiv.org/abs/2410.10813) includes cross-session questions, knowledge updates and temporal reasoning. [LoCoMo](https://aclanthology.org/2024.acl-long.747/) adds event summaries and multimodal conversation tasks. Measure retrieval separately from answer generation and report the model and context budget. Neither suite contributed to the scores above.
