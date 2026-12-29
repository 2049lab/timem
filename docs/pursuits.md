# How a pursuit changes

A family starts a field guide so a child can identify birds. Sketching plumage works in daylight. When the child struggles at dusk, the family records calls. A later note says the child still confuses two species.

The **pursuit** is helping the child identify birds. The book is one possible means. The light is a constraint. The recordings are another attempt. The last observation challenges the sufficiency of that approach. It does not establish that the family abandoned the book or stopped caring about birds.

A topic such as “birds” would also gather unrelated articles. A list of goals would split the book and the recordings. A summary written for each month would change at arbitrary boundaries. The question that persists across those attempts gives the history a stable point of reference.

## What the model produces

| Object | Meaning | Source of authority |
| --- | --- | --- |
| Passage | Someone said or recorded something at a given time | An authorized original and its attribution |
| Observation | What was being considered, tried or constrained at that moment | A model proposal bound to passages from that moment |
| Pursuit | A working interpretation of the result or question that connects observations | Its founding statement and a history of proposed connections |
| Revision | How a new observation bears on a pursuit | A separate reading of new and prior evidence |
| Owner decision | An adopted goal, commitment, relationship or declaration of completion | The owner |

A working interpretation can be useful even when the owner never declared a goal. The model can hypothesize a common purpose across attempts. A stated reason is stricter. It must be a contiguous excerpt from a cited owner statement with a purpose cue. Leave it empty if that test fails.

### Read before recalling

1. Put authorized passages into occurrence order. Deduplicate exact identities and reject conflicting versions. Use bounded batches for inference. Their edges have no semantic meaning.
2. Read a batch without sending old questions or answers. Extract specific observations and bind their references. A document can supply background. A personal observation needs an owner statement.
3. Retrieve a bounded set of prior questions by their evidence, including roots, recent developments and the latest challenge or constraint. A candidate must have an anchor in both sets of original statements. Score overlapping terms and retain the strongest eligible prior question per proposal for review. This limits accidental links and can miss genuine semantic relations when every identifying term changes. The title is a retrieval hint. Older model conclusions cannot serve as primary evidence.
4. Let a second reading propose links. It can select an existing pursuit, label the relationship and describe the change. It may propose a revised description of the shared aim. It cannot rewrite a new observation, change its reason, supply an original ID or move a citation. If no connection is supported, keep the new observation separate.
5. Append the revision. A predecessor identifies the previous observation on that pursuit. It implies neither causation nor replacement. A new attempt leaves previous methods open. A counterexample adds evidence against a reading. No revision destroys the earlier account.

Possible relationships are 提出 (a new question), 尝试 (a method or experiment), 约束 (a condition or limitation), 修正 (a changed account), 反证 (evidence against an interpretation) and 延续 (more evidence). They describe the contribution of an observation. They are independent of the completion state of any saved goal.

### What time means

The dates of the underlying events, the period intended by the speaker and the time a reading becomes available answer different questions. A new fact can change today's interpretation of an older decision. It must never appear as evidence in the old view. Use the whole input interval to decide if a reading is visible. Use its cited dates to place it along the axis. A long period with no evidence cannot imply completion or abandonment. See [explicit horizons](directions.md) for the separate intention reader.

### Replay

`timem.pursuits.evolve(packets, model, cache, limit=3, current=...)` uses the same passage and model formats as [reflection](reflection.md). It returns observations in chronological order, replacement cache data and completed work units. Use `work_count(packets)` with the same inputs. A unit covers at most 16 short passages and normally up to 2,000 characters. Hosts should bound individual excerpts. A partial final unit can change as passages arrive.

Cache observation proposals separately from their links. The read cache depends on the original batch and reader versions. A link also depends on its candidates, prior heads and source context. After a correction, the host may reuse unaffected independent readings while recomputing dependent links.

The track ID derives from the first supporting owner passage and the position of the proposal at that anchor. Rewording the question alone preserves identity. A changed founding passage, different proposals at that anchor or a new attribution may produce different identities. Keep the original data authoritative. Rebuild derived state after permission or version changes. Persist only when the host confirms the same input generation. Use a separate protected cache for each person.

### Falsifiable properties

- Moving the same observations across calendar or transport boundaries produces the same result for identical model replies.
- Appending evidence preserves sealed earlier observations. Changing a source withdraws the affected interpretation and prevents reuse of dependent links.
- A tempting earlier explanation is absent from the first reading of new material. Even a contradictory second output cannot rewrite those observations.
- A shared title, an overlap in dates or a change in activity level cannot establish that a particular goal was adopted or achieved.

The reader currently selects a single pursuit per observation. Several observations may cite the same passage. A genuine shared means can serve more than one purpose, so the current projection may understate those connections. Sampling, attribution, retrieval and inference can all fail independently. Direct evidence remains available for inspection.
