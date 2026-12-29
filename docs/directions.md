# From statements to possible goals

An action can precede the first statement of a goal. A person can spend a week working on a map, decide the following month to make it a field guide and later put that part of the project on hold. The dates of the actions, the dates of the decisions and the intended periods all carry information.

The checkout includes a small, offline reader in `timem.directions`. It has no database, remote model or network dependencies. The host supplies authorized evidence for one person at a time.

```python
from timem.directions import directions, observe

turns = [
    ("a", "2025-01-08", "我在做 Aurora 导览。"),
    ("b", "2025-01-15", "今年我想完成 Aurora 图鉴，为了让孩子认出候鸟。"),
    ("c", "2025-01-16", "本周我想为 Aurora 拍一组照片。"),
    ("d", "2025-02-20", "我决定暂停 Aurora。"),
]
events = [
    event
    for key, date, text in turns
    for event in observe(key, "Journal", {
        "id": key, "at": date + "T09:00:00+08:00", "text": text,
    })
]
assert len(directions(events, intentions_only=True)) == 2
assert directions(events)[0]["state"] == "提到暂停"
assert directions(events[:-1])[0]["state"] == "先有尝试，后述意向"
```

## Host boundary

1. Authenticate the speaker, separate roles, apply permissions and omit withheld blocks before calling `observe`. A user field in an untrusted transcript provides no proof of identity. Keep the exact decoded text and an offset-aware occurrence time. Each source has a stable ID and each turn an ID unique within that source.
2. Optional `terms` are local tokenizer hints. Only literal matches in the evidence are eligible. Without hints the reader uses quoted titles, names, simple object phrases and a limited Chinese and English grammar. The result labels are in Chinese.
3. Replace the affected source's observations when it changes. Keep a generation stamp covering both source versions and visibility. Withdraw all old observations when permission is lost. Pass the visible time slice to `directions` before any text search. Historical replay uses the occurrence date of currently visible versions. Hosts that need an as-known-at view must also filter by recording and revision time.
4. Each proposed direction has stages, a total expression count and representative events. Render the supplied quotes as plain text. Revalidate the source and version before following any citation. The position is a Unicode scalar offset into the supplied turn before trimming leading whitespace.

## What the reader infers

A shared subject can connect attempts, purposes, stated intentions and changes. A first-person plan carries a target clause. Distinct target clauses and explicitly different calendar periods stay separate in the intentions view. A shared object and a contained time window can surface a longer or shorter intention for comparison. They cannot establish a parent, dependency or completion. A title, ranking or candidate ID can change with new vocabulary. Persist owner decisions under independent IDs.

The default stages separate explicit changes and gaps above 21 days. Long runs split after 42 days for reading. These are display heuristics. A gap contributes no negative evidence. A later wish preserves an earlier attempt or pause. Only an explicit statement can supply a reason excerpt.

The reader can miss paraphrases, merge unrelated uses of the same name or misread copied text as original. It cannot verify whether an intended action happened. Review the attributed excerpts before using an interpretation. Data exported from a projection requires its own deletion policy.
