"""The journal is complete even when an overview is deliberately small."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from timem import Change, Finding, Memory, Stream, to_json

T = datetime(2023, 3, 1, tzinfo=timezone.utc)
H = timedelta(hours=1)


def test_a_long_steady_period_retains_middle_history_and_an_old_match():
    with Memory() as m:
        m.ingest(
            [
                Change(
                    "notes",
                    str(i),
                    1,
                    at=T + i * H,
                    text="Lamp X17 checked" + (" regrouted" if i == 37 else ""),
                )
                for i in range(1100)
            ]
        )
        (story,) = m.memories("regrouted")
        selected = [int(link.ref.source) for link in story.highlights]
        assert len(selected) == 8 and selected[0] == 0 and selected[-2:] == [1098, 1099]
        assert any(200 < t < 900 for t in selected)
        assert story.truncated and len(story.sources) == 1000
        assert any(ref.source == "37" for ref in story.sources)
        assert m.recall("regrouted", limit=1).highlights[0].ref.source == "37"
        assert len(json.loads(to_json(story))["highlights"]) == 8


def test_overview_links_match_the_budgeted_passages_in_reading_order():
    with Memory() as m:
        for i in reversed(range(10)):
            m.add("hyacinth " + str(i) + " " + "garden " * 30, at=T + i * H)
        answer = m.recall("hyacinth", budget=150)
        parts = {s.link: s for ep in answer.episodes for s in ep.segments}
        assert answer.truncated and len(answer.overview) <= 150
        assert len(answer.highlights) == len(answer.overview.splitlines()) == 2
        for link, line in zip(answer.highlights, answer.overview.splitlines()):
            assert line.startswith(parts[link].interval[0].strftime("%Y-%m-%d %H:%M"))
            assert parts[link].text[:10] in line


def test_old_format_fails_before_writing_even_with_rebuild(tmp_path):
    path = tmp_path / "memory.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE steps(opening TEXT)")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="new database"):
        Memory(path, rebuild=True)
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "span", [(-1, 2), (1, 0), (False, 1), (0, float("nan")), (0, float("inf"))]
)
def test_invalid_relative_time_rolls_back(span):
    def custom(event, ctx):
        return Finding("window", span=span)

    with Memory(streams=[Stream("raw", processor=custom)]) as m:
        with pytest.raises(ValueError, match="span"):
            m.add(stream="raw", at=T, end=T + H)
        assert not m.search()


def test_auxiliary_measurements_cannot_confirm_tentative_speech_or_choose_turn_zero():
    with Memory() as m:
        m.add(
            stream="video",
            at=T,
            end=T + H,
            data={
                "chunks": [
                    {"start": 0, "end": 1, "text": "first birds", "status": "uncertain"},
                    {"start": 1, "end": 2, "text": "second rail"},
                ],
                "frames": [{"seconds": 1.5, "rgb": [1, 2, 3], "caption": "bridge"}],
            },
        )
        (speech,) = m.memories("birds")
        assert speech.current is None
        assert all("birds" not in s.overview for s in m.memories("bridge"))
        assert "bridge" in m.search("rail")[0].points[-1].text


def test_long_question_with_one_distinctive_cue():
    with Memory() as m:
        m.ingest(
            [
                Change("notes", str(i), 1, at=T + i * H, text="Temperature nominal")
                for i in range(170)
            ]
        )
        match = m.add("Riveter missing", at=T + 180 * H)
        assert match in m.recall("Who was responsible for bringing the riveter today?").sources
        assert not m.recall("Who was responsible for recording the temperature today?").sources
