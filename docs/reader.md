# From a conversation to a reader prompt

A search hit can say “under the willow” without saying what was left there. A later turn may be the only record of a change of plan. The [reader example](../benchmarks/reader.py) keeps an exchange together and opens a little of the conversation on either side.

Run this from a checkout. It only needs Python.

```sh
PYTHONPATH=src:benchmarks python - <<'PY'
from datetime import datetime, timedelta, timezone
from reader import contexts

at = datetime(2025, 3, 20, 15, tzinfo=timezone.utc)
turns = [
    (at, "user", "Where did you leave the spare key?"),
    (at + timedelta(seconds=1), "assistant", "Under the willow."),
    (at + timedelta(minutes=2), "user", "I moved it to the blue box."),
]
for passages in contexts([("garden", turns)], ["Where is the spare key?"]):
    for p in passages:
        print(p.at.isoformat(), p.text, p.positions)
PY
```

The first passage contains both sides of the exchange. The second contains the correction. Each pair in `positions` is a zero-based session and turn index into the input. It points to the original turn even when only part of the text fits. Keep the positions for inspection and send the dated excerpts to your reader.

## What goes in

Supply one authorized snapshot for one person. Each pair contains a stream name and a session of turns in chronological order. Give independent conversations different stream names. A stream can span sessions, so related messages can still support each other during ranking. Every supplied turn is visible to every question in the call. For a different authorization scope or historical cutoff, build a fresh snapshot. For live updates, revocations and historical reads use the [SDK](architecture.md) directly.

## How much is read

1. Store a human message with its following `assistant` and `tool` turns as one exchange. Named participants otherwise keep their own turns.
2. Ask `Memory.recall` for up to 15 segments by default. Pass `limit=` to change the number of direct hits. Pass an optional [local similarity scorer](bge.md) with `similarity=score`. The default runs offline without weights.
3. Reopen at most one exchange on each side in the same session, with start times at most five minutes apart. Prefer neighbors that support multiple hits. Never expand a neighbor again.
4. Share a character budget across the results. The default is 12,600. Set `budget=` to an integer of at least 64. Each neighbor can use up to 420 characters. Short passages release space to longer direct matches. A single direct hit can keep its whole reply if it fits. Timestamps and any enclosing prompt are extra. Present the passages in event order.

For a larger context, call `contexts(sessions, questions, limit=30, budget=25200)`.
This uses the same search and clipping logic with more room for evidence. More
context can distract the reader. Replaying only the questions that were missed
measures recoveries. It cannot tell you how many previously correct answers a
different budget would lose.

The available space matters when a reply contains a list, table or explanation that concludes with the answer. Compare runs by inspecting the actual text sent to the reader. A source ID that survived retrieval cannot guarantee the answer survived clipping.

This is a reproducible prompt-building example in the repository. The extra turns and optional scorer can both change the result and the cost. Log the actual rendered length. Keep answer keys, grading and evidence annotations outside retrieval. When comparing two runs, count both newly correct answers and regressions on the same questions.
