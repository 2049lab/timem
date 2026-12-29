"""Exercise the offline estimators on invented messages and intervals."""

from __future__ import annotations

import json

import pytest

from timem.feature_stats import contrast, speech_rate


def _messages(chat, month, owner, peer, term="kite"):
    for is_owner, (size, hits) in ((True, owner), (False, peer)):
        for index in range(size):
            yield chat, month, is_owner, [term, term] if index < hits else []


def test_owner_weighting_can_reverse_the_raw_ratio_on_the_same_messages():
    rows = [
        *_messages("first", "2026-01", (30, 15), (10, 8)),
        *_messages("second", "2026-01", (10, 5), (40, 8)),
        *_messages("third", "2026-02", (10, 5), (20, 4)),
        *_messages("first", "2026-02", (50, 50), (9, 1)),
        *_messages("other", "2026-03", (0, 0), (10, 0)),
    ]
    report = contrast(iter(rows))
    assert report == contrast(reversed(rows))
    assert report["raw"]["owner_messages"] == 100
    assert report["raw"]["peer_messages"] == 89
    assert report["raw"]["strata"] == 5
    assert report["matched"] == dict(
        chats=3, strata=3, owner_messages=50, peer_messages=70, weight=50
    )
    assert report["without_largest_chat"] == dict(
        chats=2, strata=2, owner_messages=20, peer_messages=60, weight=20
    )
    (term,) = report["terms"]
    assert term["term"] == "kite"
    assert (term["owner_hits"], term["peer_hits"]) == (25, 20)
    assert (term["owner_chats"], term["peer_chats"]) == (3, 3)
    assert (term["owner_months"], term["peer_months"]) == (2, 2)
    assert term["raw_ratio"] == pytest.approx(1.75)
    assert term["matched_owner_rate"] == 0.5
    assert term["matched_peer_rate"] == pytest.approx(28 / 50)
    assert term["matched_ratio"] == pytest.approx(25 / 28)
    assert term["without_largest_chat_owner_hits"] == 10
    assert term["without_largest_chat_peer_hits"] == 12
    assert term["without_largest_chat_ratio"] == pytest.approx(2.5)
    assert "first" not in json.dumps(report, allow_nan=False)


def test_the_largest_chat_is_removed_across_months_and_sparse_terms_are_withheld():
    rows = []
    for chat, month in [("one", "2026-01"), ("one", "2026-02"), ("two", "2026-02")]:
        for owner in (True, False):
            for i in range(10):
                tokens = ["common"]
                if owner or i < 2:
                    tokens.append("rare_peer")
                if owner or i == 0:
                    tokens.append("distinctive")
                if chat == "one":
                    tokens.append("single_chat")
                if owner:
                    tokens.append("unshared")
                if i < 3:
                    tokens.append("rare_owner")
                rows.append((chat, month, owner, tokens))
    report = contrast(rows)
    assert report["without_largest_chat"]["owner_messages"] == 10
    assert [t["term"] for t in report["terms"]] == ["distinctive", "rare_peer", "common"]
    assert report["terms"][0]["matched_ratio"] == 10
    assert report["terms"][0]["without_largest_chat_ratio"] is None
    streamed = ((chat, month, owner, iter(words)) for chat, month, owner, words in rows)
    assert contrast(streamed, limit=2)["terms"] == report["terms"][:2]


def test_unmatched_chats_cannot_be_pooled_to_create_support():
    rows = [
        *_messages("one", "2026-01", (5, 5), (4, 2)),
        *_messages("two", "2026-02", (5, 5), (4, 1)),
    ]
    assert contrast(rows)["terms"] == []
    assert contrast(rows, min_per_side=4)["terms"][0]["owner_hits"] == 10
    assert contrast([], limit=0)["matched"]["weight"] == 0
    with pytest.raises(ValueError):
        contrast(rows, min_per_side=0)
    with pytest.raises(ValueError):
        contrast(rows, limit=-1)


def test_truthy_speaker_labels_cannot_pass_as_owner_confirmation():
    with pytest.raises(TypeError, match="boolean"):
        contrast([("one", "2026-01", "peer", ["kite"])])
    with pytest.raises(TypeError, match="boolean"):
        speech_rate([("one", 0, 3000, "画画", "unknown")])


def test_overlap_is_global_half_open_and_uses_other_and_rejected_segments():
    rows = [
        ("a", 0, 30_000, "旁白", False),
        ("b", 1_000, 3_000, "一句", True),
        ("b", 5_000, 7_000, "两句", True),
        ("a", 30_000, 32_000, "重叠", True),
        ("a", 31_999, 32_300, "短", True),
        ("a", 33_000, 35_000, "第一。", True),
        ("b", 35_000, 55_000, " 第 𠀀！", True),
        ("a", 55_000, 55_000, "空", True),
        ("a", 55_000, 56_999, "短", True),
        ("a", 57_000, 77_001, "长", True),
        ("b", 80_000, 84_000, "第2", True),
        ("b", 84_000, 86_000, "词a", True),
        ("b", 86_000, 88_000, "？", True),
    ]
    report = speech_rate(reversed(rows))
    assert report["input_segments"] == 13
    assert report["owner_segments"] == 12
    assert report["excluded"] == dict(
        unconfirmed=1, invalid_interval=1, overlap=4, duration=2, mixed_text=2, empty=1
    )
    accepted = report["accepted"]
    assert accepted["segments"] == 2
    assert accepted["recordings"] == 2
    assert accepted["seconds"] == 22
    assert accepted["han_chars"] == 4
    assert accepted["chars_per_minute"] is None
    assert accepted["p50"] is None
    assert "第一" not in json.dumps(report, ensure_ascii=False, allow_nan=False)


def test_speech_uses_pooled_duration_and_linear_per_segment_percentiles():
    rows = [
        ("longest", 0, 20_000, "鸟" * 100, True),
        *(
            (str(i % 5), i * 6000 + 20_000, i * 6000 + 26_000, "鸟" * i, True)
            for i in range(1, 11)
        ),
    ]
    report = speech_rate(iter(rows))
    assert report["accepted"]["chars_per_minute"] == pytest.approx(155 * 60 / 80)
    short = report["duration_5_15s"]
    assert short == report["without_largest_recording"]
    assert short["chars_per_minute"] == 55
    assert [short[key] for key in ("p10", "p25", "p50", "p75", "p90")] == pytest.approx(
        [19, 32.5, 55, 77.5, 91]
    )
    assert "longest" not in json.dumps(report, allow_nan=False)
    one = speech_rate(("only", *row[1:]) for row in rows)
    assert one["accepted"]["chars_per_minute"] is None
    assert one["without_largest_recording"] == speech_rate([])["accepted"]
