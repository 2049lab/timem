"""Group a photo sequence by time and a supplied album, keeping uncatalogued frames."""

from datetime import timedelta

from timem import Context, Event, Finding, Memory, Stream


def photo(event: Event, ctx: Context) -> Finding:
    (original,) = ctx.default()
    return Finding(
        original.text,
        topic=event.data["album"],
        locator=original.locator,
        status=original.status,
    )


def main():
    with Memory(streams=[Stream("roll", "image", processor=photo)]) as m:
        frames = [
            ("09:00", "pier", "Blue boat"),
            ("09:01", "market", "Flower stall"),
            ("09:02", "pier", None),
            ("09:04", "pier", "Boat leaving"),
            ("14:30", "pier", "Empty mooring"),
        ]
        for i, (time, album, caption) in enumerate(frames):
            m.add(
                stream="roll",
                source=str(i),
                uri=f"file:frame-{i}.jpg",
                at=f"2024-05-03T{time}:00Z",
                data={"album": album, "caption": caption},
            )
        story = m.recall("pier", gap=timedelta(minutes=5))
        assert [len(ep.segments) for ep in story.episodes] == [3, 1]
        middle = story.episodes[0].segments[1]
        assert middle.status == "pending" and m.get(middle.ref).uri == "file:frame-2.jpg"
        print(story.overview)
        # A later human caption is a revision, leaving the original frame address intact.
        revised = m.update(middle.ref, data={"album": "pier", "caption": "Loose rope"})
        assert m.search("rope")[0].ref == revised and m.get(revised).uri == "file:frame-2.jpg"


if __name__ == "__main__":
    main()
