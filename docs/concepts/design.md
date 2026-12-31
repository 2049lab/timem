---
description: How TiMem connects observations across time, keeps original evidence accessible and revises conclusions as new information arrives.
---

# Design principles

A failed check on Monday and a successful one on Tuesday can both be accurate. An operator needs the latest supported result. An engineer investigating the failure needs the sequence of events and the evidence behind each one. TiMem derives both views from the same observations.

## Separate an episode from a continuing history

Grouping only by time can merge unrelated work happening in parallel and split one investigation at every overnight pause. TiMem makes two decisions for each new observation.

- **Which history does this belong to?** An identifier can connect observations across streams. Sometimes two earlier sources each supply a different clue. TiMem uses those complementary clues only when they point to a single history.
- **Is this still the same occurrence?** A long gap usually starts another episode. A change in a measured value can start one immediately, even when the readings are seconds apart.

A [memory](memory.md) can therefore span several episodes. A tentative report stays visible while the last supported episode remains current.

## Keep the overview short and the evidence accessible

A busy history can have thousands of nearly identical readings. Keeping only the latest few would hide when the state changed.

TiMem keeps links to the opening, the two newest observations, the latest confirmation and the latest confirmed change. For the remaining observations, whenever three groups of the same size and kind accumulate, TiMem combines the oldest two and keeps the newer of their two links. The number of links in the current overview grows logarithmically. The journal still grows with each write.

In a [replay of 2,400 hourly reports](../retention.md), one repair appeared in neither the overview nor the 1,000 segments returned for that history. A targeted query still found the original report.

## Build histories on write and select evidence on read

TiMem groups observations as they arrive, before anyone asks a question. A [query](retrieval.md) can then follow identifiers across histories or prioritize decisions over suggestions. Changing the ranking leaves the stored histories intact.

A shared identifier can bring two reports into the same result. A recorded citation establishes a stronger link. The processor read one report while producing the other.

## Let new evidence overturn a conclusion

A processor might recommend waiting because it found no test result in the preceding hour. TiMem records the time window it checked, even when the search came back empty.

If a delayed result falls inside that window, TiMem reevaluates the recommendation and the observations that depended on it. The [earlier snapshot](time.md) still shows why waiting made sense with the evidence available then.

For durable citations, keep the source revision and the snapshot time. Replaying evidence can split or merge episodes and change their IDs. See the [architecture](../architecture.md) for how TiMem tracks dependencies and reconstructs a history.
