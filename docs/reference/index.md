---
description: Choose a TiMem Python method by the data you need to write, retrieve or cite. Covers timem-core 0.9.0.
---

# Python API

This reference covers [`timem-core` 0.9.0](https://pypi.org/project/timem-core/0.9.0/) for Python 3.9 and later. Import from `timem`. The [quickstart](../start/quickstart.md) walks through a first session.

```sh
python -m pip install "timem-core==0.9.0"
```

A journal can prioritize approved changes even when a newer suggestion matches the query. A one-call pipeline can switch back to the latest match.

```python
from timem import Memory, RetrievalPipeline

settings = {
    "streams": [{
        "name": "chat",
        "kind": "chat",
        "rules": [["Approved:", "decision"]],
    }],
    "pipeline": {"prefer_stages": ["decision"]},
}

with Memory.from_config(settings, user="ops") as journal:
    approved = journal.add(["Approved: gateway timeout 45 s"], at="2025-04-10T08:00:00Z")
    idea = journal.add(["Try a gateway timeout of 60 s"], at="2025-04-10T09:00:00Z")

    assert journal.recall("timeout", limit=1).sources == (approved,)
    recent = RetrievalPipeline(ranking="recent")
    hit, = journal.search("timeout", pipeline=recent, limit=1)
    assert hit.ref == idea
```

## Choose a method

A **source** is the unit you can correct. A **segment** is a searchable piece of one source revision. An **episode** groups related segments in time. A **story** collects episodes for a query or a single memory.

| Task | Call on `Memory` | Result |
| --- | --- | --- |
| Open a temporary or persistent journal | [`Memory(...)`](./journal.md#memory) | `Memory` |
| Open a journal from settings or export its configuration | [`from_config`, `to_config`](./journal.md#configuration) | `Memory` or `dict` |
| Write a source or retry a write | [`add`](./journal.md#add) | `Ref` |
| Correct a source or mark it deleted | [`update`, `delete`](./journal.md#update-and-delete) | `Ref` |
| Import an ordered feed | [`ingest`](./journal.md#ingest) | `list[Ref]` |
| Resolve an exact revision | [`get`, `content`](./reading.md#get-versions-and-content) | `Event` or `bytes` |
| Audit a source across revisions | [`versions`](./reading.md#get-versions-and-content) | `list[Event]` |
| Find individual hits | [`search`](./reading.md#search) | `list[Segment]` |
| Assemble evidence for a question | [`recall`](./reading.md#recall) | `Story` |
| Inspect the latest supported state of each memory | [`memories`](./reading.md#memories) | `list[Story]` |
| Browse a time window | [`timeline`](./reading.md#timeline) | `list[Episode]` |
| Follow citations or recover source coordinates | [`trace`, `locate`](./types.md#trace-and-locate) | `list[Segment]` or `dict` |
| Look up curated documents | [`knowledge`](../knowledge.md) | `list[KnowledgePage]` |
| Render a private HTML snapshot | [`visualize`](./reading.md#visualize) | `str` |

For query-specific controls, see [ranking options](./reading.md#ranking-options) and the [`RetrievalPipeline` contract](./types.md#retrieval-pipeline).

See [types and citations](./types.md) for field definitions, locator examples and `to_json`. The release source lists the [public imports](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/__init__.py) and [method signatures](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/memory.py).

## Extension points

- [Connect an application](../integrations.md) to import authorized items, segments and revisions.
- [Configure a stream](../processors.md) to produce findings, read earlier context or supply a similarity callback.
- [Register recognizers](../media.md) for media or [configure a model](../models.md) for write-time decisions.
- [Search prepared passages](../integrations.md#search-already-prepared-passages) with `timem.passages.PassageIndex` when the host already manages the source index.
- [Configure retrieval](../retrieval-pipeline.md) with the same `RetrievalPipeline` and `RankedCandidate` types for journals and prepared passages.
