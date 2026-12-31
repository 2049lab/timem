# How TiMem builds and retrieves a memory

A source is the unit of correction. A segment is the unit of retrieval. Each segment has one direct source and can cite earlier segments that the processor used.

![A versioned event produces segments and points. The cue index and memory state supply evidence for a query.](media/architecture.svg)

The solid arrows trace a write through to a query result. The dashed arrows show how earlier hints and later corrections reach the stream processor.

## What a model can change

[Local model integration](models.md) adds two independent operations. A recognizer can supply a missing observation such as a transcript or caption. A language model can also propose the predecessor and state of an eligible segment. The engine validates these fields against earlier evidence and stores the decision with the episode step. Model grouping never appends speculative words to the source or the search index. A model-selected relationship can affect which earlier or later evidence a question reopens.

## What a write produces

1. **Capture.** Store supplied bytes by digest inside one user's journal. Store the original JSON separately from enriched results when necessary. Never resolve a URI. [Recognizers](media.md) consume their declared inputs. A supplied transcript can satisfy a dependency without running ASR. Unavailable work yields a pending finding. Processor replay uses the captured results. Changing a model does not reinterpret old evidence automatically.
2. **Locate.** Produce one segment per observation. The processor can set `Finding.span=(start, end)` in seconds from the start of the source. A transcript turn can carry up to eight nearby measurements or annotations with their own locators. A point at the end belongs to the next interval. A frame caption also stays searchable on its own. [See an optics experiment](sequences.md).
3. **Join.** Visit segments in order of source end, stream, source and part. A row in `steps` records the episode and memory after each segment. One episode groups evidence about one occurrence. A memory can span many episodes. `anchors` indexes cues from earlier steps. These links confer no access and never create citations.
4. **Carry forward.** Each step inherits the previous evidence links in the same memory and adds its own. Each link identifies a stream, source, revision and segment number. The full text stays in the segment index.

### How a long history keeps its evidence

Always keep the opening, the two newest observations, the latest confirmed observation and the latest confirmed change. One link can serve several of these roles.

Each remaining link represents a block that starts with one observation. Group blocks by kind (ordinary detail, episode start, confirmed change or uncertain report) and count. When three blocks of the same kind and size accumulate, merge the oldest two. Keep the newer of their two links and add their counts. Repeat as needed.

Each merge doubles the block size. At most two unprotected blocks remain per kind and size, so the number of links in the current overview grows logarithmically with the history. All originals remain searchable. The journal and the stored history of steps still grow with writes.

`m.memories()` resolves the selected links at the requested snapshot. Each line quotes up to 180 characters of text plus a date and optional status. A rare detail that leaves the overview can still be a direct match. In the [2,400-hour replay](retention.md), the overview shows a vent's changing state and a query for a hinge repair finds its original report outside the recent page.

### What continues and what changes

A typed observation uses the exact subject, name and unit as its key. For ordinary text, a processor link or explicit topic can identify a prior account. Otherwise, inspect up to four earlier postings for each of at most twelve cues, favoring identifiers. Shared titles, codes and overlapping terms suggest a match. Contradictory explicit titles or codes veto text and model matches. A multiword place name supplies a single cue.

A new observation can also match complementary cues spread across different records in one memory. If several memories fit, TiMem skips this extra association. A named reply within five minutes can also reconnect two messages in the same stream. An optional [model](models.md) can connect dissimilar wording by quoting both observations. A valid quote establishes where the words came from. It cannot establish that the proposed relationship is true. The default considers only the first 1,024 characters and up to 32 distinct cues per segment. It can miss a connection or conflate two people. Measurements such as mean brightness can accompany a caption without making all similar photos one event.

The first episode is `started`. Related inputs up to two hours apart usually stay together. A longer gap opens another episode in the memory unless a model explicitly identifies a continuous occurrence. A continuation in the same window can remain together. It is `continued` unless a changed reading or a textual cue such as “first” suggests `changed`. A different measured value can open an episode immediately. `uncertain` and `pending` episodes can be inspected, but do not replace the last supported episode in `Story.current`. The default text rules are heuristics. They do not resolve identities, calibrate confidence or infer causation.

A fresh observation uses a new source. An edit uses a new **version of the same source**. An edit, late arrival or tombstone rebuilds the suffix from the earliest affected end time, reusing earlier anchors. Unchanged rows keep their original validity interval. A change can split or merge later episodes. Step validity follows observation time. A cutoff inside a page with multiple observation times may require a temporary fold of the visible segments. Descending single writes can repeatedly scan the suffix. Prefer `ingest` pages for backfills.

A memory or episode ID derives from its first segment's user, stream, source and part. An earlier arrival, split, deletion or different segmentation can change the ID. Keep versioned source references for durable citations. [Run the late-photo example](../examples/evolution.py).

## From a memory to a question

`recall()` can find supporting records even when they do not contain the search terms. It starts with direct matches and follows stored citations. When there are fewer than 12 matches, it also looks for shared identifiers or enough overlapping words to connect records. It can follow a second link from a newly found record, then stops. All records must pass the same time and access filters.

An edit can remove the only link to an earlier record. The next query then loses that path. A query with `as_of` set before the edit can still follow it. A connection found through words never becomes a stored citation. [Run the two-step retrieval example](../examples/untagged.py).

TiMem first selects candidate segments, then reads the relevant passages within them. This distinction also appears in [Hierarchical Chunk Attention Memory](https://arxiv.org/abs/2105.14039). TiMem uses a sparse text index and deterministic sampling, with no neural network training. A processor can carry a short conclusion forward and cite the earlier segments that support it.

## Two clocks

`at` and `end` delimit an event. `observed_at` says when this version became known. The caller supplies these clocks, with observation defaulting to now, start to observation and end to start. Storage normalizes timestamps to UTC with microsecond precision. Choose one source per atomic input. Set its end to cover its final turn, frame or sample. The library cannot detect a future fact embedded in an earlier text.

To review tests through noon, keep `end` at 12:00 and vary `as_of`. A late report can change the result. A test that took place after noon stays outside the requested window.

| Event time | Observation | Journal entry | What a noon review can use |
| --- | --- | --- | --- |
| 12:00 | 12:00 | Review requested | No report |
| 11:30 | 14:00 | Test passed | Passing result from 14:00 onward |
| 11:30 | 15:00 | Corrected to failed | Failing result from 15:00 onward |
| 12:10 | 12:11 | Another test | Never. Its event time follows the review. |

For an `as_of=t` read, pick the highest revision observed by `t` per user, stream and source. Drop deleted heads and heads ending after `t`. Never fall back to an older revision when a correction moves an event beyond the cutoff. The default cutoff is now. A late report can change the current interpretation of noon while the 13:00 view stays intact. Backdating **observation** explicitly changes that history.

A segment keeps its source's `at` and `end`. Its `interval` gives the absolute bounds of the observation. If offsets exceed the source duration, the segment keeps the source interval and its original locator. A source with no duration cannot place a later frame in absolute time. Split the source into stable entries when they arrive independently or need separate corrections.

`start` and `end` are inclusive overlap filters applied to the intervals of already visible segments. An early turn in an unfinished recording remains unavailable to `as_of`. Passing yesterday's `end` can include today's corrections. Pass yesterday's `as_of` to exclude them. Audit methods `get` and `versions` expose exact revisions up to both clocks, even after deletion. Logical deletion gives reproducible history and does not erase bytes.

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

When a stored interval is incomplete, the read reconstructs visible events in an isolated in-memory database using the current processor code. This can happen for an explicitly backdated observation, history predating a policy rebuild, or an intermediate time within a page with several changes to the same judgment. Normal late arrivals observed today are handled by validity intervals. See the [10,000-event comparison](snapshots.md) for the read and storage tradeoff.

### Rank evidence once

1. **Find the words.** Normalize Unicode and case, fold common English inflections and index overlapping Chinese and Japanese character pairs. The index includes distinct cues from the entire searchable text, including points. Long material costs more space. A single Chinese character uses literal lookup.
2. **Choose within scope.** Apply user, event window, snapshot, stream and explicit topic filters before selection. Processor reads also enforce the strict past and permitted origins. Use at most 24 distinct question terms. For each common term take the newest 64 matches, the oldest, and up to two near each of one hour, one day, a week, 30 days and a year before the latest match. For busy cues, sample up to three more matches at each eighth of the visible time span. For an empty query, sample the journal with 24 recent entries and the same older landmarks. A question with a calendar date also brings in up to 64 records ending on that UTC day or month. It can match a date even if no one wrote it down. The first explicit date is a cue. Use `start` and `end` to require a time window.
3. **Score the direct matches.** BM25 rewards specific words, with diminishing returns for repetition. Corpus and document frequency counts stop at 1,024 eligible segments. Length normalization uses candidate lengths. Very weak matches drop out. Longer questions normally require two matching occurrences. A cue in at most 1% of the counted records can stand alone if the score reaches half of the best match. Ties favor recency. Among the best 48 direct matches, two ready streams with complementary terms within 30 seconds can reinforce each other once.
4. **Recover context.** Follow at most four recorded citations per lead. With fewer than 12 matches, also probe up to six distinctive cues per lead, keeping links supported by shared identifiers or sufficient overlap. Start with at most four leads, then up to three new ones for one final step. After optional scoring, the strongest third of the requested page (up to 32 leads) can reopen adjacent turns in the same visible stream and topic within five minutes. A question can bring back its answer. A short named turn can bring back another speaker. A user exchange can also lead to the next user update. This step runs once and shares the result limit. An association can go in either direction inside the snapshot and never creates a provenance link.
5. **Keep the useful detail.** For a frequently repeated single cue, reserve room for an early match. Suppress repeated progress reports when space is tight. The overview reserves a short excerpt per result in rank order and spends spare characters finishing the strongest matches first. A user statement can keep its last sentence even when the generated reply is long. It looks for matching sentences and keeps speaker labels on each excerpt. For built-in messages and transcripts it can reopen individual points that were too long for the preview. Lines appear in event order in UTC. `budget` counts characters, including displayed dates, ellipses and line breaks. It defaults to 2,000. The same excerpts appear in `story.passages`, each with its time, link, visible source paths and clipping flag. The complete story can take much more space. Episodes keep the selected segments and `sources` keeps their distinct references. `truncated` flags sampling, dropped matches at selection or shortened excerpts. A false value cannot establish completeness.

`search` first tries a case-insensitive literal substring in topics, segment text and points. A multi-term miss can fall back to direct ranked matches. Pass `literal=True` for strict substring behavior. Only `topic=` applies an exact topic filter. A positional question still searches when a topic shares its name.

### What synchronizes two streams?

A shared URI declares a common recording, for example a microphone transcript and a frame sequence from one video. The SDK stores a user-scoped digest on eligible media segments. Use one stable URI per recording. Only ready segments with the same topic (including no topic) and different streams qualify. All query filters still apply. A timestamp by itself never identifies a recording.

For presentation, a point can join the interval containing it on another track. Intervals are half-open. For overlaps the earliest ending interval wins, then the latest start. With space for two results, recall also looks for a companion to its strongest match. For an interval it checks the closest point on either side of its midpoint and verifies the reverse assignment. Another continuous track covering the midpoint can also supply context. Retrieval never follows the companion to a third track. These associations affect the evidence a reader sees. They do not merge durable histories or imply causality.

### Add a similarity signal

`Memory(similarity=score)` lets an application provide a function taking `(question, passages)`. Use a trusted function. After applying the visibility filters, TiMem scores up to 64 local candidates and independently checks the newest 1,024 visible segments for paraphrases. This second set can include the full opening statement of a built-in exchange or a short excerpt of the previous speaker in the same stream and topic. Identical texts are scored once. Each tuple has at most 64 texts, with up to 17 calls per ranking. Text length is unbounded. Compare scores on the same scale across batches. A remote function can receive substantially more data than the final answer shows.

Return one finite number per passage, higher for better matches, or `None` to skip a passage. TiMem scales the scores on the local shortlist to its strongest match, then interleaves that ranking with independent semantic matches. Tied scores across the whole set provide no preference. A lone positive score can select a passage. Calibrate abstention in the callback when weak similarities should contribute nothing. [An offline English example](bge.md) uses cosine similarity and will score even unrelated passages.

The function runs synchronously inside the read transaction. It cannot reopen memory in the same execution context. Only use trusted callbacks and explicitly authorize any network transfer. Keep caches within one authorization boundary. Ingestion, replay, `ctx.recall`, chronological reads and `search` stay independent of the model.

### Read episodes and memories

`timeline` and `recall` reuse the saved episode membership for the snapshot. With a stream, topic or event window filter, they group only selected evidence to avoid carrying hidden records into the result. A custom `gap` regroups the selected members for display. If the top three results (or all when fewer) point to one memory with a change, an unfiltered question may recover the last confirmed state or the opening. If the page is full, at most one redundant result can be displaced, only when all selected evidence belongs to that memory. The strongest match stays. The limit counts selected segments before grouping, from 1 to 1,000. Defaults are 20 for search and trace, 100 for timeline and 50 for recall.

`memories` returns up to 20 histories by default, newest first. A query ranks histories by their matching evidence. A history opens up to 1,000 segments. Its stored highlights get space first. If a question contains cues missing from those excerpts, a ranked match in that history can supply a passage before the page fills up with recent detail. Only cues visible in the excerpt count. The returned `passages` and `highlights` follow the order of the overview. It sets `truncated` when members are omitted. Its `current` is the latest supported episode in that page. A question result from `recall` can span several memories. It has no single memory ID or current episode. Its `highlights` identify passages in overview order. They can be fewer than the selected segments when the text budget runs out.

Read budgets cap returned hints and overview size. They do not cap SQLite work, processor cost or original payload size. Literal search and some historical queries can scan many rows. A wide read policy or long dependency chain can trigger substantial replay. Batch high-rate samples into meaningful windows.

## Deployment boundary

Use a separate connection per thread and a local SQLite file. Readers see a consistent transaction. SQLite serializes writers. Processors and recognizers run synchronously inside transactions, so avoid slow network I/O and side effects. A processor cannot reenter the public memory API in the same execution context.

A handle created with `user=` rejects any other user. A shared handle routes each call using `user_id=`, defaulting to the separate `default` journal. Each query sees one user. SQLite files are unencrypted and contain the original journal, including retired revisions. Protect the file and implement access control before constructing a handle. This library cannot sandbox Python code. The first release has no distributed coordination, schema migration service or physical purge API.
