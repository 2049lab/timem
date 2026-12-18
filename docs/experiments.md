# How much evidence survives a week, a correction or a change of mind?

All comparisons here use [f72fbac](https://github.com/2049lab/timem/tree/f72fbacf52f70f247947dd1d8389e69058f62052)
as the earlier SDK. We used these results during development. They describe the
examples below and have no held-out guarantee. Each question has its own metric.

## Does the system keep two moments separate?

In the [bilingual journal](evaluation.md), every observation has a timestamp
and a stable source, with no supplied topic. We compare pairs across five
snapshots. A single write can affect several snapshots. The same language
model proposed links for each SDK, using that SDK's own prompt and evidence
selection. The rules column uses the new SDK without a model.

| Grouping | Earlier + model | Current + model | Current rules |
| --- | ---: | ---: | ---: |
| Episode pair F1 | 88.14% | 93.13% | 69.52% |
| True episode pairs / 128 | 104 | 122 | 73 |
| Extra episode pairs | 4 | 12 | 9 |
| Cross-day pair F1 | 84.55% | 95.21% | 61.62% |
| True cross-day pairs / 512 | 375 | 487 | 228 |
| Extra cross-day pairs | 0 | 24 | 0 |
| Exact source revisions retrieved / 36 | 26 | 25 | 24 |
| Extra revisions returned | 60 | 58 | 53 |

More true links came at a cost. Forcing a separate episode at every
continuation split one occurrence too aggressively. We now decide which history
continues and whether the occurrence itself continues separately. Enforcing
literal quotes and refusing conflicting identifiers also lost some true links.
With the final checks the model-assisted run retrieved fewer target revisions
than the earlier run. Grouping accuracy alone cannot predict answer quality.

On [271 interleaved chat messages](dialogue.md) the rules alone changed episode
pair F1 from 23.29% to 31.55%. The current run contained 812 correct pairs and
1,767 false pairs. The messages had been scored with the earlier release and
are now development data.

## Can a note find yesterday's photo?

The [photo replay](revisit.md) uses 48 COCO images, six albums, a next-day
note per image and the same cached Qwen3-VL-2B descriptions in both runs.
No image, answer key or question goes to the linking model. An incorrect
merge can contribute many pairs because we count the full cross-product.

| Grouping | Correct | Extra | Missed | F1 | Isolated correct pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Earlier + model | 42 | 148 | 6 | 35.29% | 9/48 |
| Current + model | 33 | 5 | 15 | 76.74% | 28/48 |
| Current rules | 36 | 124 | 12 | 34.62% | 9/48 |

The new model-assisted run missed nine additional true links. It made 143
fewer false ones. A rare object, a person's name or a plausible quote can
still be misleading.

## Can you recover the right moment?

- [Real video and speech](realworld.md) starts from three public recordings.
  A shared recording URI improved joint recovery of both tracks from 2/125
  to 19/125. A nearest-frame clock still gave slightly better episode F1.
- [One hundred days of readings](retention.md) shows four target states
  in a bounded overview and verifies the links before and after corrections.
  Both versions recover all three old repair details. The newer overview is longer.
- [EgoLifeQA](egolife.md) covers all 500 questions from a week of supplied
  captions and transcripts. The same reader saw at most 12 segments and 3,600
  overview characters. Only a correct option letter scores a point.

| EgoLifeQA | Earlier | Current |
| --- | ---: | ---: |
| Event recall | 61/126 | 61/126 |
| Entity log | 56/125 | 54/125 |
| Relation map | 42/125 | 44/125 |
| Task master | 35/63 | 34/63 |
| Habit insight | 30/61 | 32/61 |
| **All questions** | **224/500 (44.8%)** | **225/500 (45.0%)** |

There were 27 gains and 26 losses. An intermediate build that allowed synchronized
continuous tracks but lacked single rare cue recovery scored 231/500. The final
change lets a single distinctive clue survive a long question. It helped paired
recovery in the video replay and hurt this reader. The one-question net gain
over the earlier SDK provides little evidence of a general QA improvement.
Neither side had missing or invalid predictions. This test starts from text
observations and cannot be compared directly to systems reading the video.

## Reproduction notes

For the two grouping experiments, use a `Model` with a text callback returning
the provider's JSON string. The callback saw the SDK prompt in the user
message. The system message was “Follow the task. Return a single JSON object
only.” Use the same model on both checkouts. Supply the caption model
separately for the photo experiment. From the root, add `benchmarks` to
`PYTHONPATH` along with the selected SDK's `src` directory.

```python
from timem import Memory, Model

def compare(generate, captions, photos, notes):
    import evolution
    import revisit

    writer = Model("pinned-text-reader", generate)
    with Memory(model=writer) as memory:
        evolution.ingest(memory)
        journal = evolution.evaluate(memory)
    albums = revisit.run(photos, notes, captions, judge_model=writer)
    return journal, albums
```

The development run used `deepseek-v4.1-flash-1214` at temperature zero
for linking and, separately, as the EgoLifeQA reader. The latter used
`reader_input` from the [replay script](../benchmarks/egolife.py). The SDK
did the retrieval with local rules on this task. Requests with identical model,
system message and user message reused the same response. Model availability
and generated text can vary. These runs have no model-based grader. Only use
an external model when authorized to transmit the relevant observations.
