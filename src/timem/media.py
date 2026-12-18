"""Content-only measurements and demand-driven recognition. No URI resolution."""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import struct
import subprocess
import wave
from bisect import bisect_left
from copy import deepcopy
from dataclasses import dataclass
from heapq import nlargest
from importlib import import_module
from pathlib import Path
from statistics import fmean, median, pstdev
from typing import Any, Callable, Iterable, Mapping

from .model import Finding, Point, label

Data = dict[str, Any]
Cache = Callable[[str, Callable[[], Any]], Any]


@dataclass(frozen=True)
class Recognizer:
    """A versioned function of its declared inputs, in positional order."""

    version: str
    run: Callable[..., Any]
    requires: tuple[str, ...] = ("content",)

    def __post_init__(self) -> None:
        label(self.version)
        if not callable(self.run) or isinstance(self.requires, str):
            raise TypeError("expected a callable and a sequence of input names")
        object.__setattr__(self, "requires", tuple(label(k) for k in self.requires))

    @classmethod
    def whisper(
        cls, path: str | Path, *, language: str | None = None, version: str | None = None
    ) -> Recognizer:
        """Transcribe local audio on CPU, keeping segment times when used as transcript."""
        folder = Path(path).resolve(strict=True)
        if not folder.is_dir():
            raise ValueError("expected a local faster-whisper model directory")
        # A missing tokenizer would trigger a separate download even in local-only mode.
        for name in ("model.bin", "config.json", "tokenizer.json"):
            if not (folder / name).is_file():
                raise FileNotFoundError(folder / name)
        if language is not None:
            label(language)
        if version is not None:
            label(version)
        engine = import_module("faster_whisper")
        settings = dict(device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)
        decoding = dict(
            language=language,
            temperature=0.0,
            beam_size=5,
            condition_on_previous_text=False,
            vad_filter=False,
        )
        if version is None:
            params = [getattr(engine, "__version__", None), settings, decoding]
            digest = hashlib.sha256(json.dumps(params, sort_keys=True).encode())
            for file in sorted(folder.iterdir()):
                if file.suffix in {".bin", ".json", ".txt"} and file.is_file():
                    digest.update(file.name.encode())
                    digest.update(file.stat().st_size.to_bytes(8, "big"))
                    with file.open("rb") as source:
                        for block in iter(lambda: source.read(1024 * 1024), b""):
                            digest.update(block)
            version = "whisper/" + digest.hexdigest()
        model = engine.WhisperModel(str(folder), **settings)

        def transcribe(raw: bytes) -> Data | None:
            parts, _ = model.transcribe(io.BytesIO(raw), **decoding)
            chunks = []
            for part in parts:
                text = part.text.strip()
                if not text:
                    continue
                chunk: Data = {"text": text}
                times = _span(
                    {"start": getattr(part, "start", None), "end": getattr(part, "end", None)}
                )
                if times and times[0] < times[1]:
                    chunk.update(start=times[0], end=times[1])
                chunks.append(chunk)
            if not chunks:
                return None
            return {"text": " ".join(c["text"] for c in chunks), "chunks": chunks}

        return cls(version, _Whisper(transcribe))


@dataclass(frozen=True)
class _Whisper:
    """Keep direct calls text-only while the resolver caches the full decode."""

    decode: Callable[[bytes], Data | None]

    def __call__(self, raw: bytes) -> str | None:
        result = self.decode(raw)
        return result["text"] if result else None


class _Unavailable(Exception):
    """A missing input or decoder leaves a locatable pending result."""


def _number(value: Any) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("samples and parameters must be finite numbers")
    return float(value)


def motion(data: Data) -> Data:
    """Window scalar samples or Euclidean magnitudes without inferring activities."""
    if "xyz" in data:
        values = []
        for row in data["xyz"]:
            if not isinstance(row, (list, tuple)) or len(row) != 3:
                raise ValueError("xyz needs three finite numbers per sample")
            values.append(math.hypot(*(_number(v) for v in row)))
    else:
        values = [_number(v) for v in data["samples"]]
    if not values:
        raise ValueError("expected nonempty sensor samples")
    rate = _number(data.get("hz", 1))
    default = 1 if "hz" in data or "threshold" in data else len(values)
    width = _number(data.get("window", default))
    if rate <= 0 or not 1 <= rate * width < math.inf:
        raise ValueError("hz and window must describe at least one sample")
    threshold = _number(data["threshold"]) if "threshold" in data else None
    windows: list[Data] = []
    changes: list[Data] = []
    i = 0
    while i < len(values):
        j = min(len(values), round((len(windows) + 1) * rate * width))
        block = values[i:j]
        stats = {
            "start": i / rate,
            "end": j / rate,
            "mean": fmean(block),
            "std": pstdev(block),
            "rms": math.sqrt(fmean(x * x for x in block)),
        }
        if threshold is not None:
            high = stats["mean"] >= threshold
            if windows and (windows[-1]["mean"] >= threshold) != high:
                changes.append({"start": i / rate, "state": "high" if high else "low"})
        windows.append(stats)
        i = j
    return {
        "windows": windows,
        "changes": changes,
        "axis": "seconds" if "hz" in data else "sample",
    }


def enrich(
    kind: str,
    data: Data,
    *,
    content: bytes | None = None,
    access: str = "unavailable",
    recognizers: Mapping[str, Recognizer] | None = None,
    want: Iterable[str] = (),
    cache: Cache | None = None,
) -> Data:
    """Return a JSON projection. Existing nonempty results take precedence."""
    if isinstance(want, str):
        raise TypeError("want must be a sequence of names")
    requested = tuple(label(k) for k in want)
    if not requested:
        if kind == "sensor" and (data.get("samples") or data.get("xyz")):
            requested = ("motion",)
        elif content is not None:
            requested = {
                "audio": ("acoustic",),
                "image": ("visual",),
                "video": ("frames",),
            }.get(kind, ())
    if not requested:
        return data.copy()
    return _resolve(data, content, access, recognizers or {}, requested, cache)


def _seconds(value: Any) -> bool:
    return type(value) in (int, float) and value >= 0 and math.isfinite(value)


def _span(row: Data) -> tuple[float, float] | None:
    start: Any = row.get("start", row.get("seconds"))
    end: Any = row.get("end", start)
    if _seconds(start) and _seconds(end) and start <= end:
        return start, end
    return None


def _timecode(row: Data) -> str:
    start, end = row.get("start", row.get("seconds")), row.get("end")
    if not _seconds(start):
        return ""
    return f" @ {start}s" + (f"–{end}s" if _seconds(end) else "")


class _Timeline:
    """Evidence indexed by onset within one event. Never guess an interval."""

    def __init__(self) -> None:
        self._marks: list[tuple[float, Point]] = []
        self._times: list[float] = []

    def mark(self, at: Any, point: Point) -> Point:
        if _seconds(at):
            # A long OCR result should not be copied in full into every overlapping turn.
            cue = (
                Point(point.stage, point.text[:159] + "…", point.locator)
                if len(point.text) > 160
                else point
            )
            self._marks.append((at, cue))
            self._times.clear()
        return point

    def during(self, row: Data) -> tuple[Point, ...]:
        start: Any = row.get("start", row.get("seconds"))
        end = row.get("end")
        if not self._marks or not _seconds(start):
            return ()
        if end is not None and (not _seconds(end) or end <= start):
            return ()
        if not self._times:
            self._marks.sort(key=lambda pair: pair[0])
            self._times = [t for t, _ in self._marks]
        i = bisect_left(self._times, start)
        return tuple(
            p for t, p in self._marks[i : i + 8] if (t == start if end is None else t < end)
        )


def findings(kind: str, data: Data, timeline: _Timeline | None = None) -> list[Finding]:
    """Project measurements, annotations and unmet requests for the built-in adapters."""
    return list(_findings(kind, data, timeline or _Timeline()))


def _transcript(data: Data) -> str | None:
    for field in ("chunks", "subtitles", "segments"):
        rows = data.get(field)
        if isinstance(rows, str) and rows.strip():
            return rows
        if not isinstance(rows, list) or not rows:
            continue
        parts = []
        for row in rows:
            if isinstance(row, dict) and row.get("status") in ("pending", "uncertain"):
                break
            text = row.get("text", row.get("content")) if isinstance(row, dict) else row
            if not isinstance(text, str) or not text.strip():
                break
            parts.append(text)
        else:
            return "\n".join(parts)
    return None


def _resolve(
    data: Data,
    content: bytes | None,
    access: str,
    recognizers: Mapping[str, Recognizer],
    requested: tuple[str, ...],
    cache: Cache | None,
) -> Data:
    result = data.copy()
    pending: dict[str, str] = {}
    active: set[str] = set()
    inputs = {k: data[k] for k in ("samples", "xyz", "hz", "window", "threshold") if k in data}
    failed: dict[str, str] = {}

    def resolve(name: str) -> Any:
        if name in failed:
            raise _Unavailable(failed[name])
        try:
            return read(name)
        except _Unavailable as exc:
            failed[name] = str(exc)
            raise

    def read(name: str) -> Any:
        if name == "content":
            if content is None:
                raise _Unavailable(access)
            return content
        if name == "_sensor":
            if not ("xyz" in inputs or "samples" in inputs):
                raise _Unavailable("missing samples")
            return inputs
        if name in result and result[name] not in (None, ""):
            return result[name]
        if name == "transcript":
            text = _transcript(result)
            if text:
                return text
        if name in active:
            raise ValueError(f"cyclic recognizer dependency on {name}")
        op = recognizers.get(name, _BUILTINS.get(name))
        if op is None:
            raise _Unavailable(f"no recognizer for {name}")
        active.add(name)
        try:
            args = [resolve(key) for key in op.requires]
        finally:
            active.remove(name)

        speech = op.run if name == "transcript" and isinstance(op.run, _Whisper) else None

        def compute() -> Any:
            # A caller's recognizer cannot rewrite previously supplied observations.
            try:
                run = speech.decode if speech else op.run
                value = run(*deepcopy(args))
                return None if isinstance(value, str) and not value.strip() else value
            except PermissionError as exc:
                raise _Unavailable("denied") from exc
            except FileNotFoundError as exc:
                raise _Unavailable("missing") from exc

        if cache is None:
            value = compute()
        else:
            digests = []
            for arg in args:
                raw = (
                    arg
                    if isinstance(arg, bytes)
                    else json.dumps(
                        arg, sort_keys=True, allow_nan=False, separators=(",", ":")
                    ).encode()
                )
                digests.append(hashlib.sha256(raw).hexdigest())
            spec = [name, name in recognizers, op.version, op.requires, digests]
            if speech:
                spec.append("timed-transcript-v1")
            key = hashlib.sha256(json.dumps(spec).encode()).hexdigest()
            value = cache(key, compute)
        if value is None:
            raise _Unavailable(f"empty {name}")
        if speech:
            chunks = value["chunks"]
            if not result.get("chunks") and any("start" in c for c in chunks):
                result["chunks"] = chunks
            value = value["text"]
        result[name] = value
        return value

    for goal in requested:
        try:
            resolve(goal)
        except _Unavailable as exc:
            pending[goal] = str(exc)
    if pending:
        result["pending"] = pending
    return result


def _findings(kind: str, data: Data, timeline: _Timeline) -> Iterable[Finding]:
    pending = data.get("pending")
    if isinstance(pending, dict):
        for name, reason in pending.items():
            yield Finding(
                f"{name} pending ({reason})", locator=f"$.pending.{name}", status="pending"
            )
    # Collect measurements and annotations before looking up speech intervals.
    measurements = list(_measurements(data, timeline))
    annotations = []
    fields = ["ocr", "summary", "annotations", "labels", "tags", "subtitles", "segments"]
    if kind in ("video", "transcript") and not data.get("chunks"):
        fields.append("transcript")
    for field in fields:
        entries = data.get(field)
        if not entries:
            continue
        rows = entries if isinstance(entries, list) else [entries]
        for i, item in enumerate(rows):
            path = f"$.{field}" + (f"[{i}]" if isinstance(entries, list) else "")
            row = item if isinstance(item, dict) else {}
            text = item
            if isinstance(item, dict):
                text = (
                    item.get("text")
                    or item.get("content")
                    or item.get("label")
                    or item.get("caption")
                )
            if not isinstance(text, str) or not text.strip():
                continue
            where = path + _timecode(row)
            status = row.get("status")
            status = status if status in ("uncertain", "pending") else "ready"
            who = row.get("speaker") or row.get("role")
            line = f"{who}: {text.strip()}" if who else text.strip()
            topic = row.get("topic") or None
            if field in ("subtitles", "segments", "transcript"):
                points: tuple[Point, ...] = ()
                if row:
                    spoken = Point(row.get("stage") or "unknown", line, where)
                    points = (spoken, *timeline.during(row))
                yield Finding(line, topic, where, points, status, span=_span(row))
            else:
                if status == "ready" and field != "summary" and not topic:
                    timeline.mark(
                        row.get("start", row.get("seconds")), Point(field, line, where)
                    )
                annotations.append(Finding(line, topic, where, status=status, span=_span(row)))
    yield from annotations
    yield from measurements


def _measurements(data: Data, timeline: _Timeline) -> Iterable[Finding]:
    sound = data.get("acoustic")
    if isinstance(sound, dict) and {"regions", "duration", "rms", "peak"} <= sound.keys():
        levels = []
        previous = None
        for i, p in enumerate(sound["regions"]):
            text = f"{p['state']} RMS {p['rms']:.4f}"
            if previous and previous["end"] == p["start"] and previous["state"] != p["state"]:
                text = f"{previous['state']} → {text}"
            where = f"$.acoustic.regions[{i}] @ {p['start']:g}s–{p['end']:g}s"
            levels.append(timeline.mark(p["start"], Point("level", text, where)))
            previous = p
        yield Finding(
            f"WAV {sound['duration']:g}s, RMS {sound['rms']:.4f}, peak {sound['peak']:.4f}",
            locator="$.acoustic",
            points=tuple(levels),
        )
    image = data.get("visual")
    if isinstance(image, dict) and {"rgb", "width", "height", "brightness"} <= image.keys():
        yield Finding(
            f"Image {image['width']}×{image['height']}, mean RGB {image['rgb']}, brightness {image['brightness']:.2f}",
            locator="$.visual",
        )
    frames = data.get("frames")
    if isinstance(frames, list) and frames:
        yield from _frame_evidence(data, frames, timeline)
    signal = data.get("motion")
    if isinstance(signal, dict) and isinstance(signal.get("windows"), list):
        windows = signal["windows"]
        axis = signal.get("axis") or "sample"
        crossings = signal.get("changes") or []
        if not windows and not crossings:
            return
        if (
            len(windows) <= 1
            and "samples" in data
            and not crossings
            and not {"hz", "threshold"} & data.keys()
        ):
            return
        points = []
        for i, entry in enumerate(crossings[:256]):
            offset = (
                f"{entry['start']:g}s" if axis == "seconds" else f"sample {entry['start']:g}"
            )
            where = f"$.motion.changes[{i}] @ {offset}"
            at = entry["start"] if axis == "seconds" else None
            points.append(timeline.mark(at, Point("transition", entry["state"], where)))
        points.extend(_steps(windows, timeline, axis, data.get("unit", "")))
        yield Finding(
            f"Signal, {len(windows)} windows"
            + (
                f", {len(crossings)} threshold crossings"
                if crossings or "threshold" in data
                else ""
            ),
            locator="$.motion",
            points=tuple(points),
        )


def _frame_evidence(data: Data, frames: list, timeline: _Timeline) -> Iterable[Finding]:
    points = []
    captions = []
    for i, frame in enumerate(frames):
        if not isinstance(frame, dict):
            continue
        where = f"$.frames[{i}]" + _timecode(frame)
        if frame.get("rgb"):
            points.append(Point("frame", f"mean RGB {frame['rgb']}", where))
        if frame.get("caption"):
            caption = Point("caption", frame["caption"], where)
            status = frame.get("status")
            if status not in ("pending", "uncertain"):
                status = "ready"
                if not frame.get("topic"):
                    timeline.mark(frame.get("start", frame.get("seconds")), caption)
            captions.append((i, caption, status, frame.get("topic") or None))
    supplied = data.get("changes")
    if supplied is None and "changes" not in (data.get("pending") or {}):
        supplied = []
        for index in range(1, len(frames)):
            try:
                delta = _delta(frames[index - 1], frames[index])
            except (_Unavailable, ValueError):
                continue
            supplied.append({"index": index, "delta": delta})
    by_frame = {}
    for i, step in enumerate(supplied or []):
        if not isinstance(step, dict) or type(step.get("delta")) not in (int, float):
            continue
        j = step.get("index", 0)
        if type(j) is not int or not 0 < j < len(frames):
            continue
        right = frames[j]
        at = step.get("seconds")
        if isinstance(right, dict):
            at = right.get("start", right.get("seconds", at))
        path = (
            f"$.changes[{i}]"
            if data.get("changes") is not None
            else f"$.frames[{j - 1}:{j + 1}]"
        )
        where = path + _timecode({"seconds": at})
        if step["delta"] == 0:
            points.append(Point("frame", f"Frames {j - 1} → {j}, RGB delta 0", where))
            continue
        delta = step["delta"]
        value = f"{delta:.3f}" if abs(delta) >= 0.001 else f"{delta:.3g}"
        text = f"Frames {j - 1} → {j}, visual change {value}"
        change = Point("change", text, where)
        points.append(change)
        left = frames[j - 1]
        before: Any = left.get("start", left.get("seconds")) if isinstance(left, dict) else None
        if _seconds(at) and _seconds(before) and before > at:
            continue
        by_frame[j] = timeline.mark(at, change)
    for i, caption, status, topic in captions:
        evidence = (caption, by_frame[i]) if i in by_frame else (caption,)
        yield Finding(
            caption.text, topic, caption.locator, evidence, status, span=_span(frames[i])
        )
    yield Finding(f"{len(frames)} frames", locator="$.frames", points=tuple(points))


def _steps(
    rows: list, timeline: _Timeline, axis: str | None = None, unit: str = ""
) -> Iterable[Point]:
    """Compare adjacent samples, or contiguous window statistics when an axis is supplied."""

    def pairs() -> Iterable[tuple[float, int, float, str, float, float]]:
        for i in range(1, len(rows)):
            a, b = rows[i - 1], rows[i]
            if axis is None:
                if a != b:
                    yield abs(b - a), i, i, "", a, b
                continue
            if not isinstance(a, dict) or not isinstance(b, dict):
                continue
            at: Any = b.get("start")
            if not _seconds(at) or a.get("end") != at:
                continue
            for field in ("mean", "std", "rms"):
                if field not in a or field not in b:
                    continue
                left, right = a[field], b[field]
                if type(left) in (int, float) and type(right) in (int, float) and left != right:
                    yield abs(right - left), i, at, field + " ", left, right
                    break

    top = nlargest(256, pairs(), key=lambda pair: pair[0])
    path = "motion.windows" if axis is not None else "samples"
    for _, i, at, measure, a, b in sorted(top, key=lambda pair: pair[1]):
        direction = "rise" if b > a else "fall"
        values = f"{a:g} → {b:g}" if f"{a:g}" != f"{b:g}" else f"{a} → {b}"
        text = f"Signal {measure}{direction} {values} {unit}".rstrip()
        offset = f"{at:g}s" if axis == "seconds" else f"sample {at:g}"
        where = f"$.{path}[{i - 1}:{i + 1}] @ {offset}"
        point = Point("change", text, where)
        yield timeline.mark(at, point) if axis == "seconds" else point


def _level(block: bytes, width: int) -> tuple[int, int]:
    """Integer sum of squares and unsigned peak across all channels."""
    samples: Iterable[int]
    if width == 1:
        samples = (v - 128 for v in block)
    elif width == 3:
        samples = (
            int.from_bytes(block[i : i + 3], "little", signed=True)
            for i in range(0, len(block), 3)
        )
    else:
        fmt = "<h" if width == 2 else "<i"
        samples = (value for (value,) in struct.iter_unpack(fmt, block))
    power = peak = 0
    for v in samples:
        power += v * v
        if abs(v) > peak:
            peak = abs(v)
    return power, peak


def acoustic(content: bytes) -> Data:
    """Measure integer PCM directly. Opposing stereo channels cannot cancel."""
    regions: list[Data] = []
    total = peak = offset = count = 0
    quiet = 0.0
    onsets: list[float] = []
    previous = ""
    try:
        with wave.open(io.BytesIO(content), "rb") as wav:
            rate, channels, width = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
            frames_left = wav.getnframes()
            if not frames_left or not 1 <= rate <= 384000 or channels > 32:
                raise _Unavailable("unsupported WAV format")
            scale = 1 << (width * 8 - 1)
            while frames_left:
                n = min(frames_left, max(1, rate // 20))
                block = wav.readframes(n)
                if len(block) != width * channels * n:
                    raise _Unavailable("truncated WAV")
                power, top = _level(block, width)
                total += power
                peak = max(peak, top)
                rms = math.sqrt(power / (n * channels)) / scale
                state = "quiet" if rms < 0.01 else "strong" if rms >= 0.25 else "active"
                if state == "quiet":
                    quiet += n / rate
                elif previous in ("quiet", "") and len(onsets) < 256:
                    onsets.append(offset / rate)
                if state != previous:
                    previous = state
                    count += 1
                    if count <= 256:
                        regions.append(
                            {"state": state, "start": offset / rate, "power": 0, "frames": 0}
                        )
                frames_left -= n
                offset += n
                if count <= 256:
                    region = regions[-1]
                    region["power"] += power
                    region["frames"] += n
                    region["end"] = offset / rate
    except (EOFError, wave.Error, struct.error, RuntimeError, ZeroDivisionError) as exc:
        raise _Unavailable("unsupported or invalid PCM WAV") from exc
    for region in regions:
        region["rms"] = (
            math.sqrt(region.pop("power") / (region.pop("frames") * channels)) / scale
        )
    return {
        "duration": offset / rate,
        "sample_rate": rate,
        "channels": channels,
        "rms": math.sqrt(total / (offset * channels)) / scale,
        "peak": peak / scale,
        "quiet_seconds": quiet,
        "regions": regions,
        "omitted": max(0, count - len(regions)),
        "onsets": onsets,
        "median_interval": median([b - a for a, b in zip(onsets, onsets[1:])])
        if len(onsets) > 1
        else None,
    }


def _rgb(raw: bytes, w: int, h: int) -> Data:
    if min(w, h) < 1 or len(raw) != w * h * 3:
        raise _Unavailable("invalid RGB image")
    mean = [round(sum(raw[i::3]) / (w * h), 3) for i in range(3)]
    grid: list[int] = []
    for y in range(8):
        for x in range(8):
            start = 3 * (((2 * y + 1) * h // 16) * w + (2 * x + 1) * w // 16)
            grid.extend(raw[start : start + 3])
    return {
        "width": w,
        "height": h,
        "rgb": mean,
        "grid": grid,
        "brightness": sum(a * b for a, b in zip(mean, (0.2126, 0.7152, 0.0722))) / 255,
    }


def visual(content: bytes) -> Data:
    """Decode binary PPM directly, or use Pillow for other image formats."""
    header = re.match(rb"P6\s+(\d{1,8})\s+(\d{1,8})\s+255\s", content)
    if header:
        width, height = int(header[1]), int(header[2])
        if width * height > 25_000_000:
            raise _Unavailable("image exceeds 25 megapixels")
        return _rgb(content[header.end() :], width, height)
    try:
        image = import_module("PIL.Image")
    except ImportError as exc:
        raise _Unavailable("Pillow required for this image format") from exc
    try:
        with image.open(
            io.BytesIO(content), formats=["JPEG", "PNG", "WEBP", "GIF", "BMP"]
        ) as img:
            if img.width * img.height > 25000000:
                raise _Unavailable("image exceeds 25 megapixels")
            return _rgb(img.convert("RGB").tobytes(), img.width, img.height)
    except (OSError, ValueError, KeyError, image.DecompressionBombError) as exc:
        raise _Unavailable("unsupported or invalid image") from exc


def frames(content: bytes) -> list[Data]:
    """Sample the first 120 seconds into one 32×32 RGB thumbnail per second."""
    command = (
        "ffmpeg -v error -nostdin -threads 1 -filter_threads 1 -protocol_whitelist pipe "
        "-format_whitelist mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts,mpeg,gif "
        "-i pipe:0 -map 0:v:0 -vf setpts=PTS-STARTPTS,fps=1:round=up,scale=32:32:flags=area "
        "-frames:v 120 -pix_fmt rgb24 -f rawvideo pipe:1"
    ).split()
    try:
        raw = subprocess.run(
            command,
            input=content,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
            check=True,
        ).stdout
    except FileNotFoundError as exc:
        raise _Unavailable("ffmpeg unavailable") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise _Unavailable("video decode failed") from exc
    size = 32 * 32 * 3
    if not raw or len(raw) % size:
        raise _Unavailable("no video frames")
    return [
        dict(_rgb(raw[i : i + size], 32, 32), seconds=i // size)
        for i in range(0, len(raw), size)
    ]


def _delta(left: Data, right: Data) -> float:
    if not isinstance(left, dict) or not isinstance(right, dict):
        raise _Unavailable("frames need comparable grid or rgb samples")
    key = "grid" if "grid" in left and "grid" in right else "rgb"
    a, b = left.get(key), right.get(key)
    if not isinstance(a, list) or not isinstance(b, list) or not a or len(a) != len(b):
        raise _Unavailable("frames need comparable grid or rgb samples")
    return fmean(abs(_number(x) - _number(y)) for x, y in zip(a, b)) / 255


def changes(frames: list[Data]) -> list[Data]:
    """Compare adjacent RGB samples in caller order. No scene semantics."""
    result = []
    for index, (left, right) in enumerate(zip(frames, frames[1:]), 1):
        delta = _delta(left, right)
        entry: Data = {"index": index, "delta": delta}
        if "seconds" in right:
            entry["seconds"] = right["seconds"]
        result.append(entry)
    return result


_BUILTINS = {
    "acoustic": Recognizer("pcm-1", acoustic),
    "visual": Recognizer("rgb-1", visual),
    "frames": Recognizer("fps-1", frames),
    "changes": Recognizer("rgb-delta-1", changes, ("frames",)),
    "motion": Recognizer("rms-1", motion, ("_sensor",)),
}
