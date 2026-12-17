"""Map pages from a fictional rehearsal log to a local index and return JSON evidence."""

import json

from timem import Change, Context, Event, Finding, Memory, Ref, Stream, to_json


def adapt(row: dict) -> Change:
    if row.get("removed"):
        return Change("sound", row["id"], row["edit"], deleted=True)
    return Change(
        "sound",
        row["id"],
        row["edit"],
        at=row["checked"],
        text=row["result"],
        topic="concert",
        uri=f"archive:checks/{row['id']}/{row['edit']}",
    )


def doors(event: Event, ctx: Context) -> Finding:
    checks = ctx.history("sound", topic=event.topic, limit=1)
    if checks and checks[0].text == "clear":
        return Finding("Sound check passed.")
    return Finding("Wait for sound clearance.")


def main() -> None:
    streams = [
        Stream("sound", "activity"),
        Stream("doors", processor=doors, read=("sound",)),
    ]
    with Memory(streams=streams) as m:
        m.add(
            "Review", stream="doors", source="show", topic="concert", at="2024-03-05T17:00:00Z"
        )
        row = {"id": "mic", "checked": "2024-03-05T16:45:00Z", "edit": 7, "result": "noisy"}
        first = [adapt(row)]
        refs = m.ingest(first)
        assert "Wait" in m.recall("concert").overview

        m.ingest([adapt({**row, "edit": 8, "result": "clear"})])
        assert m.ingest(first) == refs  # An old page can arrive again after a restart.
        current = m.search(stream="doors")[0]
        assert current.text == "Sound check passed."

        # The host can render a result and resolve its supporting original on demand.
        reply = to_json(m.trace(current))
        review, check = json.loads(reply)
        assert review["basis"][0]["ref"] == check["ref"]
        assert m.get(Ref(**check["ref"])).uri == "archive:checks/mic/8"
        print(reply)

        m.ingest([adapt({"id": "mic", "edit": 9, "removed": True})])
        assert "Wait" in m.recall("concert").overview
        assert not m.search(stream="doors")[0].basis


if __name__ == "__main__":
    main()
