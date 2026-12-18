"""Build and replay memories from first-person recordings. See docs/realworld.md."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import shutil
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

from timem import Change, Memory, Model

REVISION = "aa83686ce5ed67808dc1dd2bafb78c581cd4e036"
URL = f"https://huggingface.co/datasets/humyn-labs/APAC-Egocentric-Residential-Voiceover/resolve/{REVISION}"
FILES = {
    "01_cooking": (
        "6071e2e43cae258287f3d238fb7da8666aba222218713896c5abf7bd1e7506bf",
        "1105eafed18b55b2a84ae3e53310619157e2fa0059bd90e39199413fdbaa0d80",
    ),
    "02_washing_dishes": (
        "a46ac8357971f168b9d6a74001a445c52232ab28f2b13d292956169c54685d60",
        "00f32093e93a7d38da0365b3e9cd414f9f3f7cf9d340446163d929224c326e18",
    ),
    "03_folding_clothes": (
        "8fa5d0c42bae253d48d772a66558f3c56f09953984780a477dc48e4ff8cde4f2",
        "7d2dd8ccd7b20880cfca80442588f5643ba34c2139c085860b7e773bc3e53254",
    ),
}


class Span(NamedTuple):
    kind: str
    start: int  # Milliseconds on the recording clock
    end: int
    text: str


def checked(path, digest):
    state = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            state.update(block)
    if state.hexdigest() != digest:
        raise ValueError(f"wrong SHA-256 for {path.name}")


def download(root):
    root.mkdir(exist_ok=True, parents=True)
    for name, (movie, labels) in FILES.items():
        for remote, digest in (
            (f"preview/{name}_720p.mp4", movie),
            (f"captions/{name}.vtt", labels),
        ):
            path = root / Path(remote).name
            if not path.exists():
                temp = path.with_suffix(".part")
                with (
                    urllib.request.urlopen(f"{URL}/{remote}", timeout=90) as src,
                    temp.open("wb") as out,
                ):
                    shutil.copyfileobj(src, out)
                checked(temp, digest)
                temp.replace(path)
            checked(path, digest)


def frames(path, describe):
    import av

    next_ms = 1000
    with av.open(str(path)) as video:
        for frame in video.decode(video=0):
            ms = round(frame.time * 1000)
            if ms < next_ms:
                continue
            next_ms += 2000
            img = frame.to_image()
            img.thumbnail((448, 448))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=90)
            yield Span("image", ms, ms, describe(buf.getvalue()) or "")


def speech(path, engine):
    parts, _ = engine.transcribe(
        str(path),
        language="en",
        beam_size=5,
        temperature=0.0,
        condition_on_previous_text=False,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
    )
    for part in parts:
        if part.text.strip():
            yield Span(
                "audio", round(1000 * part.start), round(1000 * part.end), part.text.strip()
            )


def prepare(root, vision, whisper):
    """Recognize only the uncaptioned videos. No access to reference cue tracks."""
    from faster_whisper import WhisperModel

    describe = Model.mlx(vision).caption.run
    asr = WhisperModel(
        str(whisper.resolve(strict=True)),
        device="cpu",
        compute_type="int8",
        cpu_threads=4,
        local_files_only=True,
    )
    for name, (digest, _) in FILES.items():
        path = root / (name + "_720p.mp4")
        checked(path, digest)
        observations = [*speech(path, asr), *frames(path, describe)]
        (root / (name + ".json")).write_text(
            json.dumps({"video": digest, "observations": observations}), encoding="utf-8"
        )


EPOCH = datetime(2000, 1, 1, tzinfo=timezone.utc)
EARLY = EPOCH + timedelta(days=1)
LATE = EARLY + timedelta(days=1)
GAP = timedelta(seconds=2)
METHODS = ("clock", "stories", "episodes", "jitter")


def milliseconds(value):
    h, m, s, ms = map(int, re.split(r"[:.]", value))
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def cues(vtt):
    """The publisher marks non-speech events with brackets and optional italics."""
    header, *blocks = re.split(r"\n\s*\n", vtt.strip())
    if header.strip() != "WEBVTT":
        raise ValueError("missing WebVTT header")
    for block in blocks:
        times, body = block.split("\n", 1)
        start, end = times.split(" --> ")
        lo, hi = milliseconds(start), milliseconds(end.split()[0])
        text = " ".join(re.sub(r"</?i>", "", body).split())
        sound = text.startswith("[") and text.endswith("]")
        if not text or hi <= lo:
            raise ValueError("invalid WebVTT cue")
        yield Span("sound" if sound else "narration", lo, hi, text[1:-1] if sound else text)


def page(rows, observed, uri):
    changes = []
    for i, row in enumerate(rows):
        field = {"image": "caption", "audio": "transcript"}[row.kind]
        changes.append(
            Change(
                row.kind,
                f"{row.kind}-{i}",
                1,
                at=EPOCH + timedelta(milliseconds=row.start),
                end=EPOCH + timedelta(milliseconds=row.end),
                observed_at=observed,
                uri=uri,
                data={field: row.text} if row.text else {},
            )
        )
    return changes


def snapshot(memory, as_of):
    stories = [s.sources for s in memory.memories(limit=1000, as_of=as_of)]
    episodes = [
        tuple(s.ref for s in ep.segments)
        for ep in memory.timeline(limit=1000, gap=GAP, as_of=as_of)
    ]
    return stories, episodes


def mixed(groups, lookup):
    """Require both modalities and count the entire predicted time span."""
    for group in groups:
        parts = [lookup[ref] for ref in group]
        if {p.kind for p in parts} == {"image", "audio"}:
            yield parts


def in_cue(row, cue):
    # Quantization tolerance is half the 2 s between frame samples.
    return cue.start - 1000 <= (row.start + row.end) / 2 < cue.end + 1000


def matches(group, cue):
    lo, hi = min(p.start for p in group), max(p.end for p in group)
    overlap = min(hi, cue.end) - max(lo, cue.start)
    union = max(hi, cue.end) - min(lo, cue.start)
    return 2 * overlap >= union and {p.kind for p in group if in_cue(p, cue)} == {
        "audio",
        "image",
    }


def count_matches(predictions, targets):
    """Maximum one-to-one matching. A merged episode cannot claim multiple cues."""
    edges = [
        [i for i, target in enumerate(targets) if matches(group, target)]
        for group in predictions
    ]
    assigned = {}

    def assign(i, seen):
        for j in edges[i]:
            if j not in seen:
                seen.add(j)
                if j not in assigned or assign(assigned[j], seen):
                    assigned[j] = i
                    return True
        return False

    return sum(assign(i, set()) for i in range(len(predictions)))


def check_revisions(memory, lookup, original):
    """A separate synthetic clock correction and retraction after all scored reads."""
    edited, removed = LATE + timedelta(days=1), LATE + timedelta(days=2)
    old = next(ref for ref in lookup if ref.stream == "audio")
    question = lookup[old].text

    def references(when):
        return memory.recall(question, limit=5, as_of=when).sources

    at_import = references(LATE)
    updated = memory.update(old, at=EPOCH + timedelta(hours=1), observed_at=edited)
    moved = snapshot(memory, edited)
    at_edit = references(edited)
    memory.delete(updated, observed_at=removed)
    after = snapshot(memory, removed)
    surviving = set(lookup) - {old}
    for view, allowed in ((moved, surviving | {updated}), (after, surviving)):
        for groups in view:
            if Counter(r for group in groups for r in group) != Counter(allowed):
                raise ValueError("unexpected evidence after revision")
    if old in at_edit or not set(references(removed)) <= surviving:
        raise ValueError("superseded or deleted evidence returned")
    return int(
        snapshot(memory, LATE) == original
        and snapshot(memory, edited) == moved
        and references(LATE) == at_import
        and references(edited) == at_edit
    )


def replay(rows, read_labels, *, uri=None):
    """Withhold audio until after the visual pass. Open labels only after grouping."""
    result = Counter()
    images = [row for row in rows if row.kind == "image"]
    audio = [row for row in rows if row.kind == "audio"]
    if not images or len(images) + len(audio) != len(rows):
        raise ValueError("expected image and audio observations")
    result.update(frames=len(images), transcriptions=len(audio))
    with Memory() as late, Memory() as fresh, Memory() as speech_only:
        speech_page = page(audio, LATE, uri)
        lookup = dict(zip(late.ingest(page(images, EARLY, uri)), images))
        before = snapshot(late, EARLY)
        lookup.update(zip(late.ingest(speech_page), audio))
        stories, episodes = snapshot(late, LATE)
        fresh.ingest(sorted(page(images, LATE, uri) + speech_page, key=lambda x: x.end))
        speech_only.ingest(speech_page)
        for ref, row in lookup.items():
            event = late.get(ref, as_of=LATE)
            if event.at != EPOCH + timedelta(
                milliseconds=row.start
            ) or event.end != EPOCH + timedelta(milliseconds=row.end):
                raise ValueError("lost source timestamp")
        result["history_equal"] = int(snapshot(late, EARLY) == before)
        result["fresh_equal"] = int((stories, episodes) == snapshot(fresh, LATE))
        # Real acquisition timestamps can differ by slightly more than two seconds.
        jitter = [
            tuple(s.ref for s in ep.segments)
            for ep in late.timeline(limit=1000, gap=timedelta(milliseconds=2100), as_of=LATE)
        ]
        for groups in (stories, episodes, jitter):
            if Counter(ref for group in groups for ref in group) != Counter(lookup.keys()):
                raise ValueError("expected one membership per observation")
        candidates = {
            "clock": [
                [part, min(images, key=lambda s: abs(s.start - (part.start + part.end) / 2))]
                for part in audio
            ],
            "stories": list(mixed(stories, lookup)),
            "episodes": list(mixed(episodes, lookup)),
            "jitter": list(mixed(jitter, lookup)),
        }
        labels = read_labels()
        narration = [cue for cue in labels if cue.kind == "narration"]
        for name, groups in candidates.items():
            result[name + "_proposed"] = len(groups)
            result[name + "_hits"] = count_matches(groups, narration)
        for cue in labels:
            result[cue.kind] += 1
            result[cue.kind + "_available"] += (
                len({r.kind for r in rows if in_cue(r, cue)}) == 2
            )
            for name, mem, seen in (
                ("visual", late, EARLY),
                ("speech", speech_only, LATE),
                ("both", late, LATE),
            ):
                refs = mem.recall(cue.text, as_of=seen, limit=5).sources
                if len(refs) > 5 or (seen == EARLY and any(r.stream != "image" for r in refs)):
                    raise ValueError("invalid source budget or future evidence")
                found = {r.stream for r in refs if in_cue(lookup[r], cue)}
                result[cue.kind + "_" + name] += bool(found)
                if name == "both":
                    result[cue.kind + "_paired"] += len(found) == 2
        if audio:
            result["revision_equal"] = check_revisions(late, lookup, (stories, episodes))
    return result


def run(root, *, recording_uri=False):
    counts = Counter()
    observations = hashlib.sha256()
    for name, (movie, labels) in FILES.items():
        payload = (root / (name + ".json")).read_bytes()
        observations.update(hashlib.sha256(payload).digest())
        data = json.loads(payload)
        if data["video"] != movie:
            raise ValueError("observations from a different video")
        path = root / (name + ".vtt")

        def read_labels(path=path, labels=labels):
            checked(path, labels)
            return list(cues(path.read_text(encoding="utf-8-sig")))

        rows = [Span(*row) for row in data["observations"]]
        uri = name + "_720p.mp4" if recording_uri else None
        counts.update(replay(rows, read_labels, uri=uri))
    result = dict(
        recordings=len(FILES),
        recording_uri=recording_uri,
        observations_sha256=observations.hexdigest(),
        **counts,
    )
    for name in METHODS:
        hits, n = counts[name + "_hits"], counts[name + "_proposed"]
        result[name + "_f1"] = round(2 * hits / (counts["narration"] + n), 6)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument(
        "--download", action="store_true", help="download the pinned public inputs"
    )
    cli.add_argument("--mlx", type=Path, help="regenerate image descriptions locally")
    cli.add_argument("--whisper", type=Path, help="regenerate speech intervals locally")
    cli.add_argument(
        "--recording-uri",
        action="store_true",
        help="attach the same MP4 filename to both tracks",
    )
    args = cli.parse_args()
    if bool(args.mlx) != bool(args.whisper):
        cli.error("supply both model directories or neither")
    if args.download:
        download(args.directory)
        if not args.mlx:
            raise SystemExit(0)
    if args.mlx:
        prepare(args.directory, args.mlx, args.whisper)
    try:
        print(json.dumps(run(args.directory, recording_uri=args.recording_uri), indent=2))
    except (OSError, ValueError) as error:
        cli.error(str(error))
