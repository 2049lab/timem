"""Controlled sequences with identical aggregate statistics and different evidence."""

import io
import wave
from datetime import datetime, timedelta, timezone

import pytest

from timem import Memory, Point, Recognizer

T = datetime(2025, 1, 1, tzinfo=timezone.utc)
S = timedelta(seconds=1)


@pytest.mark.parametrize("field", ["chunks", "segments", "subtitles"])
def test_turns_keep_roles_and_only_their_own_timed_evidence(field):
    rows = [
        {"start": 0, "end": 1, "speaker": "Ivy", "text": "Ready."},
        {"start": 1, "end": 2, "role": "operator", "content": "Rotate the prism."},
    ]
    data = {
        field: rows,
        "frames": [
            {"seconds": 0, "rgb": [127, 127, 127], "grid": [0, 255]},
            {"seconds": 1, "rgb": [127, 127, 127], "grid": [255, 0], "caption": "red tile"},
        ],
        "annotations": [
            {"seconds": 2, "label": "finished"},
            {"seconds": 1.5, "label": "narrow beam"},
            {"seconds": 1, "label": "smoke", "status": "uncertain"},
        ],
        "observations": [{"name": "supply", "value": 3, "unit": "V", "seconds": 1}],
    }
    with Memory() as m:
        source = m.add(stream="video", data=data)
        (first,) = m.search("ready")
        assert first.text == "Ivy: Ready." and len(first.points) == 1
        (second,) = m.search("rotate")
        assert second.text == "operator: Rotate the prism."
        assert second.locator == f"$.{field}[1] @ 1s–2s"
        assert second.points[0].text == second.text
        assert second.points[1:] == (
            Point("observation", "supply 3 V", "$.observations[0].value @ 1s"),
            Point("caption", "red tile", "$.frames[1] @ 1s"),
            Point("change", "Frames 0 → 1, visual change 1.000", "$.frames[0:2] @ 1s"),
            Point("annotations", "narrow beam", "$.annotations[1] @ 1.5s"),
        )
        assert m.search("smoke")[0].status == "uncertain"
        assert m.get(source).data == data
        assert second in m.memories("prism beam", limit=1)[0].episodes[0].segments


def test_reuse_declared_changes_and_never_turn_a_sample_index_into_seconds():
    def fail(*args):
        pytest.fail("supplied measurements already exist")

    upstream = {
        "chunks": [{"speaker": "A", "text": "Check.", "seconds": 1}],
        "frames": [{"seconds": 0}, {"seconds": 1}],
        "changes": [{"index": 1, "delta": 0.375}],
        "motion": {
            "axis": "sample",
            "windows": [{"start": 0, "end": 1, "mean": 2}, {"start": 1, "end": 2, "mean": 7}],
            "changes": [{"start": 1, "state": "high"}],
        },
    }
    models = {name: Recognizer("never", fail) for name in ("changes", "motion", "transcript")}
    with Memory(recognizers=models) as m:
        ref = m.add(stream="video", data=upstream, want=tuple(models))
        assert m.get(ref).data == upstream
        (check,) = m.search("check")
        assert check.points == (
            Point("unknown", "A: Check.", "$.chunks[0].text @ 1s"),
            Point("change", "Frames 0 → 1, visual change 0.375", "$.changes[0] @ 1s"),
        )
        (signal,) = m.search("high")
        assert signal.points[1].locator == "$.motion.windows[0:2] @ sample 1"


def test_opposite_orders_and_different_spreads_are_searchable_without_activity_labels():
    with Memory() as m:
        a = m.add(stream="sensor", data={"samples": [1, 2, 3]})
        b = m.add(stream="sensor", data={"samples": [3, 2, 1]})
        (rise,) = m.search("rise")
        (fall,) = m.search("fall")
        assert rise.ref == a and fall.ref == b and rise.text == fall.text
        assert rise.points[0].locator == "$.samples[0:2] @ sample 1"
        clip = m.add(
            stream="video",
            data={
                "samples": [1, 1, 0, 2],
                "hz": 2,
                "chunks": [{"start": 1, "end": 2, "text": "Inspect."}],
            },
            want=("motion",),
        )
        (inspect,) = m.search("inspect")
        assert inspect.ref == clip
        assert inspect.points[-1] == Point(
            "change", "Signal std rise 0 → 1", "$.motion.windows[0:2] @ 1s"
        )
        assert not m.search("walking")


def test_measured_energy_is_attached_to_the_turn_at_its_onset():
    raw = io.BytesIO()
    with wave.open(raw, "wb") as f:
        f.setparams((1, 1, 8000, 0, "NONE", "not compressed"))
        f.writeframes(bytes([128]) * 4000 + bytes([64, 192]) * 2000)
    with Memory() as m:
        m.add(
            stream="audio",
            content=raw.getvalue(),
            data={
                "chunks": [
                    {"start": 0, "end": 0.5, "text": "Before."},
                    {"start": 0.5, "end": 1, "text": "After."},
                ]
            },
        )
        assert m.search("before")[0].points[-1].text == "quiet RMS 0.0000"
        assert m.search("after")[0].points[-1] == Point(
            "level", "quiet → strong RMS 0.5000", "$.acoustic.regions[1] @ 0.5s–1s"
        )


def test_missing_intervals_unknown_status_and_gaps_are_not_inferred():
    with Memory() as m:
        m.add(
            stream="video",
            data={
                "chunks": [
                    {"start": 0, "text": "Begin."},
                    {"start": 1, "end": 2, "text": "Guess.", "status": "uncertain"},
                ],
                "annotations": [{"seconds": 0.1, "label": "later"}],
                "frames": [{"seconds": 1, "caption": "frost", "status": "uncertain"}],
                "motion": {
                    "axis": "seconds",
                    "windows": [
                        {"start": 0, "end": 0.5, "mean": 0},
                        {"start": 1, "end": 2, "mean": 5},
                    ],
                },
            },
        )
        assert len(m.search("begin")[0].points) == 1
        (guess,) = m.search("guess")
        assert guess.status == "uncertain" and len(guess.points) == 1
        assert m.search("frost")[0].status == "uncertain"
        assert not m.search("rise")


def test_attachment_budget_leaves_the_complete_source_searchable():
    annotations = [{"seconds": i, "label": f"tile-{i}"} for i in reversed(range(20))]
    with Memory() as m:
        m.add(
            stream="audio",
            data={
                "subtitles": [{"start": 0, "end": 20, "text": "Sweep."}],
                "annotations": annotations,
            },
        )
        (sweep,) = m.search("sweep")
        assert [p.text for p in sweep.points[1:]] == [f"tile-{i}" for i in range(8)]
        assert m.search("tile-19")[0].locator == "$.annotations[0] @ 19s"
        m.add(stream="sensor", data={"samples": list(range(500)) + [10000]})
        (signal,) = m.search("rise")
        assert len(signal.points) == 256 and "10000" in signal.points[-1].text


def test_attachments_follow_revision_visibility_and_deletion(tmp_path):
    path = tmp_path / "clock.db"
    words = [{"start": 0, "end": 1, "speaker": "Lee", "text": "Inspect."}]
    data = {"chunks": words, "annotations": [{"seconds": 0, "label": "ivory"}]}
    with Memory(path) as m:
        ref = m.add(stream="video", at=T, end=T + S, observed_at=T + 2 * S, data=data)
        fixed = m.update(ref, observed_at=T + 3 * S, data={"chunks": words})
        assert not m.search("inspect", as_of=T + S)
        assert not m.search("ivory", user_id="other")
        assert not m.search("ivory") and m.search("inspect")[0].ref == fixed
    with Memory(path) as m:
        m.delete(fixed, observed_at=T + 4 * S)
        assert not m.search("inspect")
        (old,) = m.search("inspect", as_of=T + 2 * S)
        assert old.ref == ref and old.points[-1].text == "ivory"
        (new,) = m.search("inspect", as_of=T + 3 * S)
        assert new.ref == fixed and len(new.points) == 1


def test_a_static_pair_a_decode_gap_and_a_reversed_clock_do_not_attach_a_change():
    data = {
        "segments": [{"start": 1, "end": 2, "text": "Check."}],
        "frames": [
            {"seconds": 0, "rgb": [0, 0, 0]},
            {"seconds": 1, "rgb": [0, 0, 0]},
            {"seconds": 1.1, "caption": "lens cap"},
            {"seconds": 1.9, "rgb": [0, 0, 0]},
            {"seconds": 1.2, "rgb": [255, 255, 255]},
            {"seconds": 3, "rgb": [0, 0, 0], "caption": "shutter"},
        ],
    }
    with Memory() as m:
        m.add(stream="video", data=data)
        (check,) = m.search("check")
        assert [p.text for p in check.points] == ["Check.", "lens cap"]
        (shutter,) = m.search("shutter")
        assert [p.locator for p in shutter.points] == ["$.frames[5] @ 3s", "$.frames[4:6] @ 3s"]


def test_long_marks_are_clipped_only_in_the_attachment_and_scoped_labels_stay_separate():
    full = "glyph " * 50 + "tail"
    with Memory() as m:
        m.add(
            stream="video",
            data={
                "segments": [{"seconds": 1, "text": "Inspect.", "topic": "mirror"}],
                "ocr": [{"seconds": 1, "text": full}],
                "tags": [{"seconds": 1, "text": "mount", "topic": "bench"}],
            },
        )
        (inspect,) = m.search("inspect")
        assert len(inspect.points) == 2
        assert inspect.points[-1].text == full[:159] + "…"
        (ocr,) = m.search("tail")
        assert ocr.text == full
        assert not m.search("mount", topic="mirror")
