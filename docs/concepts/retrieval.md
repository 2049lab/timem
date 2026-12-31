---
description: Choose a TiMem read method, follow excerpts to the original revision and check the limits on returned evidence.
---

# Search, recall and memories {#search-recall-and-memories}

All three methods read the same [snapshot](time.md) when given the same user and `as_of`. Choose the return type that fits your task.

## Choose a read {#choose-a-read}

| Task | Call and return type | Default `limit` |
| --- | --- | --- |
| Find matching segments | `search("RX17")` → `list[Segment]` | 20 segments |
| Gather evidence for one question across memories | `recall("RX17")` → `Story` | 50 segments before grouping |
| Follow a subject across episodes | `memories("RX17")` → `list[Story]` | 20 histories |

By default, **search** looks for a case-insensitive substring and returns the newest literal matches first. If a multi-term query misses, TiMem can rank direct word matches. Use `literal=True` to disable that fallback. Use `topic=` for an exact topic filter.

**Recall** ranks evidence and can bring in related segments, including neighboring turns. It presents excerpts in event order. Even when the result covers one memory, this query-specific `Story` has no memory ID and its `current` is `None`.

**Memories** ranks histories by matching evidence. Without a query, it returns the most recent histories first. A match opens the history, so its other episodes can contain different words. Read [how episodes form](memory.md) to interpret `current`.

## Rank results {#rank-results}

Suppose a stream marks approved changes as `decision`. Import `RetrievalPipeline` from `timem` and set `policy = RetrievalPipeline(ranking="recent", prefer_stages=("decision",))`. With `m.search("RX17", pipeline=policy, limit=1)`, a segment containing a decision outranks a newer suggestion. Among decisions, the latest source end time wins.

- `Memory(pipeline=policy)` sets the default for `search()` and `recall()`. A per-call `pipeline=` replaces that default. `ranking=` changes only the base ordering. `timeline()` and `memories()` keep their own order.
- Reranking requests up to `min(1000, max(64, 3 * limit))` candidates before applying the page limit. A preference cannot promote an absent segment. It applies to the entire segment, so check the relevant point before citing it.
- `recall()` gives higher-ranked evidence priority in the excerpt budget and displays the excerpts in time order. Changing the [ranking policy](../retrieval-pipeline.md#query-options) requires no rebuild.

## Check the excerpt against the original {#check-the-excerpt-against-the-original}

The 50-character overview ends with `Retry…`. To find out which setting to change, follow the excerpt to the original revision. Keep the same user and `as_of` throughout.

`Passage` → `Link(ref, part)` → `get(ref, as_of=cutoff)` → `Event`

```python
from timem import Memory

cutoff = "2025-01-07T12:00:00Z"
with Memory() as m:
    m.add("RX17 build check failed. Retry with cache disabled.",
          source="run-17", at="2025-01-07T09:00:00Z", observed_at=cutoff)

    hit, = m.search("RX17", literal=True, as_of=cutoff)
    answer = m.recall("RX17", budget=50, as_of=cutoff)
    history, = m.memories("RX17", as_of=cutoff)
    assert answer.current is None
    assert history.current.segments == (hit,)

    excerpt, = answer.passages
    assert excerpt.link == hit.link
    assert excerpt.locators == ("$.text",)
    assert answer.overview.endswith("Retry…")
    assert excerpt.truncated and "disabled" not in excerpt.text
    original = m.get(excerpt.link.ref, as_of=cutoff)
    assert original.text.endswith("cache disabled.")
    assert m.locate(hit, as_of=cutoff)["locator"] == "$.text"
    assert m.trace(hit, as_of=cutoff) == [hit]
```

Each `Passage` in `answer.passages` gives the displayed text, its time, a segment link and the locations actually shown. `answer.highlights` lists those links in overview order. `answer.sources` includes distinct source revisions for all selected segments, even when an excerpt did not fit.

[`locate()` and `trace()`](../reference/types.md#trace-and-locate) answer different questions. The first returns the source coordinates. The second follows recorded processor citations, starting with the hit itself. Here the note cites nothing else, so the trace contains one segment. Ranking by similarity creates no citations.

## Know what can be missing {#know-what-can-be-missing}

- `limit` ranges from 1 to 1,000. Each history from `memories()` contains up to 1,000 segments. Its `truncated` flag reports omitted members.
- `recall()` defaults to a `budget` of 2,000 characters for `overview`, including displayed dates and separators. The full `Story` can be much larger. Its `truncated` flag can indicate sampling, dropped matches or shortened excerpts.
- Check `passage.truncated` for individual excerpts. A false flag on the story gives no guarantee that every relevant record was found.

See the [read API](../reference/reading.md) for arguments and return types.
