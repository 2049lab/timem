# How timem reconstructs an experience

A source is the unit of correction. A segment is the unit of retrieval. Each segment has one direct source and zero or more links to earlier segments consulted by its processor.

```mermaid
flowchart LR
    A[Bytes or URI and supplied results] --> B[Requested recognition]
    B --> C[Versioned event]
    C --> D[Stream processor]
    D --> E[Segments and points]
    E --> F[Episode and memory state]
    E --> G[Cue index]
    G -->|earlier hints| D
    D --> W[Watched intervals]
    W -->|late input or edit| D
    G --> H[Selected evidence]
    F --> H
    H --> I[Question overview]
```

## What a model can change

[Local model integration](models.md) adds two independent operations. A recognizer can supply a missing observation such as a transcript or caption. A language model can also propose the predecessor and state of an eligible segment. The engine validates these fields against earlier evidence and stores the decision with the episode step. Model grouping never appends speculative words to the source or the search index. A model-selected relationship can affect which earlier or later evidence a question reopens.

## What a write produces

1. **Capture.** Store supplied bytes by digest inside one user's journal. Store the original JSON separately from enriched results when necessary. Never resolve a URI. [Recognizers](media.md) consume their declared inputs. A supplied transcript can satisfy a dependency without running ASR. Unavailable work yields a pending finding. Processor replay uses the captured results. Changing a model does not reinterpret old evidence automatically.
2. **Interpret.** A stream emits findings with locators. The stored segments can carry points such as a transcript turn, a timecode or a measured value. Each segment inherits the entire source interval. Give independently timed inputs independent source keys. Cross-stream reads here use the processor's permissions and strict event-time past.
3. **Join.** Visit segments in order of end time, stream, source and part. One row in `steps` records both the episode and memory after each segment. An episode groups evidence about one occurrence. A memory can span many episodes. `anchors` indexes cues from earlier steps. These links are grouping decisions. They confer no access and never create citations.
4. **Carry forward.** Each row stores short dated excerpts of the opening, the previous account at a turning point and the latest account. Each quote uses at most 180 characters. The full text and links remain on the segments. `m.memories()` reads this stored account without needing a question. `m.recall(question)` builds a separate extract for that question.

### What continues and what changes

A typed observation uses the exact subject, name and unit as its key. For ordinary text, a processor link or explicit topic can identify a prior account. Otherwise, inspect up to four earlier postings for each of at most twelve cues, favoring identifiers. Shared titles, codes and overlapping terms suggest a match. The default considers only the first 1,024 characters and up to 32 distinct cues per segment. It can miss a connection or conflate two people. Measurements such as mean brightness can accompany a caption without making all similar photos one event.

The first episode is `started`. Related inputs up to two hours apart usually stay together. A longer gap opens another episode in the memory. It is `continued` unless a changed reading or a textual cue such as “first” suggests `changed`. A different measured value can open an episode immediately. `uncertain` and `pending` episodes can be inspected, but do not replace the last supported episode in `Story.current`. The default text rules are heuristics. They do not resolve identities, calibrate confidence or infer causation.

A fresh observation uses a new source. An edit uses a new **version of the same source**. An edit, late arrival or tombstone rebuilds the suffix from the earliest affected end time, reusing earlier anchors. Unchanged rows keep their original validity interval. A change can split or merge later episodes. Step validity follows observation time. A cutoff inside a page with multiple observation times may require a temporary fold of the visible segments. Descending single writes can repeatedly scan the suffix. Prefer `ingest` pages for backfills.

A memory or episode ID derives from its first segment's user, stream, source and part. An earlier arrival, split, deletion or different segmentation can change the ID. Keep versioned source references for durable citations. [Run the late-photo example](../examples/evolution.py).

## From a memory to a question

Take three records, months apart. A report says that RX17 failed. An exchange connects RX17 and QX31. The latest application mentions QX31 and Kestrel. A query for Kestrel first matches the application. A second lookup using its distinctive identifier reopens the exchange. A third can find the report. If a correction breaks the connection, the next query loses that path. [Run this example](../examples/untagged.py).

The distinction between coarse retrieval and fine reading is related to [Hierarchical Chunk Attention Memory](https://arxiv.org/abs/2105.14039). The implementation here uses a sparse text index and deterministic sampling. It trains no neural network. A processor that consults an earlier finding can carry a small judgment forward while retaining links to the original inputs.

## Two clocks

`at` and `end` delimit an event. `observed_at` says when this version became known. The caller supplies these clocks, with observation defaulting to now, start to observation and end to start. Storage normalizes timestamps to UTC with microsecond precision. Choose one source per atomic input. Set its end to cover its final turn, frame or sample. The library cannot detect a future fact embedded in an earlier text.

| Event time | Observation | Journal entry | What a noon review can use |
| --- | --- | --- | --- |
| 12:00 | 12:00 | Review requested | No report |
| 11:30 | 14:00 | Test passed | Passing result from 14:00 onward |
| 11:30 | 15:00 | Corrected to failed | Failing result from 15:00 onward |
| 12:10 | 12:11 | Another test | Never. Its event time follows the review. |

For an `as_of=t` read, pick the highest revision observed by `t` per user, stream and source. Drop deleted heads and heads ending after `t`. Never fall back to an older revision when a correction moves an event beyond the cutoff. The default cutoff is now. A late report can change the current interpretation of noon while the 13:00 view stays intact. Backdating **observation** explicitly changes that history.

`start` and `end` are inclusive overlap filters applied to visible events. Passing yesterday's `end` can include today's corrections. Pass yesterday's `as_of` to exclude them. Audit methods `get` and `versions` expose exact revisions up to both clocks, even after deletion. Logical deletion gives reproducible history and does not erase bytes.

## Corrections and dependency tracking

The SQLite journal is append-only. Within a source, observation times cannot decrease. Ties resolve by version. Equal retries of the current input ignore the retry's observation timestamp. Without a stable source each call gets a fresh ID. An update replaces the supplied fields, including the entire JSON object when `data` is supplied. Moving only `at` preserves the duration. A deleted identity stays reserved.

A write takes one immediate transaction.

1. Verify the user and stream configuration, check the current version and append the revision.
2. Look for intervals watching the old or new end time in that stream. Include empty, filtered and limited queries. A new match might displace a previous winner.
3. Follow those readers' own end times to find downstream readers. Mark each source once. This conservative invalidation can include readers whose output will stay the same.
4. Archive affected projections with the observation time at which they ceased to apply, then remove the live copies and watches. Rebuild live heads by increasing end time. A dependency must finish strictly before the reader starts, so even mutually readable streams form an acyclic graph of **events**. Same-time and overlapping events can meet in an episode.
5. Commit originals, recognition results, journal entries, segments, cue entries, watches and episode states together. A processor error rolls back database changes. External actions cannot be rolled back.

`Segment.basis` stores the returned hints for the invocation by default. A processor can select a subset for each finding with `citations=`. This changes displayed evidence while preserving all access checks and watches. A segment link addresses a version and part within a snapshot. Reprocessing can change the part without changing the direct source revision. Pass the same cutoff to `trace` and `get`. Trace rejects a missing or changed root and follows the stored links. A lexical association discovered during recall never creates a citation.

## Read path

### Select a snapshot

Live queries read the current projection. For a past cutoff, an indexed view merges current segments activated by that time with retired ones whose observation intervals contain the cutoff. The end of each interval is exclusive. The index stores the retirement time alongside each cue so a previous judgment cannot acquire the words of its successor.

When a stored interval is incomplete, the read reconstructs visible events in an isolated in-memory database using the current processor code. This can happen for an explicitly backdated observation, history predating a migration or policy rebuild, or an intermediate time within a page with several changes to the same judgment. Normal late arrivals observed today are handled by validity intervals. See the [10,000-event comparison](snapshots.md) for the read and storage tradeoff.

### Rank evidence once

1. **Find the words.** Normalize Unicode and case, fold common English inflections and index overlapping Chinese and Japanese character pairs. The index includes distinct cues from the entire searchable text, including points. Long material costs more space. A single Chinese character uses literal lookup.
2. **Choose within scope.** Apply user, event window, snapshot, stream and explicit topic filters before selection. Processor reads also enforce the strict past and permitted origins. Use at most 24 distinct question terms. For each common term take the newest 64 matches, the oldest, and up to two near each of one hour, one day, a week, 30 days and a year before the latest match. For an empty query, sample the journal with 24 recent entries and the same older landmarks.
3. **Score the direct matches.** BM25 rewards specific words, with diminishing returns for repetition. Corpus and document frequency counts stop at 1,024 eligible segments. Length normalization uses candidate lengths. Very weak matches drop out. After three question terms we require at least two matching occurrences. Ties favor recency.
4. **Recover context.** Follow at most four recorded citations per lead. With fewer than 12 matches, also probe up to six distinctive cues per lead, keeping links supported by shared identifiers or sufficient overlap. Start with at most four leads, then up to three new ones for one final step. After optional similarity scoring, each of the top 16 results can lend half its score to an adjacent turn in the same visible stream and topic within five minutes. The earlier turn must be a question or the speakers must differ. A long reply can bring back its question. Only a question or a short named turn can support the next turn. This support travels once. An association can go in either direction inside the snapshot and never creates a provenance link.
5. **Keep the useful detail.** For a frequently repeated single cue, reserve room for an early match. Suppress repeated progress reports when space is tight. The overview reserves space for the strongest results and divides the remaining characters among longer passages. It looks for matching sentences and keeps speaker labels on each excerpt. For built-in messages and transcripts it can reopen individual points that were too long for the preview. Lines appear in event order in UTC. `budget` counts characters, including displayed dates, ellipses and line breaks. It limits only `overview` and defaults to 2,000. Episodes keep the selected segments and `sources` keeps their distinct references. `truncated` flags sampling, dropped matches at selection or shortened excerpts. A false value cannot establish completeness.

`search` first tries a case-insensitive literal substring in topics, segment text and points. A multi-term miss can fall back to direct ranked matches. Pass `literal=True` for strict substring behavior. Only `topic=` applies an exact topic filter. A positional question still searches when a topic shares its name.

### Add a similarity signal

`Memory(similarity=score)` lets an application provide a function taking `(question, passages)`. TiMem calls it at most once on a tokenized recall question, after the visibility checks. It receives up to 64 segment texts as a tuple. Spare slots can include weaker direct matches and sampled history, so a related passage can surface without matching words. Text lengths are unbounded. A model cannot find arbitrary passages outside this selection.

Return one finite number per passage, higher for better matches, or `None` to skip a passage. TiMem scales the spread of the scores to the strongest local score and adds the signals. Tied scores across the whole set provide no preference. A lone positive score can select a passage. Calibrate abstention in the callback when weak similarities should contribute nothing. [An offline English example](bge.md) uses cosine similarity and will score even unrelated passages.

The function runs synchronously inside the read transaction. It cannot reopen memory in the same execution context. Only use trusted callbacks and explicitly authorize any network transfer. Keep caches within one authorization boundary. Ingestion, replay, `ctx.recall`, chronological reads and `search` stay independent of the model.

### Read episodes and memories

`timeline` and `recall` reuse the saved episode membership for the snapshot. With a stream, topic or event window filter, they group only selected evidence to avoid carrying hidden records into the result. A custom `gap` regroups the selected members for display. If one to three results point to one memory, an unfiltered question may also recover a recent change or the opening, within the same limit. The limit counts selected segments before grouping, from 1 to 1,000. Defaults are 20 for search and trace, 100 for timeline and 50 for recall.

`memories` returns up to 20 histories by default, newest first. A query ranks histories by their matching evidence. A history opens up to 1,000 of its latest segments, sets `truncated` when older members are omitted and then shows only the latest excerpt. Its `current` is the latest supported episode in that page. A question result from `recall` can span several memories. It has no single memory ID or current episode.

Read budgets cap returned hints and overview size. They do not cap SQLite work, processor cost or original payload size. Literal search and some historical queries can scan many rows. A wide read policy or long dependency chain can trigger substantial replay. Batch high-rate samples into meaningful windows.

## Deployment boundary

Use a separate connection per thread and a local SQLite file. Readers see a consistent transaction. SQLite serializes writers. Processors and recognizers run synchronously inside transactions, so avoid slow network I/O and side effects. A processor cannot reenter the public memory API in the same execution context.

A handle created with `user=` rejects any other user. A shared handle routes each call using `user_id=`, defaulting to the separate `default` journal. Each query sees one user. SQLite files are unencrypted and contain the original journal, including retired revisions. Protect the file and implement access control before constructing a handle. This library cannot sandbox Python code. The first release has no distributed coordination, schema migration service or physical purge API.
