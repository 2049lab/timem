"""A local equipment check with synthetic signals and operator-supplied subtitles."""

from __future__ import annotations

import io
import math
import wave

from timem import Memory, Recognizer


def recording() -> bytes:
    """Two 250 ms tones separated by 500 ms of silence."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(1)
        wav.setframerate(8000)
        tone = bytes(
            128 + round(80 * math.sin(2 * math.pi * 440 * i / 8000)) for i in range(2000)
        )
        wav.writeframes(tone + bytes([128]) * 4000 + tone)
    return buf.getvalue()


def main() -> None:
    calls = []

    def summarize(transcript: str) -> str:
        calls.append(transcript)
        return " / ".join(transcript.splitlines())

    recognizer = Recognizer("join-lines-1", summarize, requires=("transcript",))
    subtitles = [
        {"text": "Calibration tone", "start": 0, "end": 0.25},
        {"text": "Repeat tone", "start": 0.75, "end": 1},
    ]
    with Memory(recognizers={"summary": recognizer}) as m:
        # The supplied timecodes provide words. Only energy is inferred from PCM.
        raw = recording()
        clip = m.add(
            stream="audio",
            source="test-1",
            content=raw,
            data={"subtitles": subtitles},
            want=("acoustic", "summary"),
            at="2025-04-01T10:00:00Z",
            end="2025-04-01T10:00:01Z",
        )
        sound = m.get(clip).data["acoustic"]
        assert sound["onsets"] == [0, 0.75]
        assert m.content(clip) == raw
        print("Measured tone onsets", sound["onsets"])
        print("Operator log", m.get(clip).data["summary"])
        m.update(clip, topic="equipment")
        assert len(calls) == 1
        print("Source location", m.search("quiet")[0].points[1].locator)

        # The order comes from the camera. Compare measured grids, without a captioner.
        frames = []
        for i, light in enumerate((20, 20, 240)):
            pixels = b"P6\n2 2\n255\n" + bytes([light]) * 12
            frame = m.add(stream="image", source=f"lamp-{i}", content=pixels)
            frames.append(m.get(frame).data["visual"])
        roll = m.add(stream="image", data={"frames": frames}, want=("changes",))
        steps = m.get(roll).data["changes"]
        assert steps[0]["delta"] == 0 and steps[1]["delta"] > 0.8
        print(
            "Largest brightness change at frame", max(steps, key=lambda x: x["delta"])["index"]
        )

        sensor = m.add(
            stream="sensor",
            data={"samples": [0, 0, 5, 5, 0, 0], "hz": 2, "threshold": 3, "unit": "V"},
        )
        print("Voltage crossings", m.get(sensor).data["motion"]["changes"])

        unresolved = m.add(stream="image", uri="camera:next", want=("visual",))
        assert m.get(unresolved).data["pending"] == {"visual": "unavailable"}


if __name__ == "__main__":
    main()
