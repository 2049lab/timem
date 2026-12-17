"""Protect the pre-run fixture and test the scorer separately from the retriever."""

import runpy
from pathlib import Path

from timem import Memory, Ref

suite = runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "untagged.py"))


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
        low = suite["evaluate"](memory, "low")
        high = suite["evaluate"](memory, "high", details=True)
        # Broad regression floors leave room to trade precision against coverage.
        assert low["hits"] >= 40 and low["false_positives"] <= 4
        assert high["hits"] >= 46 and high["false_positives"] <= 5
        assert high["groups"]["bridge"]["hits"] >= 9
        assert min(low["correct_abstentions"], high["correct_abstentions"]) >= 3


def test_every_retrieved_version_was_visible_at_the_requested_time():
    with Memory() as memory:
        suite["ingest"](memory)
        for case in suite["CASES"]:
            cutoff = suite["when"](case.cutoff)
            for ref in suite["retrieve"](memory, case, "high"):
                head = memory.versions(ref, as_of=cutoff)[-1]
                assert head.ref == ref and not head.deleted
