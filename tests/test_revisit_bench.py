"""Exercise the cross-day protocol with synthetic sources and a local stub."""

import hashlib
import runpy
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from timem import Memory, Model

suite = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "revisit.py"))
)


def test_replay_hides_the_matching_key_and_staggers_source_times():
    photos = [f"bytes {i}".encode() for i in range(8)]
    notes = [f"memo {i}" for i in range(8)]
    permutations = []
    for album in range(6):
        order = sorted(
            range(8), key=lambda i: hashlib.sha256(f"revisit-v1/{album}/{i}".encode()).digest()
        )
        assert suite.order(album) == order
        permutations.append(tuple(order))
    assert len(set(permutations)) == 6
    with Memory(recognizers={"caption": Model("stub", lambda q, raw: "snapshot").caption}) as m:
        frames, texts, groups = suite.replay(m, 0, photos, notes)
        assert set().union(*groups) == frames.keys() | texts.keys()
        assert {r.source for r in frames}.isdisjoint(r.source for r in texts)
        assert list(texts.values()) == list(permutations[0])
        start = m.get(next(iter(frames))).at
        for ref, i in frames.items():
            event = m.get(ref)
            assert event.topic is None and event.uri is None and not event.text
            assert event.data == {"caption": "snapshot"} and m.content(ref) == photos[i]
            assert event.observed_at == event.at == start + timedelta(minutes=i)
        for j, (ref, i) in enumerate(texts.items()):
            event = m.get(ref)
            assert event.topic is None and event.uri is None and not event.data
            assert event.text == notes[i] and ref.stream == "notes"
            assert event.observed_at == event.at == start + timedelta(hours=33, minutes=j * 2)


def test_a_mixed_story_incurs_every_cross_day_false_pair():
    photos = {i: i for i in range(8)}
    notes = {i + 8: i for i in range(8)}
    together = suite.pairs(photos, notes, [set(range(16))])
    assert together == (8, 56, 0)
    assert suite.score([together] * 6) == {
        "tp": 48,
        "fp": 336,
        "fn": 0,
        "exact_pairs": 0,
        "precision": 0.125,
        "recall": 1,
        "f1": 0.222222,
    }
    clean = suite.pairs(photos, notes, [{i, i + 8} for i in range(8)])
    assert clean == (8, 0, 8)
    separate = suite.pairs(photos, notes, [set(photos), set(notes)])
    assert suite.score([separate])["precision"] is None
    combined = suite.score([clean, together, separate])
    assert combined["precision"] == round(16 / 72, 6)
    assert combined["recall"] == round(16 / 24, 6)
    assert combined["f1"] == round(32 / 96, 6)


def test_rules_and_model_receive_the_same_caption_once_per_photo():
    pictures = [f"raw {i}".encode() for i in range(48)]
    notes = [f"short note {i}" for i in range(48)]
    seen = []

    def generate(prompt, raw):
        seen.append(raw)
        if raw is None:
            return '{"previous":0,"state":"ongoing"}'
        assert "short note" not in prompt
        return "A pond"

    model = Model("stub", generate)
    with pytest.raises(ValueError, match="six albums"):
        suite.run(pictures[:-1], notes, model)
    report = suite.run(pictures, notes, model)
    assert [raw for raw in seen if raw is not None] == pictures
    assert None in seen
    assert report["captions"] == report["pairs"] == 48
    assert report["model"]["fn"] == 48
    assert report["model"]["interpretations"] == 96
    assert report["model"]["linked_interpretations"] == 0
    seen.clear()
    control = suite.run(pictures, notes, model, rules_only=True)
    assert seen == pictures and "model" not in control
    assert control["rules"] == report["rules"]


def test_previous_decisions_do_not_mask_malformed_model_replies():
    rows = iter(range(16))

    def generate(prompt, raw):
        if raw is not None:
            return "A stone bridge"
        n = next(rows)
        if n % 2:
            return "invalid response"
        return '{"previous":%d,"state":"ongoing"}' % int(n > 0)

    photos = [f"raw {i}".encode() for i in range(8)]
    audit = {"interpretations": 0, "linked_interpretations": 0}
    with Memory(model=Model("mock", generate)) as memory:
        suite.replay(memory, 0, photos, ["A stone bridge"] * 8, audit=audit)
    assert audit == {"interpretations": 8, "linked_interpretations": 7}


def test_separate_judge_only_receives_grouping_prompts():
    pictures = [f"raw {i}".encode() for i in range(48)]
    notes = [f"quiet park {i}" for i in range(48)]
    viewed = []
    judged = []

    def describe(prompt, raw):
        assert raw is not None
        viewed.append(raw)
        return "A quiet park"

    def choose(prompt, raw):
        assert raw is None
        judged.append(prompt)
        return '{"previous":0,"state":"ongoing"}'

    vision = Model("vision", describe)
    judge = Model("judge", choose)
    with pytest.raises(ValueError, match="requires model grouping"):
        suite.run(pictures, notes, vision, rules_only=True, judge_model=judge)
    result = suite.run(pictures, notes, vision, judge_model=judge)
    assert viewed == pictures
    assert len(judged) == result["model"]["interpretations"] == 96
    assert result["model"]["linked_interpretations"] == 0
