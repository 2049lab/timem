# How timem reconstructs an experience

A source is the unit of correction. A segment is the unit of retrieval. Each segment has one direct source and zero or more links to earlier segments consulted by its processor.

```mermaid
flowchart LR
    A[Source revisions] --> B[Visible event]
    B --> C[Stream processor]
    C --> D[Segments and points]
    D --> E[Episodes by topic and gap]
    E --> F[Story]
    C -->|bounded read| H[Earlier segments]
    H -->|hints| C
    C --> W[Watched intervals]
    W -->|on a matching write| R[Replay affected sources]
    R --> C
```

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
4. Remove affected projections and watches. Rebuild live heads by increasing end time. A dependency must finish strictly before the reader starts, so even mutually readable streams form an acyclic graph of **events**. Same-time and overlapping events can meet in an episode.
5. Commit the journal, segments and watches together. A processor error rolls back all three.

`Segment.basis` records the union of returned hints for the entire invocation. A segment link addresses a version and part within a snapshot. Resolve it with `trace` in the same snapshot. Reprocessing can change a part without changing its direct source revision. Save the cutoff for a reproducible historical read. `trace` rejects a missing or changed root and reads edges from storage. It records dependencies, including evidence that a processor considered and discarded.

## Read path and cost

- The current projection has user/time, stream/time and topic/time indexes. Current reads use it directly. Literal substring matching can scan candidate segments. Raw originals are loaded only when requested or reprocessed.
- If later observations exist, a historical read projects visible events into an isolated in-memory index. This costs a replay of visible inputs. It uses the **currently configured** processor code and rules. Keep processors deterministic and version their inputs. No model version or external state is recovered automatically.
- A query selects the most recent matching segments by end, stream, source and part. Limits are 1–1,000. Defaults are 20 for search and trace, 100 for timeline and 50 for recall. Recall fetches one extra match to detect truncation. Narrow the time range for older stages.
- Grouping sorts the selected segments by start time. Each topic keeps its own open episode. A gap larger than the configured threshold after the furthest end starts another episode. Untagged sources only group with themselves. No stored episode can outlive a correction.
- A wide read policy, long dependency chain or large batch can cause expensive replay. The read budget caps returned hints, without bounding database scan cost or arbitrary processor work. Batch high-rate samples into meaningful windows.

## Deployment boundary

Use a separate connection per thread and a local SQLite file. Readers see a consistent transaction. SQLite serializes writers. Processors run synchronously inside transactions, so avoid slow network I/O and side effects. A processor cannot reenter the public memory API in the same execution context.

Each handle is bound to one user. SQLite files are unencrypted and contain the original journal, including retired revisions. Protect the file and implement access control before constructing a handle. This library cannot sandbox Python code. The first release has no distributed coordination, schema migration service or physical purge API.
