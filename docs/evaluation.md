# Can a memory change without rewriting the past?

A pianist practises at 60 beats per minute. A transcription puts the next session at 96. Later, the pianist plays through at 76. Then the transcript is corrected to 69. A reader looking back before the correction should still find 60, 96 and 76. Today's evidence should show 60, 69 and 76, with the same three sessions.

The [evolution benchmark](../benchmarks/evolution.py) also moves a pedal mistake from the pianist to a sibling, delivers a puncture photo three days late, then deletes it. The patch and the rest of that ride should survive. These cases test what belongs together, which version is visible and whether a question can recover its evidence.

**This is a development fixture.** The data and answer key were frozen before scoring. After the first 0.5.0 prototype run, the developer reviewed the examples and used them while iterating on the grouping algorithm. Treat the results as a regression comparison. A blind test would need an unseen journal.

## Reproduce

From the checkout, use Python 3.9 or later. No model, network or credentials are needed for the local run.

```sh
PYTHONPATH=src python benchmarks/evolution.py --details
python -m pytest -q tests/test_evolution_bench.py
```

To compare with the previous SDK, run the **same script** against an isolated installation. The `-I` flag excludes the checkout from the import path.

```sh
python -m venv .venv/v040
.venv/v040/bin/python -m pip install timem-core==0.4.0
.venv/v040/bin/python -I benchmarks/evolution.py --details
```

The fixture SHA-256 is `4efd505c70b663fc07e557f0fc05e1f1e57ec1981107bc138ea01d1b1e848755`. The journal, arrival times, edits, group assignments, cutoffs, retrieval limit, questions and expected source revisions were fixed before the first run. The runner refuses a changed fixture. The hash covers the fixture only. Keep the runner revision with any results.

## What goes in

One fictional bilingual journal holds 56 sources across eight streams. They include 12 photos, five videos, eight audio records, seven activities, a sensor sample series, 12 chat entries, six notes and five documents. The test supplies captions or transcripts for interpreted media. Three bare media references stay pending. No files are decoded.

The SDK gets opaque source keys, native payloads and two clocks. Independent observations always have distinct keys. Only a revision of an existing source reuses its key. No topics, group identifiers, person tags, query keywords or answer fields are provided. The `--details` output maps predictions back to fixture rows. For instance, `24@2` means the second revision of row 24.

All 60 writes run in observation order, including three late arrivals, two replacements and two deletions. After the last write, the runner asks what was known at 23:59 UTC on June 2, 5, 6, 7 and 8 of 2024. The [tests](../tests/test_evolution_bench.py) reopen a disk journal and compare each snapshot with a fresh journal that never received the later writes.

## How scoring works

- **Episodes.** Take every unordered pair of source revisions inside each episode from `timeline(limit=100)`. A correct link places two observations from the same occurrence together. Mixing concurrent activities adds false links. Splitting an activity misses links.
- **Continuity.** Repeat the comparison for `memories(limit=100)`, counting only pairs whose events occurred on different dates. Combining evidence within one session earns no credit here. Version 0.4.0 has no equivalent listing.
- **Evidence.** Ask 29 natural questions with `recall(question, as_of=cutoff, limit=5)`. Across 20 answerable questions there are 36 target references. A complete result contains all targets. An exact one has no extras. The other nine questions require an empty set, including questions asked before an arrival or after a removal.
- **Visibility.** Compare the full user, stream, source and version against an independent replay of the fixture. Using a stale revision costs a miss and an extra. The report also counts duplicate memberships, links between the two piano histories or between the commute and the brother’s race, and invisible query results.

Precision is hits divided by returns and recall is hits divided by targets. F1 is twice the hit count divided by the sum of returns and targets. Counts are pooled over the five snapshots or the 29 questions. An undefined rate is `null`. Group scores count pairs once per snapshot, so larger groups and longer-lived observations carry more weight. The 237 visible source instances come from the same journal at different cutoffs.

## Results

The time-only baseline sees exactly the visible sources and groups adjacent observations at most two hours apart, ignoring content. It joins every correct pair along with 390 unrelated ones. The SDK runs use the default configuration.

| Episode method | Correct pairs | Extra pairs | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Two-hour gap | 128/128 | 390 | 24.7% | 100% | 39.6% |
| 0.4.0 timeline | 36/128 | 4 | 90.0% | 28.1% | 42.9% |
| 0.5.0 timeline | 73/128 | 13 | 84.9% | 57.0% | 68.2% |

**Episode recall rose from 28.1% to 57.0%, while precision fell from 90.0% to 84.9%.** Three mistakes account for the 13 extra pairs across snapshots. The algorithm joined a station detour to a lost dog notice five times, a puncture repair to a tent repair four times, and a donation to a photo of cats four times.

**Across days**, 0.5.0 linked 231 of 512 target pairs with zero extras, giving 100% precision, 45.1% recall and 62.2% F1. The final snapshot grouped the three tempo readings together and placed the corrected pedal mistake with the sister’s playing. It split the cycling history. The bridge closure and reopening stayed together, but the orchard detour became a separate memory. Same-day mistakes do not enter this cross-day score.

Both listings on 0.5.0 included all 237 visible source instances, with zero stale sources or duplicate memberships. At all five cutoffs, the reopened journal returned the same episodes and memories as a fresh replay through that date.

| Evidence method | Hits | Extras | Precision | Recall | Complete | Exact | Correct empty |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.4.0 recall | 24/36 | 51 | 32.0% | 66.7% | 14/20 | 3/20 | 3/9 |
| 0.5.0 recall | 24/36 | 51 | 32.0% | 66.7% | 14/20 | 3/20 | 3/9 |

The grouping change left retrieval scores unchanged. Both versions returned only visible references. The question about the rear tyre illustrates why this is only part of the test. After the photo was removed, retrieval returned a wheelbarrow maintenance document. It respected the deletion and still failed to abstain.

One author chose the group boundaries and evidence sets. The same event can contribute to several questions. The scores measure source selection and grouping only. They cannot establish transcription quality, summary accuracy, a person’s identity or performance on an unseen population. See [event lookup on LoCoMo](events.md) for a comparison on external annotations.
