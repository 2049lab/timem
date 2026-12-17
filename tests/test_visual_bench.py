"""Test image sampling and retrieval without external images or model weights."""

import hashlib
import json
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

from timem import Memory, Recognizer

suite = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "visual.py"))
)


def fixture():
    return {
        "images": [{"file_name": f"{i}.jpg", "id": i} for i in (2, 0, 1)],
        "annotations": [
            {"id": i * 5 + j, "image_id": i, "caption": f"Photo {i}, sentence {j}"}
            for i in range(3)
            for j in reversed(range(5))
        ],
    }


def test_sampling_is_independent_of_annotation_order_and_disjoint(monkeypatch):
    monkeypatch.setitem(suite.sample.__globals__, "SIZE", 2)
    data = fixture()
    names, reference, questions = suite.sample(data)
    expected = sorted(
        ["0.jpg", "1.jpg", "2.jpg"], key=lambda s: hashlib.sha256(s.encode()).digest()
    )
    assert names == expected[:2]
    assert reference == [f"Photo {p[0]}, sentence 0" for p in names]
    assert len(questions) == 8
    for i, text in questions:
        assert text.startswith(f"Photo {names[i][0]},") and text not in reference
    data["annotations"].reverse()
    assert suite.sample(data) == (names, reference, questions)
    for row in data["annotations"]:
        row["caption"] = "repeated"
    with pytest.raises(ValueError, match="reference caption"):
        suite.sample(data)


def test_offline_loader_rejects_changed_sources(tmp_path, monkeypatch):
    path = tmp_path / suite.ANNOTATIONS
    path.write_text(json.dumps(fixture()))
    with pytest.raises(ValueError, match="caption file"):
        suite.load(tmp_path)
    monkeypatch.setitem(suite.sample.__globals__, "SIZE", 3)
    monkeypatch.setitem(
        suite.load.__globals__, "ANNOTATION_SHA", hashlib.sha256(path.read_bytes()).hexdigest()
    )
    for p in fixture()["images"]:
        (tmp_path / p["file_name"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="JPEG"):
        suite.load(tmp_path)


def test_only_picture_bytes_reach_the_caption_recognizer():
    raw = b"P6\n1 1\n255\n\xff\x00\x00"
    seen = []

    def caption(image):
        seen.append(image)
        return "red tile"

    with Memory(recognizers={"caption": Recognizer("v1", caption)}) as memory:
        refs, count = suite.index(memory, [raw], generate=True)
        assert seen == [raw] and count == 1
        event = memory.get(refs[0])
        assert event.topic is None and event.uri is None and event.text == ""
        assert event.data == {"caption": "red tile"}
        assert memory.content(refs[0]) == raw
        with pytest.raises(ValueError, match="combine"):
            suite.index(memory, [raw], reference=["red"], generate=True)
    with Memory() as memory:
        refs, count = suite.index(memory, [raw])
        assert count == 0 and "visual" in memory.get(refs[0]).data


def test_each_limit_is_requested_separately_and_misses_stay_in_denominator():
    class Retriever:
        def recall(self, question, *, limit):
            if question == "unmatched":
                return SimpleNamespace(sources=())
            return SimpleNamespace(sources=("b",) if limit == 1 else ("a", "b"))

    questions = [(0, "tree"), (1, "bike"), (1, "unmatched")]
    result = suite.score(Retriever(), ["a", "b"], questions)
    assert result == {
        "queries": 3,
        "empty@1": 1,
        "empty@5": 1,
        "hits@1": 1,
        "hits@5": 2,
        "r@1": 0.333333,
        "r@5": 0.666667,
    }
