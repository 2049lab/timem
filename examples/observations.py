"""Follow an unnumbered receipt as a photograph arrives, changes and is withdrawn."""

from datetime import datetime, timedelta, timezone

from timem import Change, Memory


def day(n: int) -> str:
    return (datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=n)).isoformat()


def observation(key: str, stream: str, n: int, block: dict) -> dict:
    kind, subtype = stream.split("/")
    return {
        "kind": kind,
        "subtype": subtype,
        "segment_id": f"excerpt-{key}",
        "entries": [{"at": day(n), "source": {"item_id": key}, "content": [block]}],
    }


def photo(destination: str) -> dict:
    # The host has already described the photograph.
    return observation(
        "label",
        "media/image",
        7,
        {
            "type": "image",
            "ref": {"blob_id": "label.png"},
            "description": f"Parcel Z17 ships to {destination}.",
        },
    )


def main() -> None:
    with Memory(user="reader") as m:
        page = {
            "segments": [
                observation(
                    "inventory",
                    "document/note",
                    0,
                    {"type": "text", "text": "Parcel Z17 contains a brass compass."},
                ),
                observation(
                    "voice",
                    "conversation/transcript.ambient",
                    14,
                    {"type": "text", "text": "Juniper received the compass."},
                ),
                observation(
                    "manual",
                    "document/doc",
                    14,
                    {"type": "text", "text": "Parcel R54 contains a brass compass."},
                ),
            ]
        }
        m.ingest(page, observed_at=day(14))
        (label,) = m.ingest(photo("Juniper"), revision=1, observed_at=day(15))
        m.ingest(photo("Maple"), revision=2, observed_at=day(16))
        m.ingest(photo("Juniper"), revision=3, observed_at=day(17))
        m.ingest(Change(label.stream, label.source, 4, deleted=True, observed_at=day(18)))

        # Revisit each point after all the revisions. The only query is the parcel ID.
        for n, expected in enumerate([1, 3, 2, 3, 1], start=14):
            (history,) = m.memories("Z17", as_of=day(n))
            answer = m.recall("Z17", as_of=day(n))
            assert set(answer.sources) == set(history.sources)
            assert len(history.sources) == expected
            assert ("received" in answer.overview) == (n in (15, 17))
            assert "R54" not in answer.overview
            print(f"Day {n} · {expected} sources\n{answer.overview}\n")
        assert len(m.search("Z17", literal=True, as_of=day(15))) == 2
        (hit,) = m.search(stream="media/image", as_of=day(15))
        print("Photograph", m.locate(hit, as_of=day(15))["blob_id"])


if __name__ == "__main__":
    main()
