---
description: Why TiMem stores observations, groups them into histories and selects evidence separately for each question.
---

# Design principles

A source can be corrected. New evidence can change how records fit together. A different question can call for different excerpts. TiMem handles each change separately.

## Separate an episode from a continuing history

Time alone can group unrelated records that arrived together. A shared subject alone can collapse months of changes into a single event.

An **episode** groups observations of one occurrence. A [memory](memory.md) connects episodes about the same subject. This preserves both the order of changes and the latest supported state. An unconfirmed observation stays visible without replacing that state.

## Keep the overview short and the evidence accessible

Showing only recent records can hide the last change. TiMem keeps links to the beginning, recent observations and the latest confirmed state and change. It keeps fewer links to older, repetitive details.

The [overview](../retention.md) grows slowly. The original records still take space, and a targeted search can find details the overview leaves out.

## Build histories on write and select evidence on read

TiMem updates histories as records arrive. Each [query](retrieval.md) selects and ranks evidence for its own purpose, possibly across several histories. Changing the ranking leaves stored groups intact.

Two records can appear together because they match the query. A citation tells you that a processor actually read one while producing the other.

## Let new evidence overturn a conclusion

Even a missing record can affect a conclusion. TiMem tracks the time windows a processor checked, including searches that returned nothing. A late record inside a window can trigger a new calculation and update dependent results.

The [event time and observation time](time.md) let you distinguish what happened from what was known at a given point. See the [architecture](../architecture.md) for how TiMem rebuilds affected histories.
