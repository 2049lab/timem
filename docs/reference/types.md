---
description: Identify TiMem revisions, read evidence coordinates and follow processor citations in timem-core 0.9.0.
---

# Types and citations

A `Ref` identifies a source revision. A `Link` adds a segment number. A locator points inside the source. For an excerpt, keep the passage's link and locators together with the cutoff used to read it.

## Identity

| Type | Fields | Meaning |
| --- | --- | --- |
| `Ref` | `user: str`, `stream: str`, `source: str`, `version: int` | Exact local revision accepted by `get` and `content`. |
| `Link` | `ref: Ref`, `part: int` | One segment of that revision. Parts start at zero. `segment.link` constructs this pair. |
| `Event` | `ref`, `at`, `end`, `observed_at`, `text`, `topic`, `uri`, `data`, `deleted` | The journal record. `data` can include recognition results. `deleted=True` marks a tombstone. |

User, stream, source and topic labels must contain a non-whitespace character. The label `"*"` is reserved and labels cannot contain a null character. Returned times are timezone-aware UTC datetimes.

## Change

```text
Change(stream, source, revision, at=None, end=None, observed_at=None,
       text="", topic=None, uri=None, data=None, deleted=False,
       content=None, want=())
```

[`ingest`](./journal.md#ingest) accepts a `Change` or a mapping with the same fields. The handle supplies the user. `revision` is an upstream integer in the range `0 <= revision < 2**63`.

- A live record requires `at`. Supply the complete revised payload, including any `data`, `content` bytes and `want` result names to retain.
- A tombstone supplies `stream`, `source`, `revision`, `deleted=True` and optionally `observed_at`. Omit the live payload and event times.

## Evidence

| Type | Fields to use |
| --- | --- |
| `Segment` | `ref` and `part` identify a hit. `text` is its searchable description, `topic` its optional grouping label and `status` one of `ready`, `pending` or `uncertain`. |
| `Point` | `stage`, `text` and `locator` identify a specific claim, turn or measurement in `segment.points`. |
| `Passage` | `link`, `at`, `text`, `locators` and `truncated` describe the excerpt that reached the overview. The locators can be more precise than `segment.locator`. |
| `Interpretation` | `model` and `state` record a model proposal. `evidence` and optional `previous` link to the supporting segments. |

`segment.at` and `segment.end` cover the whole source. `segment.interval` is the evidence time range used for window filters. `segment.recording` is an optional grouping identifier for related media tracks. `segment.basis` contains links to earlier evidence cited by the processor.

## Episodes and stories

| Value | Meaning |
| --- | --- |
| `Episode` | A group of `segments` with `id`, `topic`, `at`, `end`, `phase` and optional `interpretation`. `summary` is a display string. |
| `Story.episodes` | Time-ordered episodes. `Story.topic` on a query result holds the query, falling back to the filtered topic or an empty string. |
| `Story.id`, `Story.current` | A memory identifier and its latest supported episode, if available. [`recall`](./reading.md#recall) returns a query story with an empty ID and no current episode. |
| `Story.overview`, `Story.passages` | Rendered text and the ordered excerpts behind it. `highlights` holds their links. |
| `Story.sources` | Distinct `Ref` values from all returned episode segments, in first appearance order. |
| `Story.truncated` | For `recall`, retrieval or overview clipping. For `memories`, a bounded history. Check each `Passage.truncated` separately. |

[Curated documents](../knowledge.md) return `KnowledgePage` from `timem.knowledge`. A page has `ref`, `item_id`, `library`, `title`, `text`, `aliases` and versioned `related` and `backlinks` references.

## trace and locate

```text
trace(segment, *, user_id=None, as_of=None, limit=20) -> list[Segment]
locate(segment, *, user_id=None, as_of=None) -> dict[str, Any]
```

Pass the original `Segment` to both methods. To resolve a `Passage`, match its `link` against `segment.link` in the same story.

```python
from timem import Memory

cutoff = "2025-04-10T08:00:00Z"
turns = [
    {"role": "user", "content": "Which port?"},
    {"role": "assistant", "content": "Use port 8443."},
]

with Memory(user="ops") as journal:
    ref = journal.add(messages=turns, source="review-4",
                      at=cutoff, observed_at=cutoff)
    story = journal.recall("8443", as_of=cutoff)
    passage, = story.passages
    hit, = story.episodes[0].segments
    assert hit.link == passage.link
    assert journal.trace(hit, as_of=cutoff) == [hit]
    assert journal.get(ref, as_of=cutoff).data["messages"] == turns
    print(journal.locate(hit, as_of=cutoff))
    print(passage.locators)
```

```text
{'stream': 'chat', 'source': 'review-4', 'version': 1, 'locator': '$.messages'}
('$.messages[0].content', '$.messages[1].content')
```

`trace` follows `basis` links breadth-first and includes the root in its limit of 1–1,000 segments. A hit with no cited history returns just itself. A missing link raises `KeyError`. A different projection under the same link raises `Conflict`.

`locate` verifies the hit in the selected snapshot. For a direct write it returns the local address shown above. For [typed imports](../integrations.md#ingest-typed-items-or-segments) it returns upstream coordinates such as `item_id`, `locator`, `path` and, when available, `block` and `blob_id`. A host can use these to open the authorized original. Built-in `$.text` denotes top-level event text, while `$.messages[1].content` points inside `event.data`. Custom processors may define other locator formats.

## Retrieval pipeline

```text
RetrievalPipeline(recall="hybrid", ranking="default", candidates=None,
                  ranker=None, prefer_stages=())
```

Import `RetrievalPipeline` and `RankedCandidate` from `timem`. A pipeline can be the journal default or a [per-query override](./reading.md#ranking-options). [Prepared passage retrieval](../retrieval-pipeline.md#prepared-passages) accepts a pipeline for each request.

| Field | Contract |
| --- | --- |
| `recall` | `"hybrid"` allows the journal's optional similarity scorer in `recall`. `"text"` skips it. `search` uses text in either mode. |
| `ranking` | `"default"`, `"recent"` or `"fusion"`. Applied before stage preferences. |
| `prefer_stages` | Ordered, unique stage names. Each segment gets the best matching priority across its points. Unmatched segments follow. Ties preserve the named order. |
| `candidates` | Callable taking `(query, visible)`. Return an ordered subset of unique visible IDs. An empty result ends retrieval. |
| `ranker` | Callable taking `(query, rows)` after built-in ordering. Return every supplied ID exactly once in the desired order. |

For a journal, `visible` is a read-only mapping of all segment IDs in the filtered snapshot to source version strings. Constructing it enumerates the scope. Each ID encodes `[stream, source, part]` as JSON and is local to that read. A shortlist restricts matches. Its order is available to the ranker through `candidate_rank`.

`rows` is a tuple of immutable `RankedCandidate` values. `item` is the ID, `at` is a UTC timestamp string and `stages` lists the stage labels. `candidate_rank`, `text_rank`, `vector_rank` and `fusion_rank` are one-based. Missing candidate, text or vector ranks are `None`. Journal callbacks run synchronously and cannot re-enter `Memory`.

`RetrievalPipeline.from_config(mapping)` accepts the three built-in settings `recall`, `ranking` and `prefer_stages`. `RetrievalPipeline.from_json(value)` accepts a JSON string of up to 1,024 characters. `pipeline.to_config()` returns a mapping and raises `ValueError` if either Python callback is present.

## Processor inputs and outputs

| Type | Contract |
| --- | --- |
| [`Stream`](../processors.md) | Associates a name and input kind with rules, an optional processor, a read policy and a version. |
| `Processor` | Callable taking `(event, context)` and returning one `Finding` or an iterable. An empty iterable yields a pending segment. |
| [`Context`](../processors.md#read-only-useful-context) | `default()` runs built-in processing. `history()` and `recall()` return earlier `Hint` values under the stream's read policy. |
| `Hint` | Bounded view with `link`, `at`, `end`, `topic`, `text` and `status`. |
| [`Finding`](../processors.md#cite-only-the-evidence-a-finding-uses) | `text` plus optional `topic`, `locator`, `points`, `status`, `citations` and `span`. A span is a pair of offsets in seconds from the source start. |
| [`Recognizer`](../media.md) | `Recognizer(version, run, requires=("content",))` declares the inputs needed to derive a result. |
| [`Model`](../models.md) | `Model(version, generate)` calls `generate(prompt, image_bytes_or_none)` for text. |

`Finding.citations=None` cites all links read during that processor invocation. Supply a tuple of links from those reads to cite a subset, or `()` to cite none. This changes displayed evidence only. Read permissions and dependency tracking still apply to all reads.

## JSON

`from timem import to_json` exposes a serializer for journal results. `to_json(story)` returns a JSON string with UTC timestamps, nested evidence, `sources`, `current_id` and each episode's `summary`. To reopen a source, reconstruct `Ref(**payload["sources"][0])` from a decoded, nonempty result and select the same user. Raw bytes and `KnowledgePage` require separate handling.

[Value definitions and serialization in 0.9.0](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/model.py) · [Processor context](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/context.py) · [Retrieval types](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/retrieval.py)
