---
description: Open a TiMem journal, manage local revisions and import ordered changes with timem-core 0.9.0.
---

# Journal writes

In `timem-core` 0.9.0, `(user, stream, source)` identifies a source. A [`Ref`](./types.md#identity) adds the local `version`. Keep the returned reference after every write. A correction needs the current version.

## Memory

```text
Memory(path=":memory:", *, user=None, streams=(), rebuild=False,
       similarity=None, recognizers=None, model=None, pipeline=None)
```

| Argument | Behavior |
| --- | --- |
| `path` | A string or `pathlib.Path`. The default creates a temporary SQLite journal. Use a file path to reopen it later. |
| `user` | Bind the handle to one user. An unbound handle uses `"default"` unless a call supplies `user_id`. |
| `streams` | Iterable of [`Stream` definitions](../processors.md) with unique names. Built-in inputs work without configuration. |
| `rebuild` | Recompute derived state for the selected user under the supplied policy. Processors can run again. |
| `similarity` | Optional [query-time scorer](../processors.md#score-visible-passages-at-query-time) for `recall` and queried `memories`. |
| `recognizers` | Map from result names to [`Recognizer` instances](../media.md). |
| `pipeline` | Default [`RetrievalPipeline`](./types.md#retrieval-pipeline) for `search` and `recall`. A call can override it. |
| `model` | Optional [`Model`](../models.md) for write-time interpretation and captioning. |

Use `with Memory(...) as journal` or call `journal.close()`. Closing an in-memory journal discards it. Use one handle per thread.

A `Ref` never selects a user. On an unbound handle, pass the same authenticated `user_id` on each operation. A different user on a bound handle or a foreign `Ref` raises `PermissionError`. The host controls authentication and access to the database.

Reopen a file with the same stream policies and model version. A mismatch raises `Conflict`. A reader with matching stream policies may omit the model to view stored decisions. To change a processor, bump `Stream.version` and intentionally reopen with `rebuild=True`. See [policy changes](../processors.md#change-a-policy).

## Configuration

```text
Memory.from_config(config, path=":memory:", *, user=None, rebuild=False) -> Memory
to_config() -> dict[str, Any]
```

`Memory.from_config` accepts a mapping or a JSON string. Both top-level fields are optional. Pass the database path, user and rebuild choice as separate arguments. A string in `config` is parsed as JSON.

| Field | Expected value |
| --- | --- |
| `streams` | List of stream definitions. Each requires `name` and accepts `kind`, ordered `rules` pairs of `[prefix, stage]` and a string `version`. |
| `pipeline` | Mapping of [retrieval settings](./types.md#retrieval-pipeline) with optional `recall`, `ranking` and `prefer_stages`. |

Unknown options and duplicate JSON keys raise `ValueError`. See the [runnable configuration example](./index.md).

`journal.to_config()` returns the stream definitions and retrieval settings. It excludes journal contents, user and storage path. For JSON, use `json.dumps(journal.to_config())`. Built-in defaults can appear in the exported mapping even when omitted on input.

Export raises `ValueError` for custom processors, other stream settings outside the supported fields, models, recognizers, similarity callbacks or Python retrieval callbacks. Keep those in application code. To load or export a single stream, use `Stream.from_config(mapping)` or `stream.to_config()`.

## add

```text
add(text="", *, messages=None, user_id=None, stream=None, source=None,
    at=None, end=None, observed_at=None, topic=None, uri=None,
    data=None, content=None, want=()) -> Ref
```

| Input | How TiMem uses it |
| --- | --- |
| `text`, `messages` | A string defaults to stream `"notes"`. Pass a message object or a nonempty list of turns positionally or via `messages=` to use `"chat"`. Supply the turns once. |
| `stream`, `source` | Override the stream or supply a stable source key. Omitting `source` generates a fresh key on each call. |
| `at`, `end` | Event start and finish. On a new source, `at` defaults to `observed_at` and `end` defaults to `at`. |
| `observed_at` | When this revision became known. Defaults to the current time. |
| `topic`, `data` | An optional grouping label and a JSON object with string keys. See [built-in shapes](../processors.md#built-in-input-shapes). |
| `uri`, `content` | A reference the host resolves, or bytes stored with the revision. Both may be supplied. TiMem never fetches a URI. |
| `want` | Iterable of recognition result names, for example `("transcript",)`. An empty tuple uses the stream default. |

Use timezone-aware datetimes or ISO strings with an offset or `Z`. Results use UTC. An offset-free timestamp or `end < at` raises `ValueError`.

The first local version is 1. Repeating the current input with the same key returns its existing `Ref`. A retry may omit `at` to reuse the original start. Supply `end` again for an interval. A new `observed_at` alone does not create a version. Different content under the same key raises `Conflict`.

## update and delete

```text
update(ref, *, user_id=None, observed_at=None, **changes) -> Ref
delete(ref, *, user_id=None, observed_at=None) -> Ref
```

Both operations require the current live `Ref`. Missing, stale or deleted sources raise `Conflict`, a subclass of `ValueError`. A revision observed earlier than its predecessor raises `ValueError`.

```python
from timem import Memory

with Memory(user="ops") as journal:
    first = journal.add("Gateway timeout 30 s", source="cfg-7")
    assert journal.add("Gateway timeout 30 s", source="cfg-7") == first

    fixed = journal.update(first, text="Gateway timeout 45 s")
    assert journal.update(fixed, text="Gateway timeout 45 s") == fixed

    removed = journal.delete(fixed)
    assert journal.get(removed).deleted
    assert journal.search("timeout") == []
    assert [e.ref.version for e in journal.versions(first)] == [1, 2, 3]
```

`update` accepts `at`, `end`, `text`, `messages`, `topic`, `uri`, `data`, `content` and `want`.

- Moving only `at` preserves the duration. Supplying `data` replaces the entire object.
- `messages` replaces all turns. Supply it separately from `text` and `data`. Replacing a conversation with `text` alone removes its stored turns.
- A changed `uri` or new `content` starts a fresh input. Resupply any text, metadata and bytes that should remain attached.
- An unchanged input and projection reuse the current reference.

`delete` appends a tombstone and reserves the key. [Earlier revisions](./reading.md#get-versions-and-content) and stored bytes remain accessible. For physical erasure, plan retention and disposal at the database level.

## ingest

```text
ingest(changes, *, user_id=None, revision=None, observed_at=None,
       blobs=None) -> list[Ref]
```

Import one [`Change`](./types.md#change), an equivalent mapping, or an iterable of either. Each live change supplies a full snapshot, including `at`. Omitted metadata is cleared. Put `revision` and `observed_at` on each `Change`.

```python
from timem import Change, Memory

at = "2025-04-10T08:00:00Z"
page = [
    Change("notes", "cfg-7", 40, at=at, text="Gateway timeout 30 s"),
    Change("notes", "cfg-7", 42, at=at, text="Gateway timeout 30 s"),
    Change("notes", "cfg-7", 43, at=at, text="Gateway timeout 45 s"),
]

with Memory(user="ops") as journal:
    refs = journal.ingest(page)
    assert [ref.version for ref in refs] == [1, 1, 2]
    assert journal.ingest(page[0]) == [refs[0]]
    journal.ingest(Change("notes", "cfg-7", 44, deleted=True))
```

The feed's `revision` orders changes per source. Gaps are allowed. A higher revision with unchanged content can map to the same local `version`. An identical replay of a known revision returns its original reference, even after newer changes.

A conflicting retry, an unseen older revision or a new feed change over local edits raises `Conflict`. Send explicit tombstones for removals. A missing row has no effect.

For [typed items or segments](../integrations.md#ingest-typed-items-or-segments), call-level `revision` and `observed_at` override upstream metadata. `blobs` maps authorized blob IDs to bytes for processing. One item can yield several changes. The result contains one `Ref` per normalized change in order.

Each page commits as one transaction. Advance the feed cursor after success. Processor failures roll back journal writes, but external side effects remain. Keep pages small enough to fit in memory.

[Journal source](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/memory.py) · [Input normalization](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/inputs.py)
