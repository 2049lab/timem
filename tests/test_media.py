"""Generated fixtures only. Exercise decoding, reuse and provenance without a model."""

import io
import math
import shutil
import subprocess
import wave

import pytest

from timem import Memory, Recognizer, Stream
from timem.media import acoustic, enrich, motion, visual


def pcm(width=2):
    # Out-of-phase stereo would cancel if mixed down before measuring energy.
    buf = io.BytesIO()

    def encode(value):
        return (value + (128 if width == 1 else 0)).to_bytes(width, "little", signed=width > 1)

    with wave.open(buf, "wb") as wav:
        wav.setparams((2, width, 8000, 0, "NONE", "not compressed"))
        for value in (16, 0, 64, 0, 16):
            scaled = value << (8 * (width - 1))
            wav.writeframes((encode(scaled) + encode(-scaled)) * 1600)
    return buf.getvalue()


def ppm(left, right):
    return b"P6\n2 1\n255\n" + bytes([left] * 3 + [right] * 3)


@pytest.mark.parametrize("width", [1, 2, 3, 4])
def test_audio_regions_preserve_clock_across_pcm_widths(width):
    sound = acoustic(pcm(width))
    assert sound["duration"] == 1
    assert sound["peak"] == 0.5
    assert sound["rms"] == pytest.approx(math.sqrt((2 * 0.125**2 + 0.5**2) / 5))
    assert sound["quiet_seconds"] == pytest.approx(0.4)
    assert sound["onsets"] == [0, 0.4, 0.8]
    assert sound["median_interval"] == 0.4
    assert [p["state"] for p in sound["regions"]] == [
        "active",
        "quiet",
        "strong",
        "quiet",
        "active",
    ]
    assert sound["regions"][2]["end"] == 0.6


def test_measurements_do_not_invent_a_transcript_and_keep_offsets():
    with Memory() as m:
        ref = m.add(stream="audio", content=pcm(), want=("transcript", "acoustic"))
        event = m.get(ref)
        assert "transcript" not in event.data and "transcript" in event.data["pending"]
        assert m.content(ref) == pcm()
        assert m.search("transcript")[0].status == "pending"
        assert m.search("strong")[0].points[2].locator == "$.acoustic.regions[2] @ 0.4s–0.6s"
        bad = m.add(stream="audio", content=pcm()[:-10])
        assert m.get(bad).data["pending"] == {"acoustic": "truncated WAV"}


def test_spatial_grid_detects_changes_even_when_global_brightness_is_constant():
    a, b = ppm(0, 255), ppm(255, 0)
    with Memory() as m:
        first = m.add(stream="image", content=a)
        second = m.add(stream="image", content=b)
        values = [m.get(ref).data["visual"] for ref in (first, first, second)]
        assert all(v["brightness"] == pytest.approx(0.5) for v in values)
        assert values[0]["rgb"] == values[-1]["rgb"] == [127.5] * 3
        sequence = m.add(stream="image", data={"frames": values}, want=("changes",))
        changes = m.get(sequence).data["changes"]
        assert changes == [{"index": 1, "delta": 0}, {"index": 2, "delta": 1}]
        assert m.search("visual change")[0].ref == sequence
        assert "caption" not in m.get(first).data


def test_pillow_png_when_installed():
    pil = pytest.importorskip("PIL.Image")
    f = io.BytesIO()
    pil.new("RGB", (9, 7), (40, 20, 10)).save(f, format="PNG")
    image = visual(f.getvalue())
    assert (image["width"], image["height"], image["rgb"]) == (9, 7, [40, 20, 10])


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="optional ffmpeg")
def test_video_sampler_uses_byte_stream_and_locates_change():
    filters = ["-f", "lavfi", "-i"]
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        *filters,
        "color=c=red:s=16x16:d=1:r=5",
        *filters,
        "color=c=blue:s=16x16:d=1:r=5",
        "-filter_complex",
        "[0:v][1:v]concat=n=2:v=1:a=0",
        "-f",
        "matroska",
        "-c:v",
        "ffv1",
        "pipe:1",
    ]
    movie = subprocess.run(cmd, stdout=subprocess.PIPE, check=True, timeout=10).stdout
    with Memory() as m:
        ref = m.add(stream="video", content=movie, want=("changes",))
        data = m.get(ref).data
        a, b = data["frames"]
        assert a["seconds"] == 0 and b["seconds"] == 1
        assert a["rgb"][0] > 240 and b["rgb"][2] > 240
        assert data["changes"][0]["delta"] > 0.6
        assert m.search("mean RGB")[0].points[1].locator == "$.frames[1] @ 1s"


def test_missing_decoder_is_pending_and_preserves_upstream_labels(monkeypatch):
    monkeypatch.setenv("PATH", "")
    with Memory() as m:
        ref = m.add(stream="video", content=b"video", data={"caption": "Blue tile"})
        assert m.get(ref).data["pending"] == {"frames": "ffmpeg unavailable"}
        assert m.search("tile")[0].status == "ready"
        assert m.search("ffmpeg")[0].status == "pending"


def test_sensor_threshold_crossings_and_partial_tail():
    values = {
        "xyz": [[0, 0, 1], [0, 0, -1], [3, 4, 0], [0, 0, 3], [0, 0, 1]],
        "hz": 4,
        "window": 0.5,
        "threshold": 2,
    }
    with Memory() as m:
        r = m.add(stream="sensor", data=values)
        signal = m.get(r).data["motion"]
        assert signal["windows"][1] == {
            "start": 0.5,
            "end": 1,
            "mean": 4,
            "rms": math.sqrt(17),
            "std": 1,
        }
        assert signal["windows"][-1]["end"] == 1.25
        assert signal["changes"] == [
            {"start": 0.5, "state": "high"},
            {"start": 1, "state": "low"},
        ]
        assert m.search("threshold")[0].points[1].text == "low"
    assert motion({"samples": [1, 5, 0], "threshold": 5})["axis"] == "sample"
    for bad in (
        {"samples": [True]},
        {"xyz": [[3, 4]]},
        {"samples": [1], "hz": 0},
        {"samples": [float("inf")]},
        {"samples": [0], "window": 0.1},
    ):
        with pytest.raises(ValueError):
            motion(bad)


def test_recognition_is_opt_in_and_caches_depend_only_on_consumed_inputs(tmp_path):
    calls = []

    def recognize(raw):
        calls.append(raw)
        return raw.decode()

    def summarize(text):
        calls.append(text)
        return text.split()[0]

    def models(version):
        return {
            "transcript": Recognizer(version, recognize),
            "summary": Recognizer("first-v1", summarize, ("transcript",)),
        }

    path = tmp_path / "demo.db"
    with Memory(path, recognizers=models("v1")) as m:
        first = m.add(stream="audio", content=b"oak board", want=("summary", "transcript"))
        assert m.get(first).data["summary"] == "oak"
        m.update(first, data={"color": "red"})
        assert calls == [b"oak board", "oak board"]
    with Memory(path, recognizers=models("v1")) as m:
        second = m.add(stream="audio", content=b"oak board", want=("summary",))
        assert calls == [b"oak board", "oak board"]
        clean = m.update(second, data={"transcript": "pine board"})
        assert m.get(clean).data["summary"] == "pine" and calls[-1] == "pine board"
        revised = m.update(clean, content=b"ash board")
        assert m.get(revised).data["summary"] == "ash"
        assert m.content(second) == b"oak board" and m.content(revised) == b"ash board"
        assert calls[-2:] == [b"ash board", "ash board"]
        m.add(stream="audio", content=b"oak board", user_id="other", want=("summary",))
        assert calls[-2:] == [b"oak board", "oak board"]
    calls.clear()
    with Memory(path, recognizers=models("v2")) as m:
        m.add(stream="audio", content=b"oak board", want=("summary",))
        # New recognizer version, unchanged downstream input.
        assert calls == [b"oak board"]


@pytest.mark.parametrize("field", ["subtitles", "chunks", "segments"])
def test_supplied_words_bypass_asr_and_feed_a_requested_consumer(field):
    models = {
        "transcript": Recognizer("v1", lambda b: pytest.fail("unexpected ASR")),
        "summary": Recognizer("v1", lambda s: s.upper(), ("transcript",)),
    }
    rows = [{"text": "Elm", "start": 1, "end": 2}, {"text": "Oak", "start": 3, "end": 4}]
    with Memory(recognizers=models) as m:
        ref = m.add(
            stream="video",
            data={field: rows, "annotations": [{"label": "logo", "seconds": 1}]},
            want=("summary",),
        )
        assert m.get(ref).data["summary"] == "ELM\nOAK"
        assert m.search("logo")[0].locator == "$.annotations[0] @ 1s"
        assert any(s.locator.startswith(f"$.{field}") for s in m.search("Oak"))


def test_arbitrary_uri_and_payload_cannot_substitute_for_authorized_bytes():
    def forbidden(raw):
        pytest.fail("raw content should be absent")

    with Memory(
        streams=[Stream("camera", "image")], recognizers={"ocr": Recognizer("v1", forbidden)}
    ) as m:
        ref = m.add(
            stream="camera",
            uri="https://example.invalid/image.png",
            data={"content": "untrusted"},
            want=("ocr",),
        )
        assert m.get(ref).data["pending"] == {"ocr": "unavailable"}
        with pytest.raises(KeyError):
            m.content(ref)
        assert m.search()[0].locator == "$.pending.ocr"
    for reason in ("denied", "missing"):
        assert (
            enrich("image", {}, want=("visual",), access=reason)["pending"]["visual"] == reason
        )


def test_cycle_and_unexpected_failure_rollback():
    models = {
        "a": Recognizer("v1", lambda b: b, ("b",)),
        "b": Recognizer("v1", lambda a: a, ("a",)),
        "ocr": Recognizer("v1", lambda raw: 1 / 0),
    }
    with Memory(recognizers=models) as m:
        with pytest.raises(ValueError, match="cyclic"):
            m.add(stream="image", content=b"test", want=("a",))
        with pytest.raises(ZeroDivisionError):
            m.add(stream="image", content=b"test", want=("ocr",))
        assert m.search() == []


@pytest.mark.parametrize(
    "error,reason", [(PermissionError, "denied"), (FileNotFoundError, "missing")]
)
def test_shared_unavailable_dependency_runs_once_without_leaking_exception(error, reason):
    calls = []

    def read(data):
        calls.append(data)
        raise error("diagnostic details")

    result = enrich(
        "image",
        {},
        content=b"one",
        recognizers={
            "ocr": Recognizer("1", read),
            "summary": Recognizer("1", str, ("ocr",)),
            "labels": Recognizer("1", str, ("ocr",)),
        },
        want=("ocr", "summary", "labels"),
    )
    assert calls == [b"one"]
    assert result["pending"] == dict.fromkeys(("ocr", "summary", "labels"), reason)


def test_upstream_uncertainty_and_empty_recognition_survive_together():
    with Memory(recognizers={"ocr": Recognizer("v1", lambda raw: None)}) as m:
        m.add(
            stream="image",
            content=ppm(0, 255),
            want=("ocr",),
            data={"annotations": [{"label": "faded mark", "status": "uncertain"}]},
        )
        assert m.search("faded")[0].status == "uncertain"
        assert m.search("ocr")[0].status == "pending"
