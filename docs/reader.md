# From a question to the original evidence

A chat reply says “Under the willow.” A later note records a change of plan. Write both to the same user's memory and call `recall` once across streams.

```python
from datetime import datetime, timedelta, timezone

from timem import Memory

at = datetime(2025, 3, 20, 15, tzinfo=timezone.utc)
later = at + timedelta(minutes=2)

with Memory() as m:
    m.add(
        messages=[
            {"role": "user", "content": "Where did you leave the spare key?"},
            {"role": "assistant", "content": "Under the willow."},
        ],
        source="exchange-17",
        at=at,
        observed_at=at,
    )
    m.add(
        "I moved the spare key to the blue box.",
        stream="notes",
        source="note-42",
        at=later,
        observed_at=later,
    )

    cutoff = later
    story = m.recall("Where is the spare key?", as_of=cutoff, limit=8, budget=1200)
    print(story.overview)
    for p in story.passages:
        print(p.at.isoformat(), p.text, p.locators, p.truncated)
        event = m.get(p.link.ref, as_of=cutoff)
        print(event.text or event.data["messages"])
```

## Read the evidence

`m.add(messages=...)` defaults to the chat stream. Plain text defaults to notes. Give each independent record a stable source ID. Omit the stream filter on `recall` to search across the user's streams.

Use UTC timestamps. `at` records when something happened and `observed_at` records when it became known. Set `cutoff = at` above to see the exchange before the later note was available. Keep the same user and cutoff when opening a source.

Start with `story.overview`. For a reader prompt, use the dated excerpts in `story.passages`. Use `limit` to bound direct hits and `budget` to control text length in characters. Allow extra room for dates, formatting and instructions.

Each passage carries a `link` to the evidence, a timestamp `at`, the selected `text` and `locators` within the source. If `truncated` is true, some text was omitted. Use `m.get(p.link.ref, as_of=cutoff)` to inspect the exact source revision. A matching source alone cannot tell you whether the excerpt contains the answer.

## Optional scoring

The default runs offline without model weights. Configure `Memory(similarity=score)` only with a trusted scorer. It receives the query and batches of up to 64 texts, which can include visible messages, replies and neighboring context. Return one score per text in input order. Use a [local scorer](bge.md) to keep that material on the device.
