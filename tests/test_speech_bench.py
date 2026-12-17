"""Exercise the speech protocol without audio files, a model or optional dependencies."""

import hashlib
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

from timem import Recognizer

bench = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "speech.py"))
)


def test_normalization_and_queries_do_not_select_content_words():
    assert bench.words("THEY’RE open-air, １２!") == ["they're", "open", "air", "12"]
    assert bench.quote(bench.words("Meet here.")) == "meet here"
    assert bench.quote(bench.words("From the end of the pier")) == "the end of"
    assert bench.edits(["one", "two", "three"], ["one", "four", "three", "five"]) == 2


def test_references_are_read_after_recognition_and_missing_speech_counts_as_deletions():
    audio = [b"a", b"b"]
    calls = []

    def decode(raw):
        calls.append(raw)
        return "Wide blue river" if raw == b"a" else None

    def references():
        assert calls == audio
        return ["Wide blue river!", "Moonlight"]

    results = bench.compare(audio, Recognizer("mock", decode), references)
    assert results["no_asr"]["wer"] == 1
    assert results["no_asr"]["hits@5"] == 0
    assert results["asr"] == {
        "recordings": 2,
        "transcripts": 1,
        "reference_words": 4,
        "edits": 1,
        "wer": 0.25,
        "hits@1": 1,
        "hits@5": 1,
        "R@1": 0.5,
        "R@5": 0.5,
    }


def test_identical_quotes_count_only_the_right_source_within_the_cutoff():
    audio = [bytes([i]) for i in range(6)]
    recognizer = Recognizer("mock", lambda raw: "long red scarf")
    result = bench.compare(audio, recognizer, lambda: ["Long red scarf"] * 6)["asr"]
    assert result["hits@1"] == 1 and result["hits@5"] == 5
    assert result["wer"] == 0


def test_bad_digest_or_missing_reference_aborts_instead_of_skipping(tmp_path):
    path = tmp_path / "sample"
    path.write_bytes(b"data")
    assert bench.checked(path, hashlib.sha256(b"data").hexdigest()) == b"data"
    with pytest.raises(ValueError, match="SHA-256"):
        bench.checked(path, bench.VALIDATION)
    with pytest.raises(ValueError, match="reference"):
        bench.compare([b"a"], Recognizer("mock", lambda raw: "blue"), lambda: [])
