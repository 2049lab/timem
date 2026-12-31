---
description: Read exact journal revisions, search visible segments and assemble time-ordered stories with timem-core 0.9.0.
---

# Reading memory

Use `get` for one version, `versions` for an audit and `search` for individual matches. For grouped results, `recall` answers one query, `memories` returns separate histories and `timeline` browses a time window.

## Snapshot rules

`as_of` is an inclusive cutoff. It defaults to the current time. A revision must have been observed and its source must have finished by then. The following example records an 08:00 event at 08:15 and corrects it at 09:00.

```python
from timem import Memory

start = "2025-04-10T08:00:00Z"
seen = "2025-04-10T08:15:00Z"
corrected = "2025-04-10T09:00:00Z"

with Memory(user="ops") as journal:
    first = journal.add("Gateway timeout 30 s", source="cfg-7",
                        at=start, observed_at=seen)
    fixed = journal.update(first, text="Gateway timeout 45 s",
                           observed_at=corrected)

    assert journal.search("timeout", as_of=start) == []
    hit, = journal.search("timeout", as_of=seen)
    assert hit.ref == first
    assert journal.get(first, as_of=corrected).text == "Gateway timeout 30 s"

    story = journal.recall("timeout", as_of=corrected)
    assert story.sources == (fixed,)
    print(story.overview)
    print([e.ref.version for e in journal.versions(first, as_of=corrected)])
```

```text
2025-04-10 08:00  Gateway timeout 45 s
[1, 2]
```

The overview shows evidence time. The correction changes the visible text while the event stays at 08:00.

- **Exact reads** test each requested version against the cutoff. Superseded versions remain available.
- **Search and grouped reads** select the latest revision observed by the cutoff for each source. A tombstone or an unfinished replacement hides the source, including the earlier version.
- **Window filters** use inclusive overlap with `Segment.interval`. A short clip inside a longer source becomes visible only after the source finishes.

Use the same `as_of` and user when following [citations](./types.md#trace-and-locate). See [snapshot reconstruction](../snapshots.md) for replay behavior.

## get, versions and content

```text
get(ref, *, user_id=None, as_of=None) -> Event
versions(ref, *, user_id=None, as_of=None) -> list[Event]
content(ref, *, user_id=None, as_of=None) -> bytes
```

| Method | Result | When absent |
| --- | --- | --- |
| `get` | The exact revision, including a tombstone with `deleted=True`. | `KeyError` |
| `versions` | All eligible revisions in ascending version order. The supplied `ref.version` does not cap the list. | `[]` |
| `content` | Original bytes supplied via `content=` for that revision. A URI or host blob ID alone is insufficient. | `KeyError` |

## search

```text
search(query="", *, user_id=None, topic=None, stream=None, start=None,
       end=None, as_of=None, limit=20, literal=False, pipeline=None,
       ranking=None, reranker=None) -> list[Segment]
```

By default, an empty query lists visible segments by descending source finish time. A text query first looks for a case-insensitive substring in the topic, segment text and point texts, in the same order of recency. When that finds nothing, a multi-term query can fall back to ranked cue matches. Set `literal=True` to disable the fallback.

`topic` and `stream` are exact filters. `search("gateway")` looks for text, while `search(topic="gateway")` selects the label. No matches return `[]`.

## recall

```text
recall(query="", *, user_id=None, topic=None, stream=None, as_of=None,
       start=None, end=None, limit=50, gap=timedelta(hours=2),
       budget=None, pipeline=None, ranking=None, reranker=None) -> Story
```

Ranks evidence, can include related segments, then presents episodes in time order. `limit` bounds selected segments. `budget` bounds the overview in characters and defaults to 2,000. The full evidence in `episodes` can be longer. `truncated` signals clipped retrieval or an abbreviated overview.

Use `story.passages` for excerpts with source locations. `story.sources` includes all selected source revisions, even when an excerpt did not fit. A query story has `id == ""` and `current is None`. With no matches, `episodes == ()` and `overview == ""`.

## Ranking options

`search` and `recall` accept the same three options. The [configuration example](./index.md) shows how to override a journal's defaults for one read.

| Argument | Effect |
| --- | --- |
| `pipeline` | Replaces the handle's [`RetrievalPipeline`](./types.md#retrieval-pipeline) for this call. Pass `RetrievalPipeline()` to use the built-in defaults. |
| `ranking` | Overrides only the named ordering strategy. `"default"` keeps the retrieval order, `"recent"` sorts by descending source finish and `"fusion"` uses reciprocal rank fusion. Stage preferences still apply. |
| `reranker` | A callable taking one `Segment` and returning a finite number. Higher scores come first. Ties preserve the preceding order. Choose either `reranker` or `pipeline.ranker`. |

For example, `journal.search("timeout", ranking="recent", reranker=lambda hit: hit.status == "ready")` puts ready hits first. With no stage preferences, recency breaks ties.

A non-default ordering, stage preference or custom ranker requests a candidate pool of `min(1000, max(64, 3 * limit))` before applying the final limit. Older matches outside this pool cannot be promoted. `recall` allocates the overview budget in rank order, then renders the selected evidence chronologically.

The journal applies an optional candidate shortlist before matching. Custom ordering or a shortlist also prevents `recall` from adding history after selection. `timeline` and `memories` keep their own ordering.

## memories

```text
memories(query="", *, user_id=None, as_of=None, limit=20) -> list[Story]
```

Returns up to `limit` distinct memories. An empty query orders them by most recent source finish. A text query selects memories by ranked evidence. Each story can include earlier and later evidence from the same memory beyond the matching segment.

Use `story.id` to distinguish histories and `story.current` for the last supported episode. Pending, uncertain and reference episodes do not replace it. If none qualify, `current` is `None`. A history with more than 1,000 segments returns a bounded selection with `truncated=True`. No matches return `[]`.

## timeline

```text
timeline(*, user_id=None, start=None, end=None, topic=None, stream=None,
         as_of=None, limit=100, gap=timedelta(hours=2)) -> list[Episode]
```

Selects the most recent `limit` matching **segments**, then groups them into episodes, oldest first. The episode count can be lower than `limit`. A custom `gap` changes how the selected evidence is grouped for display. Stored histories stay intact. No matches return `[]`.

## visualize

```text
visualize(*, user_id=None, as_of=None, limit=500) -> str
```

Returns a self-contained HTML snapshot of recent visible evidence. The caller decides where to save or display it. Treat the HTML as private journal data.

## Errors

| Exception | Typical cause |
| --- | --- |
| `PermissionError` | The selected user differs from a bound handle or a reference belongs to another user. |
| `KeyError` | An exact revision, stored payload or traced link is unavailable at this cutoff. |
| `Conflict` | A segment changed since the read. Reread it before tracing or locating it. |
| `TypeError` | A non-string query, a pipeline of the wrong type or a non-callable reranker. |
| `ValueError` | An unknown ranking, invalid candidate IDs, conflicting rankers or a non-finite score. |
| `ValueError` | An offset-free timestamp, a `limit` outside 1–1,000 on the bounded methods above, a negative `gap` or a `budget` other than `None` or a positive integer. |

[Journal ranking](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/search.py) · [Read methods in 0.9.0](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/memory.py) · [Story construction](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/evolution.py)
