# Choose what comes back first

## A five-minute experiment

Search for `database` twice. The first query returns the latest message. The second puts a confirmed choice ahead of a newer suggestion.

A stage is a label on a message. Here `Stream.rules` maps `Approved:` to `decision` (confirmed) and `Suggested:` to `open` (still under discussion). You define the labels and their meaning. This example uses Python 3.9+ and SQLite in memory.

```sh
python -m pip install timem-core
```

```python
from timem import Memory, RetrievalPipeline, Stream

rules = (("Approved:", "decision"), ("Suggested:", "open"))
chat = Stream("chat", "chat", rules=rules)
decisions = RetrievalPipeline(ranking="recent", prefer_stages=("decision",))

with Memory(streams=[chat]) as m:
    choice = m.add(["Approved: use PostgreSQL for the database."],
                   at="2025-01-02T12:00:00Z")
    idea = m.add(["Suggested: try MySQL for the database."],
                 at="2025-01-03T12:00:00Z")
    assert m.search("database", limit=1)[0].ref == idea
    assert m.search("database", pipeline=decisions, limit=1)[0].ref == choice
```

The first result is the MySQL suggestion. With `prefer_stages=("decision",)`, the PostgreSQL decision comes first. This preference applies only to the call that passes `pipeline=decisions`. It changes the order of matches without filtering out other stages.

## Compare settings in the repository

The [example script](../examples/coding_memory.py) compares four settings on three database choices. It uses Chinese prefixes. Run from the repository root.

```sh
python examples/coding_memory.py
python examples/coding_memory.py --export > ranking.json
python examples/coding_memory.py --config ranking.json
```

| Run | First match | What changed |
| --- | --- | --- |
| Recent | Jan 3 · MySQL | The newest message has no recognized stage. |
| With rules | Jan 3 · MySQL | The prefix 建议： marks a suggestion as `open`. |
| With ranking | Jan 2 · PostgreSQL | 拍板： marks decisions. Among them the latest wins. |
| On Jan 1 | Jan 1 · SQLite | Neither later message was known at this cutoff. |

Edit `ranking.json`. Change `"prefer_stages": ["decision"]` to `["open"]` and
repeat the last command. The third line now shows MySQL. Omit `--config` to
return to the original example. For historical reads, supply both `at` and
`observed_at` on import. Otherwise the journal first learns of a message at
the time you import it.

## Reuse the same settings

Pass a Python mapping or a JSON string to `Memory.from_config`. A TOML
reader can supply the same mapping. For a file, pass its decoded contents.

```python
import json
from timem import Memory, RetrievalPipeline

settings = {
    "streams": [{"name": "chat", "kind": "chat",
                 "rules": [["Approved:", "decision"], ["Suggested:", "open"]]}],
    "pipeline": {"ranking": "recent", "prefer_stages": ["decision"]},
}
with Memory.from_config(settings) as m:
    approved = m.add(["Approved: use PostgreSQL for the database."],
                     at="2025-01-02T12:00:00Z")
    idea = m.add(["Suggested: try MySQL for the database."],
                 at="2025-01-03T12:00:00Z")
    assert m.recall("database", limit=1).sources == (approved,)
    assert m.search("database", pipeline=RetrievalPipeline(), limit=1)[0].ref == idea
    exported = json.dumps(m.to_config(), ensure_ascii=False)

with Memory.from_config(exported) as fresh:
    assert fresh.search() == []
    assert fresh.to_config() == json.loads(exported)
```

Both top-level fields are optional. A [stream](processors.md) takes `name`,
`kind`, ordered `rules` pairs and an optional string `version`. The pipeline
uses the fields below. Unknown options and duplicate JSON keys raise errors.
Keep file paths, user identity and rebuild permission in the calling code.
Only share settings you have reviewed, including any text in the rules.
Exporting unsupported settings such as custom processors or rankers raises
an error. Distribute those functions in a Python module with a working example.

From the repository root, run the [frozen bilingual questions](benchmarks.md)
with the exported `ranking.json`. The report compares the default and configured readers on
the same 28 questions, cutoffs and six-source limit. With `--details`, each
side lists the missing and extra source revisions. These fixtures use plain
text, so chat prefix rules have no effect here. Check the prefix rules with the chat example above.

```sh
python benchmarks/untagged.py --compare ranking.json --details
```

## Query options

Use `Memory(pipeline=...)` to set the default for `search` and `recall`.
A per-call `pipeline=` replaces that default for one read. The shortcut
`ranking=` changes only the base ordering. A new retrieval preference needs
no rebuild. Changing the [stream rules](processors.md) changes the write
policy. Test those in a fresh journal before reinterpreting stored history.

| Pipeline option | Effect |
| --- | --- |
| `recall` | `hybrid` (default) allows a configured similarity function on journal recall or a vector backend on passage reads. `text` skips this route. Journal search stays lexical. |
| `ranking` | `default` keeps the reader's order. `fusion` uses reciprocal rank fusion. `recent` sorts by descending source time. Ties keep their previous order. |
| `prefer_stages` | An ordered list of stage names. A segment takes the earliest matching priority across its points. Other matches follow. Prepared passages can supply `Source.stages`. |

A preference applies to the whole segment. A conversation may mention
several decisions, or contain none. Check the actual point and its locator
before treating a result as a decision.

For a one-off rule pass a Python `reranker` that scores a segment. Higher
finite numbers win. A boolean works too. Ties preserve the pipeline order.

```python
from timem import Memory, Stream

def approved(segment):
    return any(p.stage == "decision" for p in segment.points)

with Memory(streams=[Stream("chat", "chat", rules=(("Approved:", "decision"),))]) as m:
    choice = m.add(["Approved: use PostgreSQL for the database."], at="2025-01-02T12:00:00Z")
    m.add("Database migration checklist", at="2025-01-03T12:00:00Z")
    hit, = m.search("database", ranking="recent", reranker=approved, limit=1)
    assert hit.ref == choice
    assert m.get(hit.ref).data["messages"][0] == hit.points[0].text
```

Journal search still prefers literal matches. Set `literal=True` to disable
the fallback to individual cues. Ordering operates on a bounded pool before
the page limit. The pool requests three times the page size, with a minimum
of 64 and a maximum of 1,000. Older matches outside this pool cannot be
promoted. Recall allocates the excerpt budget by rank and presents the
selected evidence chronologically. Timeline and stored histories keep their
own ordering.

For advanced callbacks, `pipeline.candidates` receives the IDs of all visible
segments in the requested scope and their source version strings. This
enumerates the scoped snapshot, so use it only when you need a shortlist.
Each journal ID encodes `[stream, source, part]` as JSON. Treat IDs as local
to this read. The shortlist restricts both lexical and similarity lookups.
The optional `pipeline.ranker` below can also inspect `row.stages`.
Choose either this batch ranker or the per-segment `reranker`. Callbacks
cannot re-enter the journal. Keep authorization in the application.

## Prepared passages

`PassageIndex.recall` accepts a per-request `pipeline`. The default runs the existing
text and optional vector routes, reciprocal rank fusion and, when supplied, the
caller's evidence policy. No pipeline state is stored on the index.

All pipeline fields are optional. `from_config` accepts the decoded object. Unknown fields,
duplicate JSON keys and unrecognized names fail closed. Configuration can only
choose built-in strategies. It cannot import code, specify a backend, change
permissions, relax filters or set the evidence budget.

### Built-in configuration and trusted application callbacks

Both passages mention `backup`. Sorting by time puts the status first. The callback gives the schedule first place by returning its ID first and sorting on `candidate_rank`.

```python
from timem import RetrievalPipeline
from timem.evidence import EvidencePolicy
from timem.passages import PassageIndex, Source

docs = {
    "schedule": Source("2025-01-01T00:00:00Z", ("Backup schedule: daily.",)),
    "status": Source("2025-01-02T00:00:00Z", ("Backup status: complete.",)),
}
scope = dict.fromkeys(docs, "v1")
index = PassageIndex()
index.sync(scope, docs.__getitem__)
request = dict(allowed=scope, versions=dict.fromkeys(docs, 1), limit=1,
               policy=EvidencePolicy(max_chars=256))
plan = RetrievalPipeline.from_json('{"recall":"text","ranking":"recent"}')
assert index.recall("backup", pipeline=plan, **request)[0].item == "status"

def shortlist(term, visible):
    # A host index can propose IDs using only this request's revision map.
    return [key for key in ("schedule", "status") if key in visible]

def order(term, rows):
    return [row.item for row in sorted(rows, key=lambda row: row.candidate_rank)]

plan = RetrievalPipeline(candidates=shortlist, ranker=order)
assert index.recall("backup", pipeline=plan, **request)[0].item == "schedule"
index.close()
```

The candidate provider receives the effective term and a read-only mapping of
prepared, allowed IDs to current fingerprints. It returns a unique ordered subset
of IDs. An empty subset ends retrieval. This restricts both recall routes. The
provider's order is available for ranking. An ID alone cannot create a hit.
TiMem must locate evidence in the source or validate a current vector chunk.

With an evidence policy, TiMem further narrows the vector request to current
prepared views compatible with the requested context type. This happens
before the backend applies its result limit. For example, when requesting
`context_type="original"`, a reviewed reading cannot take the raw source's
place in a group or set the score margin. TiMem checks returned IDs against
that same scope. When a query requires a text anchor, a vector can vote only
for a group with a text match, even if the vote comes from a different view.

The optional ranker receives the term and an immutable tuple of `RankedCandidate`
values after the named ranking, scope checks, evidence filters and deduplication.
Each has an ID (`item`), UTC timestamp (`at`) and one-based `candidate_rank`,
`text_rank`, `vector_rank` and `fusion_rank`. Missing routes have rank `None`.
Ranks are per source group. Different views can contribute votes without
exchanging citation coordinates. Return a permutation of the supplied IDs.
TiMem retains all anchors and applies the page limit and character budget
after ordering. A ranker can only reorder the bounded evidence pool.

Callbacks execute synchronously as trusted application code. Bound any external
work in the host. Invalid IDs, duplicate IDs, missing ranked IDs and callback
errors abort the request. Omit callbacks to use built-in strategies alone.
Callbacks and non-default ranking use a default `EvidencePolicy` when omitted
and require evidence retrieval (`exact=False`). Plain exact lookup and the
default pipeline keep the existing API. As for every passage read, the host
must recheck permissions, versions and original evidence before delivery.
