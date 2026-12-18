"""The first-person replay protocol on synthetic data. No codecs or weights needed."""

import hashlib
import io
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

from timem import Memory

suite = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "realworld.py"))
)
Span = suite.Span


def test_download_selects_uncaptioned_video_and_rejects_an_altered_track(tmp_path, monkeypatch):
    inputs = {"preview/example_720p.mp4": b"video", "captions/example.vtt": b"labels"}
    files = {"example": tuple(hashlib.sha256(x).hexdigest() for x in inputs.values())}
    monkeypatch.setitem(suite.download.__globals__, "FILES", files)
    calls = []

    def fetch(url, timeout):
        name = url.removeprefix(suite.URL + "/")
        calls.append(name)
        return io.BytesIO(inputs[name])

    monkeypatch.setattr(suite.urllib.request, "urlopen", fetch)
    suite.download(tmp_path)
    suite.download(tmp_path)
    assert calls == list(inputs)
    (tmp_path / "example.vtt").write_bytes(b"altered")
    with pytest.raises(ValueError, match="SHA-256"):
        suite.download(tmp_path)


def test_overlapping_speech_and_sound_have_separate_targets():
    labels = """WEBVTT

00:01:01.125 --> 00:01:02.500 line:90%
Turning
a page

00:01:01.800 --> 00:01:03.000 line:84%
<i>[paper rustling]</i>"""
    assert list(suite.cues(labels)) == [
        Span("narration", 61125, 62500, "Turning a page"),
        Span("sound", 61800, 63000, "paper rustling"),
    ]
    with pytest.raises(ValueError, match="invalid"):
        list(suite.cues(labels.replace("01:03", "01:00")))


def test_one_to_one_intervals_reject_over_merges_and_reassign_tied_matches():
    targets = [Span("narration", t, t + 1000, "") for t in (0, 1000)]
    image = Span("image", 1000, 1000, "")
    either = [image, Span("audio", 0, 2000, "")]
    first = [image, Span("audio", 0, 1000, "")]
    assert suite.count_matches([either], targets) == 1
    assert suite.count_matches([first, first], targets) == 1
    assert suite.count_matches([either, first], targets) == 2
    merged = [*either, Span("image", 4000, 4000, "")]
    assert suite.count_matches([merged], targets) == 0
    assert suite.count_matches([[image]], targets) == 0
    assert not suite.in_cue(Span("image", 2000, 2000, ""), targets[0])


@pytest.mark.parametrize("uri", [None, "camera.mp4"])
def test_replay_uses_labels_only_after_grouping_and_respects_the_old_snapshot(monkeypatch, uri):
    pages = []
    timelines = []

    class Recorded(Memory):
        def ingest(self, changes):
            pages.append(changes)
            return super().ingest(changes)

        def timeline(self, **kwargs):
            timelines.append(kwargs["as_of"])
            return super().timeline(**kwargs)

    monkeypatch.setitem(suite.replay.__globals__, "Memory", Recorded)
    inputs = [
        Span("audio", 500, 1800, "a scarlet canoe"),
        Span("image", 1000, 1000, "scarlet canoe at the pier"),
    ]

    def labels():
        assert set(timelines) == {suite.EARLY, suite.LATE}
        assert [len(batch) for batch in pages] == [1, 1, 2, 1]
        frame, speech = pages[0][0], pages[1][0]
        assert frame.source != speech.source
        assert frame.observed_at < speech.observed_at and frame.at > speech.at
        assert frame.data == {"caption": inputs[1].text}
        assert speech.data == {"transcript": inputs[0].text}
        assert all(row.topic is None and row.uri == uri for batch in pages for row in batch)
        return [
            Span("narration", 500, 1800, "scarlet canoe"),
            Span("sound", 8000, 9500, "unrelated"),
        ]

    result = suite.replay(inputs, labels, uri=uri)
    assert result["fresh_equal"] == result["history_equal"] == result["revision_equal"] == 1
    assert result["clock_hits"] == result["narration_paired"] == 1
    assert result["sound"] == 1 and result["sound_available"] == 0
    assert result["sound_both"] == 0


def test_speech_detection_failure_keeps_every_reference_in_the_denominator():
    refs = [Span("narration", 0, 1000, "books"), Span("narration", 2000, 3000, "pages")]
    results = suite.replay([Span("image", 1000, 1000, "books")], lambda: refs)
    assert results["narration"] == 2
    assert results["transcriptions"] == results["clock_hits"] == 0
    assert results["narration_available"] == results["narration_paired"] == 0


def test_coincident_clocks_alone_do_not_establish_a_shared_recording():
    inputs = [
        Span("audio", 500, 1600, "unfolding a map"),
        Span("image", 1000, 1000, "violet ferry"),
    ]

    def labels():
        return [Span("narration", 500, 1600, "unfolding a map")]

    separate = suite.replay(inputs, labels)
    shared = suite.replay(inputs, labels, uri="camera.mp4")
    assert separate["clock_hits"] == shared["clock_hits"] == 1
    assert separate["episodes_hits"] == separate["narration_paired"] == 0
    assert shared["episodes_hits"] == shared["narration_paired"] == 1
    assert shared["revision_equal"] == separate["revision_equal"] == 1
