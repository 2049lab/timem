"""Start with a question. Follow the names that changed along the way."""

from datetime import datetime, timedelta, timezone

from timem import Memory

t = datetime(2024, 1, 3, tzinfo=timezone.utc)
day = timedelta(days=1)

with Memory(user="reader") as m:
    origin = m.add(
        "Permit RX17 was denied because the ramp was too steep.",
        stream="document",
        at=t,
        observed_at=t,
    )
    thread = m.add(
        [
            {"role": "user", "content": "Did we replace RX17?"},
            {"role": "assistant", "content": "Yes. QX31 is the new permit."},
            {"role": "user", "content": "How many seats do we need for dinner?"},
        ],
        at=t + 42 * day,
        observed_at=t + 42 * day,
    )
    now = t + 191 * day
    m.add("Meet for dinner at seven.", at=now, observed_at=now)
    application = m.add("Kestrel applied with QX31.", at=now, observed_at=now)

    question = "What happened with Kestrel?"
    # One question follows QX31 back through RX17 to the original refusal.
    story = m.recall(question)
    print(story.overview)
    assert story.sources == (origin, thread, application)
    assert "dinner" not in story.overview
    assert len(story.overview) <= 2000

    reply = story.episodes[1].segments[0].points[1]
    assert reply.locator == "$.messages[1].content"
    assert m.get(thread).data["messages"][1]["content"] in reply.text

    # Correct the bridge without overwriting what the team knew earlier.
    m.update(thread, messages=["QX31 replaced YT52."], observed_at=now + day)
    assert origin not in m.recall(question).sources
    assert origin in m.recall(question, as_of=now).sources
