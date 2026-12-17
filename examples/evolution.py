"""A first lesson, a late photo, a milestone and a correction. No labels or model."""

from timem import Memory

lesson = "2025-05-03T09:00:00Z"
ride = "2025-05-10T17:00:00Z"
arrival = "2025-05-11T13:00:00Z"
correction = "2025-05-12T10:00:00Z"

with Memory() as m:
    chat = m.add(
        ["今天去河边教小满骑车吗？", "好，先扶着后座。"],
        at=lesson,
        observed_at=lesson,
    )
    m.add("回家路上买牛奶。", at=lesson, observed_at=lesson)
    diary = m.add("小满今天第一次不用我扶，自己骑了二十米。", at=ride, observed_at=ride)
    photo = m.add(
        stream="image",
        at="2025-05-03T09:25:00Z",
        observed_at=arrival,
        data={"caption": "在河边练骑车，我扶着小满的后座。"},
    )
    revised = m.update(
        diary, text="小满今天第一次不用我扶，自己骑了十二米。", observed_at=correction
    )

    before = m.memories("小满", as_of=ride)
    later = m.memories("小满", as_of=arrival)[0]
    now = m.memories("小满")[0]
    # Without the link in the photo caption, the two accounts remain separate.
    assert {s.sources for s in before} == {(chat,), (diary,)}
    assert later.sources == (chat, photo, diary)
    assert now.sources == (chat, photo, revised)
    assert now.id == later.id
    assert [e.phase for e in now.episodes] == ["started", "changed"]
    assert len(m.timeline()) == 3
    assert m.recall("小满学骑车的事").sources == now.sources
    print(now.overview)
    for ep in now.episodes:
        print(ep.at.date(), ep.phase, [(s.ref.stream, s.locator) for s in ep.segments])
    print("Original entry:", m.get(diary).text)
    print("Corrected entry:", m.get(revised).text)
