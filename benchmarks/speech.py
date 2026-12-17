"""Trace short quotes back to original audio, with and without ASR. See docs/speech.md."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from timem import Memory, Recognizer, Stream

VALIDATION = "4e69a06fa5edc90921e5e7e39a7084881f8b3ed9c805c574f4f39c6fde27c603"
TINY = {
    "model.bin": "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1",
    "config.json": "a73a28cdfe1c43ccc7202fa333d1f89c202477271407ae9a7f19afa52039cac8",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}
AUDIO = Stream("audio", "audio", want=("transcript",))
EPOCH = datetime(2000, 1, 1, tzinfo=timezone.utc)


def checked(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Unexpected SHA-256 for {path.name}")
    return data


def whisper(directory):
    for name, digest in TINY.items():
        checked(directory / name, digest)
    if (directory / "preprocessor_config.json").exists():
        raise ValueError("Use the original model directory without a custom preprocessor")
    return Recognizer.whisper(directory, language="en")


def words(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)*", text)


def edits(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))
    for i, expected in enumerate(reference, 1):
        row = [i]
        for j, actual in enumerate(hypothesis, 1):
            row.append(
                min(row[-1] + 1, previous[j] + 1, previous[j - 1] + (expected != actual))
            )
        previous = row
    return previous[-1]


def quote(tokens):
    """Three consecutive words, centered with left tie-breaking. No term selection."""
    start = max(0, (len(tokens) - 3) // 2)
    return " ".join(tokens[start : start + 3])


def store(memory, audio):
    originals = {}
    for i, raw in enumerate(audio):
        at = EPOCH + timedelta(minutes=i)
        ref = memory.add(stream="audio", source=str(i), at=at, observed_at=at, content=raw)
        originals[ref] = raw
    stories = memory.memories(limit=len(audio))
    refs = {ref for story in stories for ref in story.sources}
    if refs != originals.keys() or any(memory.content(r) != originals[r] for r in refs):
        raise ValueError("A memory lost its audio evidence")
    return list(originals)


def score(memory, refs, references):
    if not refs or len(refs) != len(references):
        raise ValueError("Expected one reference per recording")
    errors = total = first = top5 = transcripts = 0
    for ref, text in zip(refs, references):
        target = words(text)
        if not target:
            raise ValueError("Empty reference")
        transcript = memory.get(ref).data.get("transcript", "")
        transcripts += bool(transcript)
        errors += edits(target, words(transcript))
        total += len(target)
        hits = [s.ref for s in memory.search(quote(target), limit=5)]
        first += ref in hits[:1]
        top5 += ref in hits
    n = len(refs)
    return {
        "recordings": n,
        "transcripts": transcripts,
        "reference_words": total,
        "edits": errors,
        "wer": round(errors / total, 6),
        "hits@1": first,
        "hits@5": top5,
        "R@1": round(first / n, 6),
        "R@5": round(top5 / n, 6),
    }


def compare(audio, asr, read_references):
    with (
        Memory(streams=[AUDIO]) as raw,
        Memory(streams=[AUDIO], recognizers={"transcript": asr}) as recognized,
    ):
        baseline = store(raw, audio)
        predicted = store(recognized, audio)
        references = read_references()
        return {
            "no_asr": score(raw, baseline, references),
            "asr": score(recognized, predicted, references),
        }


def run(path, directory):
    import pyarrow.parquet as pq

    table = pq.ParquetFile(io.BytesIO(checked(path, VALIDATION)))
    audio = table.read(columns=["audio.bytes"]).column(0).combine_chunks().field("bytes")
    return compare(
        audio.to_pylist(),
        whisper(directory),
        lambda: table.read(columns=["text"])["text"].to_pylist(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parquet", type=Path)
    parser.add_argument("--model-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.parquet, args.model_dir), indent=2))
