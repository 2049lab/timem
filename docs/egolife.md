# EgoLifeQA from a week of subtitles

Can a reader answer a question using only evidence available by the time it was asked?
This replay covers all **500 questions** for the `A1_JAKE` release in
[the pinned EgoLife dataset](https://huggingface.co/datasets/lmms-lab/EgoLife/tree/143fb319be7aa5ae210c936bf4f0f3a86092afb0).
It uses the supplied captions and transcripts. The score measures retrieval plus a
separate multiple-choice reader. The [original EgoLife study](https://arxiv.org/abs/2503.03803)
also studies video understanding. Its video scores have different inputs.

## Prepare the evidence

Run from a checkout with TiMem installed. Only the first command downloads files.
Choose a fresh destination and keep the data and generated rows out of version control.

```sh
python benchmarks/fetch_egolife.py build/egolife
python benchmarks/egolife.py build/egolife > build/contexts.jsonl
```

The [downloader](../benchmarks/fetch_egolife.py) fetches 150 SRT files and one QA JSON
from a fixed revision, checks their combined SHA-256 digest and installs them together.
It leaves an existing directory untouched. No upstream code runs. The
[dataset card](https://huggingface.co/datasets/lmms-lab/EgoLife/blob/143fb319be7aa5ae210c936bf4f0f3a86092afb0/README.md)
lists the MIT license.

| Stream | Files | Nonempty cues | Groups in the week |
| --- | ---: | ---: | ---: |
| Dense captions | 76 | 71,724 | 6,150 |
| Speech transcripts | 74 | 56,640 | 5,286 |

[Replay](../benchmarks/egolife.py) keeps the first line of each speech cue and joins
caption lines. File day and hour plus SRT offsets set each interval on a synthetic UTC
clock starting on January 1, 2000. Each stream groups cues by the 30-second interval
containing their **end**. A cue ending at exactly 12:00:30 enters the next group.
The group becomes observable when its last cue ends.

Questions run chronologically. The cutoff discards fractional seconds. A group ending
at or before that cutoff is eligible. These rules can withhold an already finished
cue if another in its group ends later. The final question sees 11,435 of 11,436 groups.
This simulates availability from the supplied timestamps. A caption author may have
used information beyond the clip.

Only `question_chinese` drives retrieval. The replay calls
`memory.recall(query, as_of=when, limit=12, budget=3600)` and writes one JSON object
per question. Each row has an `id`, cutoff `at`, `question`, `context`, source addresses
and a count of groups already ingested (`seen`). The budget caps the overview at
3,600 characters. The source list can include passages shortened in the overview.

## Answer and score

Bring a reader of your choice. The repository makes no model requests in these scripts.
Join contexts to `EgoLifeQA_A1_JAKE.json` by `id` and `ID`. At answering time give the
reader the Chinese question, the retrieved context and the original Chinese options
(`choice_a_chinese` through `choice_d_chinese`) in A–D order. Keep the answer key,
rationale, keywords and target times out of both retrieval and generation. Record the
reader version, prompt and decoding settings alongside a reported score.

The function `reader_input(row, question)` in the replay script builds the exact
system and user messages used in the [development comparison](experiments.md).
Here `row` is a line from the context file and `question` is the matching JSON
object from the dataset. To measure the reader alone, replace only `row["context"]`
with the empty string before calling the function. These messages contain public
dataset material. Choose an authorized reader and keep the raw outputs local.

Save one answer per line in `build/predictions.jsonl`. A fictional example follows.

```json
{"id":"example-1","prediction":"B"}
```

```sh
python benchmarks/score_egolife.py build/egolife build/predictions.jsonl
```

The [scorer](../benchmarks/score_egolife.py) compares one option letter to the original
answer, ignoring case and surrounding whitespace, periods or asterisks. Missing rows
and invalid answers count as incorrect. Duplicate or unknown IDs stop scoring.
Accuracy is the number correct divided by all 500 questions. There is no LLM judge.
