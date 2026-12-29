"""Discovery must rank evidence without creating a claim or exposing its text."""

import json
from dataclasses import replace

import pytest

from timem.discovery import Sample, discover


def row(i, text, **kwargs):
    return Sample(str(i), f"2025-03-{i:02d}", f"t{i}", text, **kwargs)


def test_recurrence_beats_volume_and_duplicate_copies():
    a = row(1, "Aurora lens changed today")
    entries = [a, a, replace(a, ref="copy"), row(2, "Aurora lens"), row(3, "Aurora")]
    entries += [Sample(f"x{i}", a.day, "crowd", f"Noisy {i}") for i in range(50)]
    out = discover(iter(entries))
    assert out == discover(reversed(entries))
    assert out["passages"] == 53
    assert out["topics"][0]["term"] == "aurora"
    assert out["topics"][0]["days"] == 3
    assert out["topics"][0]["threads"] == 3
    assert out["topics"][0]["months"] == {"2025-03": 3}
    assert out["topics"][0]["peak_thread"] == 1
    assert "Aurora lens changed today" not in json.dumps(out)
    assert any(set(p["terms"]) == {"aurora", "lens"} and p["days"] == 2 for p in out["links"])
    assert all(p["ref"] != "copy" for p in out["picks"])


def test_discovery_replay_after_withdrawal_removes_the_last_link():
    a = row(1, "Transit beacon")
    b = row(2, "Transit beacon")
    assert discover([a, b, row(3, "Ducks")])["links"]
    assert discover([b])["links"] == []
    assert discover([])["picks"] == []
    with pytest.raises(ValueError):
        discover([b, replace(b, text="Revised")])


def test_preserve_rare_intent_change_and_budget():
    entries = [row(i, f"Aurora note {i}", priority=3) for i in range(1, 21)]
    entries += [row(21, "我的目标是完成一次游泳比赛"), row(22, "我决定先暂停测试")]
    out = discover(entries, max_items=4, max_chars=80)
    refs = {r["ref"] for r in out["picks"]}
    assert {"21", "22"} <= refs
    assert out["characters"] == sum(len(r.text) for r in entries if r.ref in refs) <= 80
    assert len(refs) <= 4
    assert discover(entries, max_chars=2)["picks"] == []
    assert discover(entries, max_items=0)["picks"] == []


def test_background_cannot_become_evidence_or_inject_terms():
    a = row(1, "云岸路线图", terms=("云岸", "invented"), eligible=False)
    b = row(2, "我计划绘制云岸地图", terms=("云岸", "invented"))
    out = discover([a, b])
    assert "云岸" in {r["term"] for r in out["topics"]}
    assert "invented" not in str(out)
    assert [p["ref"] for p in out["picks"]] == ["2"]
    assert discover([a])["picks"] == []


def test_unique_refs_duplicate_quota_and_new_month():
    a = row(1, "Telescope optics")
    b = row(2, "Telescope observations")
    c = Sample("q", "2025-04-01", "lab", "Orchid first")
    d = Sample("r", "2025-04-02", "lab", "Orchid second")
    out = discover([a, b, c, d, replace(c, ref="z", day=d.day)], limit=2)
    assert out["rising"][0]["term"] == "orchid"
    assert len(out["topics"]) <= 2
    assert sum(p["ref"] in {"q", "z"} for p in out["picks"]) == 1
    assert discover([a, b])["rising"] == []


@pytest.mark.parametrize(
    "kw", [{"limit": -1}, {"limit": False}, {"max_chars": -1}, {"max_items": 1.5}]
)
def test_invalid_budget(kw):
    with pytest.raises(ValueError):
        discover([], **kw)
