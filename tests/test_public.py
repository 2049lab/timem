"""Tiny invented fixtures exercise the public scorer without downloads or extras."""

import hashlib
import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

runner = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "public.py"))
)


def lme(qid):
    return {
        "question_id": qid,
        "question_type": "example",
        "question": "Which lighthouse?",
        "haystack_dates": ["2023/01/01 (Sun) 13:00"] * 3,
        "haystack_session_ids": ["answer_x", "answer_y", "other"],
        "answer_session_ids": ["answer_x", "answer_y"],
        "haystack_sessions": [
            [{"role": "assistant", "content": "Map", "has_answer": True}],
            [
                {"role": "user", "content": "Lighthouse", "has_answer": True},
                {"role": "assistant", "content": "Pier"},
            ],
            [{"role": "user", "content": "Museum"}],
        ],
    }


def test_original_session_labels_are_never_indexed():
    row = lme("example")
    docs, questions = runner.longmemeval(row, True)
    assert [d.source for d in docs] == ["00000", "00001", "00002"]
    assert [d.text for d in docs] == ["Map", "Lighthouse Pier", "Museum"]
    assert all(d.at == d.observed_at and not d.topic and not d.data for d in docs)
    assert questions[0][2] == {"00000", "00001"}
    docs, questions = runner.longmemeval(row, False)
    assert [d.text for d in docs] == ["", "Lighthouse", "Museum"]
    assert questions[0][2] == {"00001"}
    row["haystack_sessions"][1][0]["has_answer"] = False
    assert runner.longmemeval(row, False)[1] == []


def chat():
    return {
        "conversation": {
            "session_1_date_time": "1:00 pm on 1 January, 2023",
            "session_1": [
                {"dia_id": "D1:1", "speaker": "A", "text": "Lighthouse"},
                {"dia_id": "D1:2", "speaker": "B", "text": "Map"},
            ],
        },
        "qa": [
            {"question": "Lighthouse", "category": 1, "evidence": ["D:1:1 D1:1;D1:2", "?"]},
            {"question": "Museum", "category": 2, "evidence": ["D1:8"]},
            {"question": "Pier", "category": 3, "evidence": []},
            {"question": "Map", "category": 5, "evidence": ["D1:2"]},
        ],
    }


def test_locomo_reference_and_session_resolution():
    turns, labels = runner.locomo(chat(), False)
    assert turns[0].at < turns[1].at
    assert labels == [("1", "Lighthouse", {"D1:1", "D1:2"})]
    sessions, labels = runner.locomo(chat(), True)
    assert len(sessions) == 1 and sessions[0].text == "A: Lighthouse\nB: Map"
    assert labels == [("1", "Lighthouse", {"D1"}), ("2", "Museum", {"D1"})]


def test_splits_and_shards_are_disjoint_and_complete():
    rows = [lme(str(i)) for i in range(12)] + [lme("omit_abs")]

    for i, row in enumerate(rows):
        row["question"] = str(i)

    def select(split, shard=(0, 1)):
        return {labels[0][1] for _, labels in runner.batches(rows, "lme-both", split, shard)}

    all_ids = {str(i) for i in range(12)}
    dev = {s for s in all_ids if hashlib.sha256(s.encode()).digest()[0] % 2 == 0}
    assert select("dev") == dev
    assert select("holdout") == all_ids - dev
    a, b = select("all", (0, 2)), select("all", (1, 2))
    assert not a & b and a | b == all_ids
    assert len(list(runner.batches([chat()] * 7, "locomo-turn", "dev", (0, 1)))) == 5
    assert len(list(runner.batches([chat()] * 7, "locomo-turn", "holdout", (0, 1)))) == 2


def test_public_scoring_counts_partial_evidence_and_checks_denominators():
    batch = runner.locomo(chat(), False)
    part = runner.evaluate(batch, limit=1, baseline=False)
    report = runner.aggregate([part, part], "locomo-turn", "dev", (0, 2))
    total = report["total"]
    assert total["questions"] == total["found"] == total["returned"] == 2
    assert total["any_rate"] == 1 and total["all_rate"] == 0 and total["micro_recall"] == 0.5
    assert report["groups"] == {"1": total}
    with pytest.raises(ValueError, match="count"):
        runner.aggregate([part], "locomo-turn", "dev", (0, 1))


def test_invalid_file_and_shards_fail_closed(tmp_path):
    path = tmp_path / "changed.json"
    path.write_text("[]")
    with pytest.raises(ValueError, match="SHA-256"):
        runner.load(path, "locomo-turn")
    for shard in ("0/0", "-1/2", "3/3", "bad"):
        with pytest.raises(ValueError):
            runner.parse_shard(shard)
    assert runner.parse_shard("2/3") == (2, 3)
    assert runner.tokens("Red-WING, Straße! 07") == ["red", "wing", "strasse", "07"]


def test_cli_defaults_and_aggregate_only(tmp_path, monkeypatch, capsys):
    path = tmp_path / "sample.json"
    path.write_text(json.dumps([chat()] * 6))
    expected_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    monkeypatch.setitem(runner.load.__globals__, "LOCOMO", expected_hash)
    monkeypatch.setitem(runner.EXPECTED, "locomo-turn", ((5, 10), (1, 2)))
    monkeypatch.setattr(sys, "argv", ["public.py", "locomo-turn", str(path)])
    runner.main()
    out = capsys.readouterr().out
    assert "Lighthouse" not in out and "D1:" not in out and str(path) not in out
    report = json.loads(out)
    assert (report["method"], report["split"], report["limit"]) == ("timem", "dev", 10)
    assert report["total"]["questions"] == 5
