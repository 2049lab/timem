---
description: See how TiMem aligns media, connects episodes across days, retrieves original evidence and revises conclusions when records change.
---

# Features

One experiment can leave three different records. One test can run again tomorrow. TiMem groups observations of the same occurrence and connects separate occurrences into a history you can query. The first five examples run locally without a model.

## Match a spoken instruction to a measurement {#multimodal}

When the operator said “Rotate the prism,” which signal changed? In the [optics experiment](sequences.md), a frame changes and the voltage rises from 1 to 4 V during the same second. Each measurement points back to its original samples.

For separate tracks, supply a shared recording URI and aligned timestamps. A frame can then lead to the matching utterance even if their descriptions share no words. Timing alone cannot establish cause.

## Connect episodes across days {#history}

In the [Quickstart](start/quickstart.md), a checkout test recording shares no distinctive words with the next day’s payment callback log. A screenshot caption mentions both. TiMem connects the records into one history and keeps the two results in separate episodes. [Historical snapshots](concepts/time.md) show the grouping before the screenshot arrived.

## Follow a clue back to the original {#evidence}

Ask about [Kestrel](../examples/untagged.py). An application names permit QX31, a chat links QX31 to RX17, and an older document explains why RX17 was denied. Correct the chat and the old refusal drops out of the current answer.

A short overview can omit important details. In a [synthetic replay of 2,400 hourly reports](retention.md), one repair fell outside both the overview and the 1,000-source page. Three targeted queries recovered all three repairs. Each [excerpt](reference/types.md) identifies the source revision and location for verification.

## Rank decisions ahead of suggestions {#ranking}

The [Atlas example](retrieval-pipeline.md) returns a MySQL suggestion for a catch-up and the earlier PostgreSQL decision for a design review. Label messages on write, then change the ranking per query. Only retrieved candidates can move up.

## Revisit a decision when evidence arrives late {#replay}

At 17:00, a [sound check review](../examples/connector.py) finds no result. TiMem remembers the time window the [processor](processors.md) checked. When the 16:45 report arrives, changes or gets withdrawn, TiMem reruns dependent processors. Correcting the report clears the check. Withdrawing it puts the review back on hold. Grouping can also change from the earliest affected event onward.

## Track a question as methods change {#readers}

Add [optional models](models.md) for captions, transcription or grouping. For longer histories, the offline [intention reader](directions.md) distinguishes a renewed wish from an explicit report of restarting. The [pursuit reader](pursuits.md) uses a model you supply to read new evidence independently, then compare it with earlier attempts and counterexamples. An inferred goal still needs the person's confirmation.
