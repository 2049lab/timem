# Finding the conversation behind an event

Can a short account of something that happened lead back to the session where it came up? [LoCoMo](https://github.com/snap-research/locomo/tree/3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376#data) annotates significant events per speaker and session. We use each event description as a query and check whether the returned turns include that session.

**This is a custom retrieval check.** The [original task](https://aclanthology.org/2024.acl-long.747/) evaluates generated summaries. A session hit here may land on an unrelated sentence. It cannot establish that a particular turn supports a claim, that the retrieved evidence is complete or that the system understood the sequence of events.

## Protocol

The [runner](../benchmarks/events.py) uses all ten conversations from the pinned release. The same conversation histories appear in our [QA retrieval tests](public.md). The protocol was fixed before running 0.5.0 on these event queries. This check uses a separate set of event annotations and reads no QA fields.

- **Check the labels.** All 272 sessions have matching annotation dates. Of 669 event entries, one is blank. Two descriptions each occur under both speakers in the same session. Counting each distinct nonempty description once per session leaves 666 queries. Sessions without events remain searchable.
- **Index the turns.** Each conversation gets an independent memory with one source per turn. The 5,882 inputs contain speaker names and original messages, with opaque keys. The second run appends 1,226 supplied `blip_caption` strings to the corresponding turns. No images, session IDs, dialogue IDs, image search terms, event labels or summaries are indexed.
- **Search the entire history.** Session times are treated as UTC. A microsecond per turn preserves order within a session. Each call to `recall` gets the original description, a limit of five turns and the same cutoff at the end of that conversation. The target date never selects the search window. This is retrospective lookup. Later references can compete with the annotated session.
- **Score sessions.** The evaluator maps returned keys to sessions outside the SDK. A query scores one hit if any selected turn is from the annotated session. Session precision divides hits by the number of distinct sessions returned, counting each session at most once per query. Other sessions may mention the same event.

## Results

| Version | Input | Hits | Hit rate | Returned sessions | Session precision |
| --- | --- | ---: | ---: | ---: | ---: |
| 0.4.0 | Dialogue | 607/666 | 91.14% | 1,746 | 34.77% |
| 0.4.0 | Dialogue and captions | 612/666 | 91.89% | 1,763 | 34.71% |
| 0.5.0 | Dialogue | 607/666 | 91.14% | 1,746 | 34.77% |
| 0.5.0 | Dialogue and captions | 612/666 | 91.89% | 1,763 | 34.71% |

Uniformly drawing five different turns per query gives an expected **16.92%** hit rate. The runner computes this exactly using each dialogue length and the size of the annotated session.

**Both versions scored the same.** Adding captions increased the total by five hits and 17 returned sessions, with a small drop in session precision. The caption run missed 54 annotated sessions and returned an average of 2.65 sessions per query. Even when the correct session is present, finding the exact supporting statement remains a separate task.

## Reproduce

The script checks the file SHA-256 and the counts above. Download the pinned file once into the ignored build directory. Both input variants run locally without a model.

```sh
mkdir -p build/locomo
curl -fL https://raw.githubusercontent.com/snap-research/locomo/3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376/data/locomo10.json -o build/locomo/official.json
PYTHONPATH=src python benchmarks/events.py build/locomo/official.json

python -m venv .venv/v040
.venv/v040/bin/python -m pip install timem-core==0.4.0
.venv/v040/bin/python -I benchmarks/events.py build/locomo/official.json
```
