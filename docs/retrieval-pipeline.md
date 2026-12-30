# Compose passage retrieval

`PassageIndex.recall` accepts a per-request `pipeline`. The default runs the existing
text and optional vector routes, reciprocal rank fusion and, when supplied, the
caller's evidence policy. No pipeline state is stored on the index.

| JSON field | Values |
| --- | --- |
| `recall` | `hybrid` (default) allows scoped vectors when eligible. `text` skips the vector backend. |
| `ranking` | `default` retains evidence order. `fusion` uses reciprocal rank order. `recent` sorts by descending source time, preserving ties. |

Both fields are optional. `from_config` accepts the decoded object. Unknown fields,
duplicate JSON keys and unrecognized names fail closed. Configuration can only
choose built-in strategies. It cannot import code, specify a backend, change
permissions, relax filters or set the evidence budget.

## Built-in configuration and trusted application callbacks

```python
from timem.evidence import EvidencePolicy
from timem.passages import PassageIndex, Source
from timem.retrieval import RetrievalPipeline

docs = {
    "plan": Source("2025-01-01T00:00:00Z", ("Orchard needs a windbreak.",)),
    "next": Source("2025-01-02T00:00:00Z", ("Orchard planting starts in April.",)),
}
scope = dict.fromkeys(docs, "v1")
index = PassageIndex()
index.sync(scope, docs.__getitem__)
request = dict(allowed=scope, versions=dict.fromkeys(docs, 1), limit=1,
               policy=EvidencePolicy(max_chars=256))
plan = RetrievalPipeline.from_json('{"recall":"text","ranking":"recent"}')
assert index.recall("Orchard", pipeline=plan, **request)[0].item == "next"

def shortlist(term, visible):
    # A host index can propose IDs using only this request's revision map.
    return [key for key in ("plan", "next") if key in visible]

def order(term, rows):
    return [row.item for row in sorted(rows, key=lambda row: row.candidate_rank)]

plan = RetrievalPipeline(candidates=shortlist, ranker=order)
assert index.recall("Orchard", pipeline=plan, **request)[0].item == "plan"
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
