# Knowledge pages

A knowledge base is a use of a document. A reference remains on the `document/doc`
stream. The host marks a curated document with `source.purpose = "knowledge_base"`
or the same flag in item metadata. A title, a folder name or a sentence in the
body cannot opt a document in. An explicit conflicting purpose excludes the page.

```python
from timem import Memory

def document(key, title, body, related):
    at = "2025-01-01T00:00:00Z"
    return dict(
        kind="document", subtype="doc", owner_app_id="reader", item_id=key,
        observed_at=at, occurred_at=at, version=1,
        source=dict(purpose="knowledge_base", library="Trail guides", related=related),
        payload=dict(title=title, content=[dict(type="text", text=body)]),
    )

with Memory(user="river") as journal:
    ridge, lake = journal.ingest([
        document("ridge", "Ridge trail", "Carry a map.", ["lake"]),
        document("lake", "Lake walk", "The gate closes in winter.", []),
    ])
    page, = journal.knowledge("Lake walk", library="Trail guides")
    assert page.ref == lake and page.backlinks == (ridge,)
    assert journal.get(page.ref).data["title"] == page.title
```

## Reading

`Memory.knowledge(query="", *, library=None, user_id=None, as_of=None, limit=None)`
builds a user-scoped snapshot from current document versions. Use a library and an
optional positive result limit to narrow the returned pages. Each page corresponds
to one typed source entry. Multi-entry documents retain separate citations.
An exact title or alias selects its matching pages, including homonyms.
Longer questions use the same passage ranker as other text collections.
The ranker weighs the local passage and its title, discounting frequent terms. Duplicate titles
stay separate. Use `Memory.search` and `Memory.locate` for passage coordinates.

The host can supply a library name, aliases and a list of related item IDs as
`source.library`, `source.aliases` and `source.related`. Only same-app, same-library
links between visible documents resolve. Backlinks are rebuilt from the same
snapshot. Re-read after edits, withdrawals or changes of scope. An old page
is a historical value and cannot authorize a new read. Historical reads respect
the journal's observation time. The host must enforce current access before
offering history or exporting a snapshot.

## Personal meaning

The presence of a collection can suggest a topic to investigate. An imported
library may have been bundled or shared. A user's selection of a library is
one piece of evidence about their interests, regardless of page count.
Separate first-person reports and actions can support claims about use.
The knowledge view creates no journal events and makes no inference about the
owner. A host can present separately cited activity alongside a page.


## Feed upgrades

An item with only a metadata purpose may have been imported without this
field by older readers. Send a new upstream revision or rebuild from the
authorized originals. Reusing an old revision with different normalized
content is still a conflict.

A mixed segment cannot confer one library membership on all its documents.
Only an explicit purpose from a matching authorized item version can qualify
each entry in such a segment. No title, body or aliases are copied from
attached originals.

For repeated queries on an already authorized snapshot,
`timem.ranking.TextIndex` accepts pairs of heading sequences and bodies.
Positions map back to the input, so references and access decisions stay with
the host. Drop the snapshot when either the source revision or access changes.
