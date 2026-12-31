"""Trace a reported cause of failed orders and compare it with a corrected diagnosis."""

from datetime import datetime, timedelta, timezone

from timem import Memory

t = datetime(2025, 1, 1, tzinfo=timezone.utc)
day = timedelta(days=1)

with Memory(user="reader") as m:
    report = m.add(
        "The database connection pool reached its limit.",
        stream="document",
        at=t,
        observed_at=t,
    )
    messages = [
        {"role": "user", "content": "What caused the checkout service outage?"},
        {"role": "assistant", "content": "The database connection pool was full."},
        {"role": "user", "content": "When is the next deployment?"},
    ]
    thread = m.add(messages, at=t + day, observed_at=t + day)
    now = t + 2 * day
    m.add("The next deployment starts at noon.", at=now, observed_at=now)
    note = m.add(
        "Orders failed during the checkout service outage.",
        at=now,
        observed_at=now,
    )

    question = "Why did orders fail?"
    # Only the note mentions orders. The chat connects the outage to the pool.
    assert [hit.ref for hit in m.search("orders")] == [note]
    story = m.recall(question)
    print("Before correction")
    print(story.overview)
    assert story.sources == (report, thread, note)
    assert "deployment" not in story.overview
    assert len(story.overview) <= 2000

    reply = story.episodes[1].segments[0].points[1]
    assert reply.locator == "$.messages[1].content"
    assert m.get(thread).data["messages"][1]["content"] in reply.text

    # Correct the diagnosis while keeping the original reply in the earlier snapshot.
    corrected = {"role": "assistant", "content": "An expired certificate caused the outage."}
    m.update(thread, messages=[messages[0], corrected, messages[2]], observed_at=now + day)
    revised = m.recall(question)
    print("After correction")
    print(revised.overview)
    assert report not in revised.sources
    assert corrected["content"] in revised.overview
    assert m.recall(question, as_of=now).sources == story.sources
