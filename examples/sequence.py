"""One simulated optics run. Find the line that accompanied two measured changes."""

from __future__ import annotations

from timem import Memory


def main() -> None:
    # Both patterns have the same mean intensity. The bright tile changes sides.
    data = {
        "chunks": [
            {"start": 0, "end": 1, "speaker": "Ivy", "text": "Hold steady."},
            {"start": 1, "end": 2, "speaker": "Jules", "text": "Rotate the prism."},
            {"start": 2, "end": 3, "speaker": "Ivy", "text": "Lock the mount."},
        ],
        "frames": [
            {"seconds": 0, "grid": [0, 255]},
            {"seconds": 1, "grid": [255, 0]},
            {"seconds": 2, "grid": [255, 0]},
        ],
        "samples": [1, 1, 4, 4, 4, 4],
        "hz": 2,
        "unit": "V",
        "annotations": [{"seconds": 1.5, "label": "narrow beam"}],
    }
    with Memory() as m:
        ref = m.add(
            stream="video",
            source="optics-run",
            at="2025-02-23T09:00:00Z",
            end="2025-02-23T09:00:03Z",
            data=data,
            want=("motion", "changes"),
        )
        story = m.memories("prism beam", limit=1)[0]
        turn = next(s for ep in story.episodes for s in ep.segments if "prism" in s.text)
        assert turn.ref == ref
        print(turn.locator)
        for point in turn.points:
            print(f"  {point.text}  [{point.locator}]")
        assert [p.stage for p in turn.points] == ["unknown", "change", "change", "annotations"]
        assert m.get(turn.ref).data["changes"][0]["delta"] == 1
        assert len(m.search("steady")[0].points) == len(m.search("mount")[0].points) == 1


if __name__ == "__main__":
    main()
