"""Read a synthetic label locally, then reopen the original bytes from a memory."""

from __future__ import annotations

import shutil
import subprocess
import sys

from timem import Memory, Recognizer

# Fixed JavaScript for Automation. Only image bytes travel on stdin.
VISION = r"""
ObjC.import('Vision')
const data = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile
const request = $.VNRecognizeTextRequest.alloc.init
request.recognitionLevel = $.VNRequestTextRecognitionLevelAccurate
request.usesLanguageCorrection = false
const handler = $.VNImageRequestHandler.alloc.initWithDataOptions(data, $({}))
if (!handler.performRequestsError($.NSArray.arrayWithObject(request), null)) throw Error('OCR failed')
const lines = ObjC.unwrap(request.results).map(line => ObjC.unwrap(line.topCandidates(1).firstObject.string))
lines.join('\n')
"""


def engine() -> tuple[str, list[str]]:
    if tesseract := shutil.which("tesseract"):
        return "tesseract-eng-7", [tesseract, "stdin", "stdout", "-l", "eng", "--psm", "7"]
    if sys.platform == "darwin" and (tool := shutil.which("osascript")):
        return "macos-vision", [tool, "-l", "JavaScript", "-e", VISION]
    return "unavailable", []


def label(scale: int) -> bytes:
    """Draw CEDAR BOX 42 as a binary PPM. Each number represents five pixels."""
    glyphs = [
        (14, 17, 16, 16, 16, 17, 14),
        (31, 16, 16, 30, 16, 16, 31),
        (30, 17, 17, 17, 17, 17, 30),
        (14, 17, 17, 31, 17, 17, 17),
        (30, 17, 17, 30, 20, 18, 17),
        (0,) * 7,
        (30, 17, 17, 30, 17, 17, 30),
        (14, 17, 17, 17, 17, 17, 14),
        (17, 17, 10, 4, 10, 17, 17),
        (0,) * 7,
        (2, 6, 10, 18, 31, 2, 2),
        (14, 17, 1, 2, 4, 8, 31),
    ]
    white, black = b"\xff" * (3 * scale), b"\x00" * (3 * scale)
    width = 6 * len(glyphs) + 5
    padding = white * width * 3 * scale
    pixels = []
    for row in zip(*glyphs):
        ink = b"".join(black if g & (1 << x) else white for g in row for x in range(5, -1, -1))
        pixels.append((white * 2 + ink + white * 3) * scale)
    header = f"P6\n{width * scale} {13 * scale}\n255\n".encode()
    return header + padding + b"".join(pixels) + padding


def main() -> None:
    name, command = engine()
    calls = 0

    def recognize(raw: bytes) -> str | None:
        nonlocal calls
        calls += 1
        try:
            run = subprocess.run(
                command, input=raw, capture_output=True, timeout=20, check=True
            )
        except (OSError, subprocess.SubprocessError):
            print(f"{name} could not read the label. Check the local engine and language data.")
            return None
        return " ".join(run.stdout.decode("utf-8").split()) or None

    models = {"ocr": Recognizer(name + "-1", recognize)} if command else {}
    day_one, day_two = "2025-05-08T09:00:00Z", "2025-05-09T09:00:00Z"
    with Memory(recognizers=models) as m:
        raw = label(8)
        photo = m.add(
            stream="image",
            source="label",
            content=raw,
            want=("ocr",),
            at=day_one,
            observed_at=day_one,
        )
        # A second scan has different bytes and verified text from the scanner.
        before = calls
        scan = m.add(
            stream="image",
            source="scan",
            content=label(6),
            want=("ocr",),
            data={"ocr": "CEDAR BOX 42"},
            at=day_two,
            observed_at=day_two,
        )
        assert calls == before and m.content(scan) != raw
        m.add("Moved the cedar box to the attic.", at=day_two, observed_at=day_two)

        (early,) = m.memories(as_of=day_one)
        evidence = early.episodes[0].segments[0]
        assert early.sources == (photo,) and m.content(evidence.ref, as_of=day_one) == raw
        print(name, evidence.status, evidence.locator, evidence.text)
        if evidence.status == "pending":
            print("OCR pending. Use Tesseract with English data or macOS Vision.")
        elif evidence.text.upper() == "CEDAR BOX 42":
            story = m.memories("cedar box")[0]
            assert photo in story.sources and scan in story.sources
            print(story.overview)
        else:
            print("The reading differs from the printed label. Inspect the original image.")
        print("Recognition calls for the verified scan", calls - before)


if __name__ == "__main__":
    main()
