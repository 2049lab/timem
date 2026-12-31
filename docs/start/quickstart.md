---
description: Connect a recording, a screenshot and a CI log in TiMem. Find a report with no matching keyword and trace the failure to the original transcript.
---

# Quickstart

A recording says the checkout test failed. The next day’s CI log says the payment callback check passed. The two records share no distinctive words. What could connect them?

Add a screenshot caption that mentions both the checkout test and the payment callback. Run this example in memory, with no model, API key or media files. The application supplies the transcript and caption.

## Install TiMem

On macOS or Linux, use Python 3.9 or later. For Windows, see [Installation](install.md).

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install timem-core==0.9.0
```

## Run the example {#run}

Save this as `checkout.py`. Start with a recording, an unrelated reminder and the next day’s log. Query once, then add the first day’s screenshot. No input has a topic label.

```python
from timem import Memory

with Memory() as m:
    audio = m.add(
        stream="audio", source="run.wav",
        at="2026-05-07T09:00:00Z", end="2026-05-07T09:00:20Z",
        data={"chunks": [
            {"start": 0, "end": 10, "text": "Checkout smoke test started."},
            {"start": 10, "end": 20, "text": "Checkout smoke test failed."},
        ]},
    )
    m.add("Publish the SDK docs.", at="2026-05-07T09:03:00Z")
    log = m.add(
        "Payment callback check now passes (HTTP 200).",
        stream="activity", source="ci.log", at="2026-05-08T09:00:00Z",
    )
    before, = m.memories("checkout")
    print("Before:", [ref.source for ref in before.sources])

    screen = m.add(
        stream="image", source="ci.png", at="2026-05-07T09:05:00Z",
        data={"caption": "Checkout smoke test failed. Payment callback returned HTTP 403."},
    )
    history, = m.memories("checkout")
    print("After:", [ref.source for ref in history.sources])
    print("Episodes:", [episode.phase for episode in history.episodes])

    failed = history.episodes[0].segments[1]
    print("Evidence:", failed.locator, failed.text)
    assert history.sources == (audio, screen, log)
    assert history.current.segments[0].ref == log
    assert m.get(failed.ref).data["chunks"][failed.part]["text"] == failed.text
    assert {s.ref for s in m.search("checkout")} == {audio, screen}
    assert m.recall("checkout").sources == history.sources
```

```sh
python checkout.py
```

```text
Before: ['run.wav']
After: ['run.wav', 'ci.png', 'ci.log']
Episodes: ['started', 'changed']
Evidence: $.chunks[1] @ 10s–20s Checkout smoke test failed.
```

## Why did the log appear?

The caption supplies two clues. “Checkout smoke test” matches the recording and “Payment callback” matches the log. TiMem processes the evidence in event order. The failure on May 7 and the callback check on May 8 become two episodes of one history. The reminder to publish documentation stays separate despite arriving minutes later.

| Call | What it returns here |
| --- | --- |
| `search("checkout")` | Three matching segments from the recording and screenshot. |
| `memories("checkout")` | A two-day history that includes the log, even though the log never says checkout. |
| `recall("checkout")` | Evidence selected for this question, drawn from the same three sources. |
| `get(failed.ref)` | The original audio record. Its second transcript entry covers seconds 10–20. |

The grouping rules marked the second episode as `changed`. The log confirms that the payment callback passed its check. Verifying the whole checkout flow still requires an end-to-end test.

## Next steps

- [Memory model](../concepts/memory.md) connects segments, episodes and memories.
- [Design principles](../concepts/design.md) explains why a shared history and a shared occurrence need separate decisions.
- [Sync a data feed](../guides/production.md) moves the example into a persistent SQLite file.
