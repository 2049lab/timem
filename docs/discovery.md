# Discover evidence before reading it

Discovery is a local, deterministic ranking step. It is usable without an agent, a
model, a database, or a vocabulary of projects. It does not create memories.
It consumes a snapshot of **one owner's permitted first-person passages**.
A host must establish authorship, remove secrets, quotations and withheld
inputs, and use the same time window and permissions when resolving references.
Do not send peer messages or unread documents as owner passages.

~~~python
from timem.discovery import Sample, discover

rows = [
    Sample("a", "2025-06-01", "workshop", "I plan to repair the telescope."),
    Sample("b", "2025-06-04", "notes", "The telescope needs a new lens."),
    Sample("c", "2025-06-06", "notes", "I want to learn to swim."),
]
report = discover(rows, limit=12, max_items=2, max_chars=100)
refs = [pick["ref"] for pick in report["picks"]]
~~~

Use a stable, version-specific reference for each passage. The ISO day is in the
owner's local calendar. A thread is a conversation or a document, never a storage
partition. Optional terms come from a tokenizer on that passage. Literal words,
short quoted names and Chinese bigrams work without one. Use a nonnegative
integer priority to carry an existing reader's score. Set eligible=False to
count a passage as background for ranking but never select it for the model.

## What the numbers mean

- Each normalized passage counts once per local day. Exact replays with the same
  reference count once. Conflicting payloads for one reference are errors.
- Recurring terms are ranked by active days times log2(1 + threads). The
  report exposes counts, concentration in the largest thread, first and last day,
  and the month distribution. Recent shifts compare the last observed month
  against earlier messages using per-message rates. Treat incomplete months as
  partial. Links are lift within individual passages, restricted to repeated
  co-occurrences across days. A link is not evidence of a shared purpose.
- The reader rotates through intent, recurrence, change and exploration. It pays
  only for eligible references, measured in Unicode characters, with a separate
  item cap. It skips duplicates and never truncates evidence. The exploration
  order is reproducible, not a random importance score. The returned references
  and terms are private derived data. They carry no quotes or claims of success.
- Scores and thresholds are heuristics. Call once per closed calendar window
  when replay stability matters. Recompute affected windows from current
  originals after edit or withdrawal. If comparing a longer history, invalidate
  the whole comparison. Never promote a scheduled task or a rejected idea to
  an owner goal based on a cue.

The host schedules work and owns scope, source resolution and invalidation.
A downstream reader may decline all candidates. An optional investigating
agent can request supporting and contradicting evidence in a bounded loop.
Only a host can validate and publish an interpretation, with its references.
This API includes no general agent runtime or autonomous writes.

## Optional measurements

The separate functions in [feature_stats.py](../src/timem/feature_stats.py)
work on an already authorized iterator. They do not read a memory database or
persist personal statistics.

- Pass one tuple of thread, local month, owner boolean and token iterable per
  message to `contrast`. Include messages without a matching term. It counts
  a term once per message. By default both sides must have ten messages in the
  same thread-month. It compares the pooled incidence ratio with one weighted
  by the owner's message count in each stratum, then excludes the largest
  matched chat for a sensitivity check. Low support suppresses rows or ratios.
  Vocabulary shared at work cannot establish a personal preference.
- Pass one tuple of recording key, absolute start and end milliseconds,
  transcript and confirmed-final-owner boolean to `speech_rate`. Supply
  all visible intervals, including other voices as blockers. Aggregate
  Han characters over elapsed duration in non-overlapping owner turns of
  2 to 20 seconds. The estimate requires at least ten such turns in two
  recordings. The result includes the effect of dropping the longest
  contributor. No audio or speaker identity can be reconstructed from it.
