"""Protect the pre-run fixture and test the scorer separately from the retriever."""

import json
import runpy
import sys
from pathlib import Path

from timem import Memory, Ref

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks" / "untagged.py"
suite = runpy.run_path(str(SCRIPT))


def test_compare_uses_the_same_fixture_and_scoring_for_both_runs(tmp_path, monkeypatch, capsys):
    settings = tmp_path / "empty.json"
    settings.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--compare", str(settings), "--details"])
    runpy.run_path(str(SCRIPT), run_name="__main__")
    report = json.loads(capsys.readouterr().out)
    assert report["fixture"] == suite["fingerprint"]()
    assert report["auto"] == report["configured"]
    assert report["configured"]["questions"] == 28 and "errors" in report["configured"]


def test_fixture_is_frozen_and_has_no_hidden_hints():
    assert (
        suite["fingerprint"]()
        == "28a897c8845e5bcd6dd5adf7ce2d3a4e1eb538548a136a9f5095efa9109228d9"
    )
    assert len(suite["ENTRIES"]) == 72
    assert len(suite["CASES"]) == 28
    assert sum(len(suite["targets"](c)) for c in suite["CASES"]) == 52
    with Memory() as memory:
        suite["ingest"](memory)
        for number, (stream, text) in suite["ENTRIES"].items():
            ref = Ref("default", stream, str(number), 1)
            assert memory.get(ref).text == text
            for revision in memory.versions(ref):
                assert revision.topic is None and revision.uri is None and not revision.data
        for case in suite["CASES"]:
            cutoff = suite["when"](case.cutoff)
            for ref in suite["targets"](case):
                head = memory.versions(ref, as_of=cutoff)[-1]
                assert head.ref == ref and not head.deleted


def test_score_charges_wrong_versions_and_false_positives():
    old = Ref("default", "notes", "1", 1)
    new = Ref("default", "notes", "1", 2)
    pairs = [
        ({new}, {old}),
        ({new}, {new, old}),
        ({new}, {new}),
        (set(), set()),
        (set(), {old}),
    ]
    result = suite["score"](pairs)
    assert (result["hits"], result["targets"], result["false_positives"]) == (2, 3, 3)
    assert result["complete"] == 2
    assert result["exact_positive"] == 1
    assert result["correct_abstentions"] == 1
    assert result["f1"] == 0.5
    assert suite["score"]([({new}, set())])["precision"] is None


def test_untagged_retrieval_stays_selective_and_follows_bridges():
    with Memory() as memory:
        suite["ingest"](memory)
        result = suite["evaluate"](memory, details=True)
        assert result["hits"] >= 46 and result["false_positives"] <= 4
        assert result["groups"]["bridge"]["hits"] >= 9
        assert result["correct_abstentions"] >= 3


def test_every_retrieved_version_was_visible_at_the_requested_time():
    with Memory() as memory:
        suite["ingest"](memory)
        for case in suite["CASES"]:
            cutoff = suite["when"](case.cutoff)
            for ref in suite["retrieve"](memory, case):
                head = memory.versions(ref, as_of=cutoff)[-1]
                assert head.ref == ref and not head.deleted
