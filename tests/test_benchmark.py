"""Keep the local replay check offline and prove it detects a broken clock."""

import runpy
from pathlib import Path

from timem import Memory

replay = runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "replay.py"))


def test_replay_matches_the_independent_oracle():
    scores = replay["run"](trials=5, seed=91)
    assert set(scores) == {"live", "as_of"}
    for counts in scores.values():
        assert len(counts) == 8
        assert set(counts.values()) == {5}


def test_replay_catches_current_state_leaking_into_history(monkeypatch):
    search, trace = Memory.search, Memory.trace

    def ignore_cutoff(method):
        def read(self, *args, **kwargs):
            kwargs.pop("as_of", None)
            return method(self, *args, **kwargs)

        return read

    monkeypatch.setattr(Memory, "search", ignore_cutoff(search))
    monkeypatch.setattr(Memory, "trace", ignore_cutoff(trace))
    scores = replay["run"](trials=1)
    assert scores["live"]["late"] == 1
    assert scores["as_of"]["late"] == 0
    assert scores["as_of"]["fallback"] == 1
