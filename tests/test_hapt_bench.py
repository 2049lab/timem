"""Synthetic HAPT-shaped signals, no benchmark data or network access."""

import hashlib
import runpy
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

bench = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "hapt.py"))
)


def test_motion_uses_vector_magnitudes_and_keeps_the_partial_window():
    raw = b"0 3 4\n" * 25 + b"0 0 1\n0 0 3\n"
    n, blocks = bench.windows(raw)
    assert n == 27 and len(blocks) == 2
    assert blocks[0]["std"] == 0 and blocks[0]["rms"] == 5
    assert blocks[1]["std"] == 1 and blocks[1]["end"] == 27 / 50


def test_late_stream_can_bridge_two_events_and_add_a_short_tail():
    gyro = [0.3, 0, 0, 0, 0.3, 0, 0, 0]
    acc = [0, 0, 0.1, 0, 0, 0, 0, 0.1]
    events = bench.replay(194, acc, gyro, "acc.txt", "gyro.txt")
    assert events["gyro"] == [(0, 25), (100, 125)]
    assert events["acc"] == [(50, 75), (175, 194)]
    assert events["fused"] == [(0, 125), (175, 194)]


def test_bursts_need_quiet_time_on_both_sides():
    events = [(0, 50), (150, 175), (275, 700), (820, 850), (900, 950)]
    assert bench.isolated(events, 1100) == [(150, 175)]
    assert bench.isolated(events, 1100, quiet=0) == events[:2] + events[3:]


def test_interval_matching_is_one_to_one_and_includes_exact_half_overlap():
    assert bench.match([(0, 5), (5, 10)], [(0, 10)]) == 1
    assert bench.match([(0, 10)], [(0, 5), (5, 10)]) == 1
    assert bench.match([(0, 4)], [(0, 10)]) == 0
    assert bench.match([(10, 20)], [(0, 10)]) == 0
    assert bench.match([(0, 1), (4, 10), (13, 20)], [(3, 10), (12, 20)]) == 2


def test_labels_change_only_the_score(tmp_path, monkeypatch):
    path = tmp_path / "fixture.zip"
    acc = b"0 0 1\n" * 100 + (b"0 0 1.2\n0 0 0.8\n" * 12) + b"0 0 1\n" * 126

    def run(activity):
        with ZipFile(path, "w") as z:
            z.writestr("Test/subject_id_test.txt", "1\n1\n")
            z.writestr("RawData/acc_exp01_user01.txt", acc)
            z.writestr("RawData/gyro_exp01_user01.txt", b"0 0 0\n" * 250)
            z.writestr("RawData/acc_exp02_user02.txt", b"not in test split")
            z.writestr("RawData/labels.txt", f"1 1 {activity} 101 125\n")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        monkeypatch.setitem(bench.run.__globals__, "SHA256", digest)
        return bench.run(path, "test")

    transition, other = run(7), run(4)
    assert (
        transition["checks"]
        == other["checks"]
        == {"trials": 1, "samples": 250, "windows": 10, "changed": 1, "traced": 1}
    )
    positive = transition["transitions"]
    negative = other["transitions"]
    assert positive["gyro"]["predicted"] == 0
    assert positive["fused"]["predicted"] == negative["fused"]["predicted"] == 1
    assert positive["fused"]["hits"] == 1 and negative["fused"]["hits"] == 0
    assert negative["fused"]["recall"] is None
    path.write_bytes(b"wrong archive")
    with pytest.raises(ValueError, match="SHA-256"):
        bench.run(path, "test")
