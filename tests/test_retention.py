"""Check the full fixture shape and exercise the same protocol on a short journal."""

import runpy
from pathlib import Path
from types import SimpleNamespace

bench = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "retention.py"))
)


def test_repairs_and_latest_change_predate_the_last_thousand_readings():
    n = bench.HOURS
    original, before = bench.reports(n, False)
    revised, after = bench.reports(n, True)
    assert len(original) == len(revised) == n == 2400
    assert max(after) < n // 2 < n - 1000
    assert len(before) == len(after) == 3
    assert [i for i in range(n) if original[i] != revised[i]] == [0, n // 8]
    for states, probes in ((original, before), (revised, after)):
        for i, (query, detail) in probes.items():
            assert detail in states[i] and detail not in query
        assert bench.payload(0, states)["observations"][1]["value"] == states[0]
        assert bench.payload(n - 1, states)["status"] == "uncertain"


def test_compaction_and_revision_replay_on_a_short_journal():
    report = bench.run(64)
    for snapshot in (report["before"], report["after"]):
        assert snapshot["current_confirmed"]
        assert snapshot["overview_states"] == 4
        assert snapshot["repairs_recalled"] == 3
        assert snapshot["repairs_outside_page_and_overview"] == 0
        links = snapshot["highlights"]
        assert links["landmarks"] == 5
        assert links["links"] == links["distinct"] == links["verified"] <= 8
