# From a recording to its evidence

Pass bytes you are authorized to read as `content`. Add any existing captions,
transcripts or measurements in `data`. The SDK never opens a URI.
[Run the example](../examples/media.py) with Python alone.

```sh
PYTHONPATH=src python examples/media.py
```

A recording can have useful timing even if nobody has transcribed it.
The example generates two tones, measures a quiet interval, and reuses
operator-supplied subtitles. The names of the tones come from those subtitles.

For a local image captioner, see [models](models.md). For offline transcription,
see [speech](speech.md). The [sequence example](sequences.md) shows how a
timed turn can carry changes measured in that same recording.

## Try OCR without sending an image anywhere

[The local OCR example](../examples/local_ocr.py) draws a label in memory,
runs a recognizer on its pixels, and follows the resulting memory back to the
original image. The fixture uses no installed fonts, image libraries or files.

```sh
PYTHONPATH=src python examples/local_ocr.py
```

The example uses the first available option below. It downloads nothing.

1. A local `tesseract` executable with English language data. Check that
   `tesseract --list-langs` includes `eng`. The command reads a single line
   from the image using `--psm 7`.
2. On macOS without Tesseract, the built-in Vision text recognizer through
   `osascript`. Only the image bytes travel on standard input.

The first photo has no text field. The SDK runs the local callback because
the write requests `want=("ocr",)`. On a successful read, the example prints
the engine name, `ready $.ocr` and the text it actually recognized. If the
engine is missing, fails, or finds no text, the example shows a pending item
and checks that the original image is still readable. A misreading remains
visible for review.

The next day a second scan arrives with different pixels and a supplied
`data={"ocr": "CEDAR BOX 42"}`. The callback count stays unchanged. When
the first reading matches the label, `m.memories("cedar box")` links both
scans with a note about moving the box to the attic. No topic is supplied.
The example also calls `m.memories(as_of=day_one)` after the later writes
and verifies `m.content(segment.ref, as_of=day_one)` against the first image.

## Request only what is missing

```python
from timem import Memory, Recognizer

def first_line(words):
    return words.splitlines()[0]

model = Recognizer("first-line-1", first_line, requires=("transcript",))
with Memory(recognizers={"summary": model}) as m:
    ref = m.add(
        stream="video",
        uri="camera:trial",
        at="2025-04-01T10:00:00Z",
        end="2025-04-01T10:00:10Z",
        data={"subtitles": [{"start": 2, "end": 4, "text": "Open the valve."}]},
        want=("summary", "frames"),
    )
    data = m.get(ref).data
    assert data["summary"] == "Open the valve."
    assert data["pending"]["frames"] == "unavailable"
    assert m.search("valve")[0].status == "ready"
    pending, = m.search("frames")
    assert pending.ref == ref and pending.status == "pending"
```

Each key in `recognizers` names one output. Each function receives its declared
inputs in order and returns a JSON value. The default input is `content`,
the original bytes. For example, register a local speech model with
`Recognizer("speech-3", transcribe)` under `"transcript"`, where
`transcribe(raw_bytes)` returns a string. A custom recognizer can also
replace a built-in measurement.

- Explicit `want` selects only those outputs and their dependencies. Registering a
  speech model alone never requests transcription.
- Supplied values win. A complete list of `chunks`, `subtitles` or `segments`
  can satisfy a transcript dependency. Each row needs nonblank text as a
  string or in `text` or `content`. A list with a pending or uncertain row
  cannot substitute for a complete transcript. The original rows retain
  their roles and timecodes.
- Supply `caption`, `transcript`, `ocr`, `summary`, `labels`, `tags`, `subtitles`,
  `segments` or `annotations` for searchable results. For example,
  `{"annotations": [{"label": "valve", "seconds": 3}]}` produces a source
  locator. A timed row can use `start` and `end` in seconds. Add
  `"status": "uncertain"` to a tentative annotation. Other outputs
  remain in `m.get(ref).data` for [custom processors](processors.md).

### Check what remains unprocessed

A URI alone preserves a source reference. With no usable interpretation, the
built-in processor leaves a `pending` segment. When you explicitly request an
output, check `m.get(ref).data.get("pending", {})` for failures by output name.
A missing transcript can coexist with a ready measurement from the same clip.

| What happened | Result |
| --- | --- |
| Requested bytes were never supplied | `unavailable` |
| A recognizer raised `PermissionError` or `FileNotFoundError` | `denied` or `missing` |
| A recognizer returned `None` or blank text | A pending result with an empty-output reason |
| No recognizer or decoder could produce the result | A pending result with the reason |
| A dependency cycle or another callback error occurred | The write rolls back |

If the bytes are already stored, open the journal with the missing recognizer
and call `m.update(ref, want=("transcript",), observed_at=...)`. Otherwise,
include `content=raw_bytes` and any upstream data to keep. Empty recognition
results are cached too. Change the recognizer version when its behavior
changes. Reading the journal never starts recognition.

## Match independent tracks of one recording

Use the same stable `uri` for separate records extracted from one recording.
Give each its own stream and source identity. Here the camera still falls
inside the second spoken turn.

```python
from datetime import datetime, timedelta, timezone
from timem import Memory

start = datetime(2025, 4, 1, tzinfo=timezone.utc)
second = timedelta(seconds=1)
turns = [
    {"start": 0, "end": 10, "text": "Prepare the lamp."},
    {"start": 10, "end": 20, "text": "Open the shutter."},
]
with Memory() as m:
    clip = m.add(stream="audio", source="speech", uri="capture:7",
                 at=start, end=start + 20 * second, data={"chunks": turns})
    still = m.add("Violet stripe", stream="image", source="frame-12",
                  uri="capture:7", at=start + 12 * second)
    episode, = m.recall("violet", limit=2).episodes
    words, picture = episode.segments
    assert words.ref == clip and picture.ref == still
    assert words.text == "Open the shutter."
    assert words.interval == (start + 10 * second, start + 20 * second)
    assert words.at == start
```

`timeline()` and `recall()` can display a ready point alongside a covering
interval in a different audio, transcript, video or image stream. They must
share the user, recording URI and topic, including two absent topics. The
interval includes its start and excludes its end. If intervals overlap, the
earliest finish wins. A time match creates no citation or permanent merge.
See [evidence intervals](processors.md) for custom spans and
[architecture](architecture.md) for historical visibility.

## Local measurements

With no explicit request, audio, image and video bytes normally select
`acoustic`, `visual` and `frames` respectively. A registered captioner takes
precedence for images without a text description. Sensor samples select
`motion`. These measurements alone cannot identify speakers, objects or
activities.

| Output | Input | Measurement |
| --- | --- | --- |
| `acoustic` | 8, 16, 24 or 32-bit integer PCM WAV | Duration, normalized peak and RMS, level regions, quiet time, onsets and median onset spacing |
| `visual` | One image | Width, height, mean RGB, normalized brightness and an 8 × 8 RGB sample grid |
| `frames` | Video bytes | Up to 120 timestamped 32 × 32 frame measurements at one-second intervals |
| `changes` | Ordered `frames` | Mean absolute RGB difference divided by 255 for each adjacent pair, using the grid when available |
| `motion` | Scalar `samples` or three-axis `xyz` | Windowed mean, population standard deviation, RMS and optional threshold crossings |

WAV uses approximately 50 ms blocks and combines energy across channels.
RMS below 0.01 of full scale is quiet, at least 0.25 is strong and the rest
is active. An onset is a transition out of quiet or an active first block.
Brief changes near a threshold can create extra boundaries. The first 256
regions and first 256 onsets are retained. `omitted` counts additional regions.
Use `m.content(ref)` to retrieve the exact bytes for a revision.

Binary PPM with a simple `P6` header and maximum value 255 works with Python
alone. Install `python -m pip install 'timem-core[image]'` for JPEG, PNG,
WebP, GIF and BMP through Pillow. Images are limited to 25 megapixels. The
first frame is read as RGB. Alpha and EXIF orientation are ignored. Brightness
uses weighted RGB channel means, so it is a relative quantity.

For video, install the optional `ffmpeg` executable on your `PATH`. Bytes
are piped to the first video stream. The decoder has a 20-second timeout
and only accepts pipe input. Some containers need seekable input. A failed
decode leaves the request pending. Sampling can miss short events. Request
`want=("changes",)` to compute both frame measurements and differences,
or supply an ordered list of existing `visual` results as `data["frames"]`
to compare a photo sequence without decoding it again. For a supplied pair
of comparable frames, the processor can also index a difference without
saving a separate `changes` array. See [sequence evidence](sequences.md).

```python
from timem.media import motion

signal = motion({"xyz": [[0, 0, 1], [3, 4, 0], [0, 0, 1]],
                 "hz": 2, "window": 0.5, "threshold": 2})
assert signal["changes"] == [
    {"start": 0.5, "state": "high"},
    {"start": 1.0, "state": "low"},
]
```

Samples are uniformly spaced. Three-axis input becomes vector magnitude.
`hz` enables seconds and one-second windows by default. Without it the
axis is sample index, and the default is one whole batch or one sample
when a threshold is supplied. Windows include a partial final block.
The state is high when a window mean meets or exceeds the threshold.

## Cache and revisions

An SDK write stores original bytes, source inputs and derived JSON in the
user's SQLite scope. The cache key includes output name, algorithm version,
ordered dependency names and hashes of the actual inputs. A correction to a
caption need not rerun an acoustic measurement. Supply any language, calibration
or prompt setting that affects a result as an explicit dependency, or change
the version. Keep recognizers deterministic. External side effects from a
callback cannot be rolled back with SQLite.

Use `m.update(ref, data=..., observed_at=...)` for a corrected **complete**
upstream payload, or `m.update(ref, want=("summary",), observed_at=...)` to
request another analysis. Replacing the bytes clears old annotations unless
you explicitly supply them again. Existing observations keep their results.
Keep sensitive media in a protected database. Historical revisions, bytes
and cached outputs can outlive a logical deletion.
